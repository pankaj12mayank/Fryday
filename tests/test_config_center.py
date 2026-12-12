"""Tests for Config Center: validation, secrets masking, permissions, audit, and test connections."""

from app.models.system import AuditLog, SystemSetting
from app.core.secrets import decrypt_secret
from tests.conftest import login_headers


def test_config_center_validation_and_audit(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # HR+PMO must sum to 100
    bad = client.put("/api/settings", headers=admin_h, json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "60"}})
    assert bad.status_code == 400
    assert "sum to exactly 100" in str(bad.json().get("detail", "")).lower() or "100" in str(bad.json())

    # HR sub-weights must sum to 100
    bad_hr = client.put(
        "/api/settings",
        headers=admin_h,
        json={"settings": {"hr_attendance_weight": "60", "hr_punctuality_weight": "30", "hr_compliance_weight": "20"}},
    )
    assert bad_hr.status_code == 400

    # PMO sub-weights must sum to 100
    bad_pmo = client.put(
        "/api/settings",
        headers=admin_h,
        json={"settings": {"pmo_scrum_weight": "30", "pmo_eod_weight": "30", "pmo_delivery_weight": "30"}},
    )
    assert bad_pmo.status_code == 400

    # Valid update succeeds and is audited with old/new
    ok = client.put(
        "/api/settings",
        headers=admin_h,
        json={"settings": {"hr_weight_pct": "45", "pmo_weight_pct": "55"}},
    )
    assert ok.status_code == 200, ok.text

    with SessionLocal() as db:
        logs = db.query(AuditLog).filter(AuditLog.action.in_(["UPDATE_SETTINGS", "UPDATE_CONFIG_SETTINGS"])).order_by(AuditLog.id.desc()).all()
        assert logs
        # At least one log should contain change details
        details_blob = str([log.details for log in logs[:5]])
        assert "hr_weight_pct" in details_blob or "changes" in details_blob


def test_config_center_secrets_never_returned_in_full(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Set a secret
    secret_value = "SuperSecretSMTPPassword123!"
    res = client.put(
        "/api/settings",
        headers=admin_h,
        json={"settings": {"smtp_password": secret_value}},
    )
    assert res.status_code == 200, res.text

    # GET /api/settings must not return the full secret
    settings = client.get("/api/settings", headers=admin_h).json()
    smtp = next((s for s in settings if s["key"] == "smtp_password"), None)
    assert smtp is not None
    assert smtp["value"] != secret_value
    assert "SuperSecret" not in smtp["value"]
    assert smtp.get("is_secret") is True

    # Verify encrypted at rest in DB
    with SessionLocal() as db:
        row = db.query(SystemSetting).filter(SystemSetting.key == "smtp_password").first()
        assert row is not None
        assert row.is_secret is True
        assert row.value != secret_value
        assert decrypt_secret(row.value) == secret_value

    # Config center tab endpoint also masks
    tab = client.get("/api/config-center/settings/data_sources", headers=admin_h)
    assert tab.status_code == 200
    tab_settings = tab.json().get("settings", {})
    if "smtp_password" in tab_settings:
        assert tab_settings["smtp_password"] != secret_value
        assert "SuperSecret" not in str(tab_settings["smtp_password"])


def test_config_center_permissions_and_test_connection(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create HR and PM users
    client.post("/api/users", headers=admin_h, json={"email": "hrcfg@co.com", "full_name": "HR Cfg", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmcfg@co.com", "full_name": "PM Cfg", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hrcfg@co.com", "Password1!")
    pm_h = login_headers(client, "pmcfg@co.com", "Password1!")

    # HR can read settings (read-only relevant view) but cannot update
    r_hr_get = client.get("/api/settings", headers=hr_h)
    assert r_hr_get.status_code == 200
    r_hr_put = client.put("/api/settings", headers=hr_h, json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "50"}})
    assert r_hr_put.status_code == 403

    # PM can update ordinary workspace settings but not scoring/security ones.
    r_pm_put = client.put("/api/settings", headers=pm_h, json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "50"}})
    assert r_pm_put.status_code == 400
    r_pm_ok = client.put("/api/settings", headers=pm_h, json={"settings": {"org_phone": "+91-00000"}})
    assert r_pm_ok.status_code == 200, r_pm_ok.text
    r_sa_put = client.put("/api/settings", headers=admin_h, json={"settings": {"hr_weight_pct": "40", "pmo_weight_pct": "60"}})
    assert r_sa_put.status_code == 200, r_sa_put.text

    # HR cannot test connections, PM/SA can
    assert client.post("/api/config-center/test-connection", headers=hr_h, json={"source": "smtp"}).status_code == 403
    # PM can call test connection (will fail gracefully due to missing creds, but endpoint works)
    pm_test = client.post("/api/config-center/test-connection", headers=pm_h, json={"source": "smtp"})
    assert pm_test.status_code == 200
    assert "success" in pm_test.json()

    sa_test = client.post("/api/config-center/test-connection", headers=admin_h, json={"source": "smart_assist"})
    assert sa_test.status_code == 200
    assert sa_test.json()["source"] == "smart_assist"

    # Tabs endpoint available to authenticated users
    tabs = client.get("/api/config-center/tabs", headers=hr_h)
    assert tabs.status_code == 200
    assert "tabs" in tabs.json()


def test_config_center_risky_meta_and_backup_still_works(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    meta = client.get("/api/config-center/meta/risky", headers=admin_h)
    assert meta.status_code == 200
    body = meta.json()
    assert "risky_keys" in body
    assert "hr_weight_pct" in body["risky_keys"]
    assert "smtp_password" in body["secret_keys"]

    # Existing backup feature still works
    bk = client.post("/api/backups", headers=admin_h)
    assert bk.status_code == 201
    lst = client.get("/api/backups", headers=admin_h)
    assert lst.status_code == 200
    assert len(lst.json()) >= 1
