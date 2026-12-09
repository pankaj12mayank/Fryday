"""Security hardening regression tests: lockout, runtime password policy, 2FA, pagination."""

from datetime import datetime, timedelta, timezone

from app.core.totp import totp_at
from app.models.system import SystemSetting
from app.models.user import User, UserSession


def _set_setting(session_factory, key: str, value: str) -> None:
    with session_factory() as db:
        row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        assert row is not None, f"missing default setting {key}"
        row.value = value
        db.commit()


def test_login_lockout_and_cooldown_expiry(test_env):
    client, SessionLocal = test_env
    email = "admin@teampulse.com"
    bad = {"email": email, "password": "WrongPassword1!"}

    for _ in range(4):
        assert client.post("/api/auth/login", json=bad).status_code == 401

    # The fifth failure locks the account (default max_login_attempts=5).
    locked = client.post("/api/auth/login", json=bad)
    assert locked.status_code == 423
    assert int(locked.headers["Retry-After"]) > 0

    # Correct credentials are still refused while the lock is active.
    assert client.post("/api/auth/login", json={"email": email, "password": "Admin@12345!"}).status_code == 423

    # Moving the lock into the past allows a normal login again.
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        user.locked_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    ok = client.post("/api/auth/login", json={"email": email, "password": "Admin@12345!"})
    assert ok.status_code == 200, ok.text
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        assert user.failed_login_attempts == 0
        assert user.locked_until is None


def test_runtime_password_min_length_is_enforced(test_env):
    client, SessionLocal = test_env
    headers = _login(client)
    _set_setting(SessionLocal, "password_min_length", "12")

    short = client.post(
        "/api/users",
        headers=headers,
        json={
            "email": "short@company.com",
            "full_name": "Short Password",
            "password": "Sh0rtPass",  # 9 chars, passes the schema's baseline but not runtime 12
            "role": "hr",
        },
    )
    assert short.status_code == 400, short.text
    assert "12" in short.json()["detail"]

    long_ok = client.post(
        "/api/users",
        headers=headers,
        json={
            "email": "long@company.com",
            "full_name": "Long Password",
            "password": "L0ngEnoughPassword!",
            "role": "hr",
        },
    )
    assert long_ok.status_code == 201, long_ok.text


def test_session_timeout_setting_controls_session_expiry(test_env):
    client, SessionLocal = test_env
    _set_setting(SessionLocal, "session_timeout_minutes", "5")

    res = client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"})
    assert res.status_code == 200, res.text

    with SessionLocal() as db:
        session = db.query(UserSession).filter(UserSession.jti == res.json()["session_id"]).first()
        assert session is not None
        expires = session.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        remaining = (expires - datetime.now(timezone.utc)).total_seconds()
        assert 0 < remaining <= 5 * 60 + 30


def test_totp_enrollment_and_two_step_login(test_env):
    client, SessionLocal = test_env
    headers = _login(client)

    setup = client.post("/api/auth/2fa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")

    bad = client.post("/api/auth/2fa/enable", headers=headers, json={"code": "000000"})
    assert bad.status_code == 400

    enabled = client.post("/api/auth/2fa/enable", headers=headers, json={"code": totp_at(secret)})
    assert enabled.status_code == 200, enabled.text

    assert client.get("/api/auth/2fa/status", headers=headers).json()["enabled"] is True

    # Password alone no longer returns an access token.
    step_one = client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"})
    assert step_one.status_code == 200, step_one.text
    body = step_one.json()
    assert body["requires_2fa"] is True
    assert body["access_token"] == ""
    assert body["challenge_token"]

    wrong = client.post(
        "/api/auth/2fa/login",
        json={"challenge_token": body["challenge_token"], "code": "000000"},
    )
    assert wrong.status_code == 401

    step_two = client.post(
        "/api/auth/2fa/login",
        json={"challenge_token": body["challenge_token"], "code": totp_at(secret)},
    )
    assert step_two.status_code == 200, step_two.text
    assert step_two.json()["access_token"]

    # Disabling requires the account password and restores password-only login.
    assert (
        client.post("/api/auth/2fa/disable", headers=headers, json={"password": "wrong"}).status_code == 400
    )
    assert (
        client.post("/api/auth/2fa/disable", headers=headers, json={"password": "Admin@12345!"}).status_code
        == 200
    )
    assert client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"}).json()[
        "requires_2fa"
    ] is False


def test_require_2fa_policy_blocks_unenrolled_staff(test_env):
    client, SessionLocal = test_env
    admin_headers = _login(client)

    created = client.post(
        "/api/users",
        headers=admin_headers,
        json={"email": "hr2@company.com", "full_name": "HR Two", "password": "Password123!", "role": "hr"},
    )
    assert created.status_code == 201, created.text

    _set_setting(SessionLocal, "require_2fa", "true")

    blocked = client.post("/api/auth/login", json={"email": "hr2@company.com", "password": "Password123!"})
    assert blocked.status_code == 403
    assert "Two-factor" in blocked.json()["detail"]

    # Super Admin keeps a documented bootstrap escape hatch.
    assert client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"}).status_code == 200


def test_users_and_employees_pagination_headers(test_env):
    client, _ = test_env
    headers = _login(client)

    for i in range(3):
        res = client.post(
            "/api/employees",
            headers=headers,
            json={
                "employee_code": f"PG{i:03d}",
                "full_name": f"Paged Employee {i}",
                "email": f"paged{i}@company.com",
                "department": "Engineering",
                "designation": "Engineer",
            },
        )
        assert res.status_code == 201, res.text

    employees = client.get("/api/employees?limit=2&offset=0", headers=headers)
    assert employees.status_code == 200
    assert len(employees.json()) == 2
    assert employees.headers["X-Total-Count"] == "3"

    users = client.get("/api/users?limit=1&offset=0", headers=headers)
    assert users.status_code == 200
    assert len(users.json()) == 1
    assert int(users.headers["X-Total-Count"]) >= 1


def _login(client):
    res = client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
