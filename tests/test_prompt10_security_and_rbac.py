"""Tests for Prompt 10 – Security, RBAC Matrix, Sessions, CSRF, Upload Validation, Backups & HTTPS Headers."""

import json
from zipfile import ZipFile

from app.core.security import hash_password
from app.models.user import User, UserSession
from tests.conftest import create_pm_project, login_headers


def test_password_policy_sessions_csrf_and_security_headers(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # 1. Weak passwords rejected (422)
    for bad_pw in ("short", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere"):
        r = client.post(
            "/api/users",
            headers=admin_h,
            json={"email": "weak@co.com", "full_name": "Weak", "password": bad_pw, "role": "hr"},
        )
        assert r.status_code == 422, f"Weak password unexpectedly accepted: {bad_pw}"

    # 2. Password stored as bcrypt hash, never plaintext
    r_ok = client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "secuser@co.com", "full_name": "Sec User", "password": "StrongPass1!", "role": "project_manager"},
    )
    assert r_ok.status_code == 201
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == "secuser@co.com").first()
        assert u is not None
        assert u.password_hash.startswith("$2b$") and "StrongPass1!" not in u.password_hash

    # 3. Failed login logged in AuditLog
    bad_login = client.post("/api/auth/login", json={"email": "secuser@co.com", "password": "WrongPassword9!"})
    assert bad_login.status_code == 401
    aud = client.get("/api/audit-logs?action=LOGIN_FAILED", headers=admin_h).json()
    assert any(a["details"].get("email") == "secuser@co.com" for a in aud)

    # 4. Login issues JWT + Session + Cookies + CSRF + Security Headers
    login_res = client.post(
        "/api/auth/login",
        json={"email": "secuser@co.com", "password": "StrongPass1!"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert body["session_id"] and body["csrf_token"]
    assert login_res.headers.get("x-content-type-options") == "nosniff"
    assert login_res.headers.get("x-frame-options") == "DENY"
    assert "content-security-policy" in {k.lower() for k in login_res.headers.keys()}
    assert "strict-transport-security" in {k.lower() for k in login_res.headers.keys()}

    token = body["access_token"]
    csrf = body["csrf_token"]
    jti = body["session_id"]

    # Sessions list contains current session
    sess_list = client.get("/api/auth/sessions", headers={"Authorization": f"Bearer {token}"})
    assert sess_list.status_code == 200
    assert any(s["jti"] == jti and s["is_current"] and not s["is_revoked"] for s in sess_list.json())

    # 5. Cookie-based CSRF enforcement (without Bearer header)
    # Create an isolated cookie client context using explicit Cookie header without Authorization
    cookie_header = f"teampulse_access={token}; teampulse_csrf={csrf}"
    # Missing X-CSRF-Token -> 403
    no_csrf = client.post(
        "/api/projects",
        headers={"Cookie": cookie_header},
        json={"project_code": "CSRF1", "name": "CSRF Project"},
    )
    assert no_csrf.status_code == 403, no_csrf.text
    assert "csrf" in no_csrf.json()["detail"].lower()

    # Wrong X-CSRF-Token -> 403
    bad_csrf = client.post(
        "/api/projects",
        headers={"Cookie": cookie_header, "X-CSRF-Token": "tampered-token"},
        json={"project_code": "CSRF1", "name": "CSRF Project"},
    )
    assert bad_csrf.status_code == 403

    # Valid X-CSRF-Token -> 201
    good_csrf = client.post(
        "/api/projects",
        headers={"Cookie": cookie_header, "X-CSRF-Token": csrf},
        json={"project_code": "CSRF1", "name": "CSRF Project"},
    )
    assert good_csrf.status_code == 201, good_csrf.text

    # 6. Logout revokes session -> reused token immediately rejected (401)
    lo = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert lo.status_code == 200
    revoked_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert revoked_me.status_code == 401

    with SessionLocal() as db:
        sess_db = db.query(UserSession).filter(UserSession.jti == jti).first()
        assert sess_db is not None and sess_db.is_revoked is True


def test_file_upload_validation_and_database_backups(test_env, tmp_path):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.post("/api/users", headers=admin_h, json={"email": "hr10@co.com", "full_name": "HR 10", "password": "Password1!", "role": "hr"})
    hr_h = login_headers(client, "hr10@co.com", "Password1!")

    # Disallowed extension (.exe)
    bad_ext = client.post(
        "/api/uploads/scrum/preview",
        headers=admin_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert bad_ext.status_code == 415

    # Spoofed PDF (invalid magic bytes)
    fake_pdf = client.post(
        "/api/uploads/scrum-pdf",
        headers=admin_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("not_real.pdf", b"<script>alert(1)</script>", "application/pdf")},
    )
    assert fake_pdf.status_code == 415

    # Spoofed XLSX (not ZIP PK signature)
    fake_xlsx = client.post(
        "/api/uploads/hrms-excel",
        headers=hr_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("fake.xlsx", b"not-a-zip-workbook", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert fake_xlsx.status_code == 415

    # Script payload masquerading as CSV
    bad_csv = client.post(
        "/api/uploads/eod-bulk/preview",
        headers=admin_h,
        data={"eod_date": "2026-12-03"},
        files={"file": ("xss.csv", b"<!DOCTYPE html><script>alert(1)</script>", "text/csv")},
    )
    assert bad_csv.status_code == 415

    # Failed upload logged in Audit Logs
    aud = client.get("/api/audit-logs?action=UPLOAD_VALIDATION_FAILED", headers=admin_h).json()
    assert len(aud) >= 3

    # Database backups: non-admin denied (403)
    assert client.post("/api/backups", headers=hr_h).status_code == 403
    assert client.get("/api/backups", headers=hr_h).status_code == 403

    # Admin creates & downloads verified ZIP backup
    bk = client.post("/api/backups", headers=admin_h)
    assert bk.status_code == 201, bk.text
    b_info = bk.json()
    assert b_info["filename"].startswith("Fryday_backup_") and b_info["filename"].endswith((".zip", ".zip.enc"))
    assert b_info["table_count"] >= 15 and b_info["total_rows"] >= 1

    lst = client.get("/api/backups", headers=admin_h)
    assert lst.status_code == 200 and any(x["filename"] == b_info["filename"] for x in lst.json())

    dl = client.get(f"/api/backups/{b_info['filename']}/download", headers=admin_h)
    assert dl.status_code == 200
    if b_info["encrypted"]:
        from app.services.backup_service import decrypt_backup_file

        saved = tmp_path / b_info["filename"]
        saved.write_bytes(dl.content)
        zip_path = decrypt_backup_file(saved, tmp_path / "decrypted.zip")
    else:
        zip_path = tmp_path / "backup.zip"
        zip_path.write_bytes(dl.content)
    with ZipFile(zip_path, "r") as zf:
        assert "manifest.json" in zf.namelist()
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert "users" in manifest["tables"]
        assert "data/users.json" in manifest["sha256_files"]


def test_three_role_rbac_scoped_access_and_management_signoff(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Directory employees exist independently of login accounts.
    e1 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP1001", "full_name": "Kiran Rao", "email": "kiran@co.com", "department": "Eng", "designation": "Dev"},
    ).json()
    e2 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP1002", "full_name": "Meera Nair", "email": "meera@co.com", "department": "QA", "designation": "QA"},
    ).json()

    # One user per supported role.
    client.post("/api/users", headers=admin_h, json={"email": "hr_m@co.com", "full_name": "HR Role", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pm1_m@co.com", "full_name": "PM One", "password": "Password1!", "role": "project_manager"})
    client.post("/api/users", headers=admin_h, json={"email": "pm2_m@co.com", "full_name": "PM Two", "password": "Password1!", "role": "project_manager"})

    hr_h = login_headers(client, "hr_m@co.com", "Password1!")
    pm1_h = login_headers(client, "pm1_m@co.com", "Password1!")
    pm2_h = login_headers(client, "pm2_m@co.com", "Password1!")

    # Each PM owns a different project and only sees employees assigned to it.
    create_pm_project(client, pm1_h, [e1["id"]], code="PM1P", name="PM One Project")
    create_pm_project(client, pm2_h, [e2["id"]], code="PM2P", name="PM Two Project")

    # ---- HR permissions ----
    assert client.get("/api/dashboards/hr", headers=hr_h).status_code == 200
    assert client.get("/api/reports/preview?report_type=hr_monthly&period_month=2026-12", headers=hr_h).status_code == 200
    assert client.get("/api/reports/preview?report_type=attendance&period_month=2026-12", headers=hr_h).status_code == 200
    assert client.get("/api/reports/preview?report_type=pmo_monthly&period_month=2026-12", headers=hr_h).status_code == 403
    assert client.get("/api/reports/preview?report_type=management_summary&period_month=2026-12", headers=hr_h).status_code == 403
    assert client.get("/api/users", headers=hr_h).status_code == 200
    assert client.post(
        "/api/users",
        headers=hr_h,
        json={"email": "hr_cannot@co.com", "full_name": "Nope", "password": "Password1!", "role": "hr"},
    ).status_code == 403
    assert client.put(
        "/api/settings",
        headers=hr_h,
        json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "50"}},
    ).status_code == 403
    assert client.get("/api/audit-logs", headers=hr_h).status_code == 200
    assert client.post("/api/backups", headers=hr_h).status_code == 403

    # HR must not use PM-only operational endpoints.
    assert client.post(
        "/api/tasks",
        headers=hr_h,
        json={"title": "HR must not create tasks", "employee_id": e1["id"], "project_name": "PM One Project"},
    ).status_code == 403
    assert client.post(
        "/api/pmo-evaluations",
        headers=hr_h,
        json={"employee_id": e1["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": []},
    ).status_code == 403
    assert client.post(
        "/api/uploads/scrum/preview",
        headers=hr_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("scrum.csv", b"Members,Today\nKiran,Work\n", "text/csv")},
    ).status_code == 403

    # ---- project_manager permissions and project isolation ----
    assert client.get("/api/dashboards/pmo", headers=pm1_h).status_code == 200
    assert client.get("/api/dashboards/overview", headers=pm1_h).status_code == 200
    assert client.get("/api/reports/preview?report_type=pmo_monthly&period_month=2026-12", headers=pm1_h).status_code == 200
    assert client.get("/api/reports/preview?report_type=hr_monthly&period_month=2026-12", headers=pm1_h).status_code == 403
    assert client.get("/api/reports/preview?report_type=attendance&period_month=2026-12", headers=pm1_h).status_code == 403
    assert client.get("/api/reports/preview?report_type=management_summary&period_month=2026-12", headers=pm1_h).status_code == 403

    # PM can create Employee accounts only; HR/PM/SA management and
    # security/scoring settings are Super Admin only. No backup/restore rights.
    assert client.post(
        "/api/users",
        headers=pm1_h,
        json={"email": "pm_created@co.com", "full_name": "PM Created", "password": "Password1!", "role": "employee"},
    ).status_code == 201
    assert client.post(
        "/api/users",
        headers=pm1_h,
        json={"email": "pm_hr@co.com", "full_name": "PM Cannot HR", "password": "Password1!", "role": "hr"},
    ).status_code == 403
    assert client.put(
        "/api/settings",
        headers=pm1_h,
        json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "50"}},
    ).status_code == 400
    assert client.get("/api/audit-logs", headers=pm1_h).status_code == 200
    assert client.post("/api/backups", headers=pm1_h).status_code == 403

    # PM One cannot read PM Two's employee or project-linked data.
    assert [e["id"] for e in client.get("/api/employees", headers=pm1_h).json()] == [e1["id"]]
    assert client.get(f"/api/employees/{e1['id']}", headers=pm1_h).status_code == 200
    assert client.get(f"/api/employees/{e2['id']}", headers=pm1_h).status_code == 403
    assert client.get(f"/api/dashboards/employee/{e2['id']}", headers=pm1_h).status_code == 403
    assert client.get(f"/api/employees/{e1['id']}", headers=pm2_h).status_code == 403

    tk = client.post(
        "/api/tasks",
        headers=pm1_h,
        json={"title": "Auth Tests", "employee_id": e1["id"], "project_name": "PM One Project"},
    )
    assert tk.status_code == 201, tk.text
    assert client.post(
        "/api/tasks",
        headers=pm1_h,
        json={"title": "Cross project task", "employee_id": e2["id"], "project_name": "PM Two Project"},
    ).status_code == 403
    assert client.post(
        "/api/tasks",
        headers=pm2_h,
        json={"title": "Reverse cross project task", "employee_id": e1["id"], "project_name": "PM One Project"},
    ).status_code == 403
    assert [t["id"] for t in client.get("/api/tasks", headers=pm1_h).json()] == [tk.json()["id"]]

    # ---- super_admin permissions ----
    assert client.get("/api/reports/preview?report_type=management_summary&period_month=2026-12", headers=admin_h).status_code == 200
    assert client.post("/api/backups", headers=admin_h).status_code == 201

    # ---- Monthly sign-off: HR, PM, then super_admin only ----
    gen = client.post("/api/monthly/generate", headers=admin_h, json={"period_month": "2026-12"})
    assert gen.status_code == 200
    monthly = client.get("/api/monthly?period_month=2026-12", headers=admin_h).json()
    m1 = next(m for m in monthly if m["employee_id"] == e1["id"])
    m2 = next(m for m in monthly if m["employee_id"] == e2["id"])

    assert client.post(f"/api/monthly/{m1['id']}/hr-approve", headers=hr_h, json={"decision": "approved", "remarks": "HR ok"}).status_code == 200
    assert client.post(f"/api/monthly/{m1['id']}/pmo-approve", headers=pm2_h, json={"decision": "approved"}).status_code == 403
    assert client.post(f"/api/monthly/{m2['id']}/pmo-approve", headers=pm1_h, json={"decision": "approved"}).status_code == 403
    assert client.post(f"/api/monthly/{m1['id']}/pmo-approve", headers=pm1_h, json={"decision": "approved", "remarks": "PM ok"}).status_code == 200
    assert client.post(f"/api/monthly/{m1['id']}/management-approve", headers=pm1_h, json={"decision": "approved"}).status_code == 403
    assert client.post(f"/api/monthly/{m1['id']}/management-approve", headers=hr_h, json={"decision": "approved"}).status_code == 403
    mgmt_app = client.post(f"/api/monthly/{m1['id']}/management-approve", headers=admin_h, json={"decision": "approved", "remarks": "Executive sign-off"})
    assert mgmt_app.status_code == 200
    assert mgmt_app.json()["management_approval_status"] == "approved"
    assert mgmt_app.json()["status"] == "finalized"

    # ---- Employee role is valid again and is self-service only ----
    with SessionLocal() as db:
        db.add(
            User(
                email="legacy_emp@co.com",
                full_name="Legacy Employee",
                password_hash=hash_password("Password1!"),
                role="employee",
                is_active=True,
            )
        )
        db.commit()
    legacy_login = client.post("/api/auth/login", json={"email": "legacy_emp@co.com", "password": "Password1!"})
    assert legacy_login.status_code == 200, legacy_login.text
    legacy_token = legacy_login.json()["access_token"]
    legacy_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {legacy_token}"})
    assert legacy_me.status_code == 200
    assert legacy_me.json()["role"] == "employee"


def test_employee_role_self_service_access_and_permissions(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    e1 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP1001", "full_name": "Kiran Rao", "email": "kiran@co.com", "department": "Eng", "designation": "Dev"},
    ).json()
    e2 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP1002", "full_name": "Meera Nair", "email": "meera@co.com", "department": "QA", "designation": "QA"},
    ).json()

    created = client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "emp_self@co.com", "full_name": "Employee Self", "password": "Password1!", "role": "employee", "employee_id": e1["id"]},
    )
    assert created.status_code == 201, created.text

    emp_h = login_headers(client, "emp_self@co.com", "Password1!")
    me_res = client.get("/api/auth/me", headers=emp_h)
    assert me_res.status_code == 200
    assert me_res.json()["role"] == "employee"

    # Employee is denied management-only endpoints.
    assert client.get("/api/schedules", headers=emp_h).status_code == 403
    assert client.get("/api/users", headers=emp_h).status_code == 403
    assert client.get("/api/dashboards/hr", headers=emp_h).status_code == 403
    assert client.post("/api/backups", headers=emp_h).status_code == 403

    # Employee sees only its own directory entry.
    own_list = client.get("/api/employees", headers=emp_h).json()
    assert len(own_list) == 1 and own_list[0]["id"] == e1["id"]

    # Employee can read its own 360 dashboard but not other employees'.
    assert client.get("/api/dashboards/overview", headers=emp_h).status_code == 200
    assert client.get(f"/api/dashboards/employee/{e1['id']}", headers=emp_h).status_code == 200
    assert client.get(f"/api/dashboards/employee/{e2['id']}", headers=emp_h).status_code == 403
    assert client.get(f"/api/reports/dossier?employee_id={e2['id']}", headers=emp_h).status_code == 403

    # Employee can submit their own EOD (defaults to the linked profile)...
    own_eod = client.post(
        "/api/uploads/eod-single",
        headers=emp_h,
        json={"eod_date": "2026-12-10", "completed_tasks": "Finished onboarding tasks"},
    )
    assert own_eod.status_code == 201, own_eod.text
    assert own_eod.json()["employee_id"] == e1["id"]
    # ...but never for somebody else.
    other_eod = client.post(
        "/api/uploads/eod-single",
        headers=emp_h,
        json={"employee_id": e2["id"], "eod_date": "2026-12-10", "completed_tasks": "Not mine"},
    )
    assert other_eod.status_code == 403
    # The EOD list stays scoped to the employee's own records.
    own_eods = client.get("/api/uploads/eod", headers=emp_h).json()
    assert own_eods and all(r["employee_id"] == e1["id"] for r in own_eods)