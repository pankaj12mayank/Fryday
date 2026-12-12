"""Regression coverage for hardening work: deletions, activity logs and approval gates."""

import re

from tests.conftest import login_headers


def _employee(client, headers, code="EMP7001", name="Hardening User"):
    res = client.post(
        "/api/employees",
        headers=headers,
        json={
            "employee_code": code,
            "full_name": name,
            "email": f"{code.lower()}@example.com",
            "department": "Engineering",
            "designation": "Engineer",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _scrum_batch(client, headers, employee_id, *, report_date="2026-12-08", file_hash="hash-1"):
    res = client.post(
        "/api/uploads/scrum/commit",
        headers=headers,
        json={
            "report_date": report_date,
            "period_type": "daily",
            "original_filename": "scrum.xlsx",
            "file_hash": file_hash,
            "overwrite_existing": False,
            "rows": [
                {
                    "include": True,
                    "employee_id": employee_id,
                    "raw_employee_name": "Hardening User",
                    "project_name": "Project Hardening",
                    "completed_tasks": "Validated upload",
                    "pending_tasks": "None",
                    "match_status": "matched",
                    "match_confidence": 1.0,
                }
            ],
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_upload_batch_delete_is_blocked_after_signoff(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    emp = _employee(client, admin_h)

    unsigned = _scrum_batch(client, admin_h, emp["id"], file_hash="unsigned-hash")
    listed = {b["id"]: b for b in client.get("/api/uploads/batches", headers=admin_h).json()}
    assert listed[unsigned["id"]]["deletable"] is True
    assert listed[unsigned["id"]]["is_locked"] is False

    deleted = client.delete(f"/api/uploads/batches/{unsigned['id']}", headers=admin_h)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert all(b["id"] != unsigned["id"] for b in client.get("/api/uploads/batches", headers=admin_h).json())

    signed = _scrum_batch(client, admin_h, emp["id"], file_hash="signed-hash")
    hr_eval = client.post(
        "/api/hr-evaluations",
        headers=admin_h,
        json={
            "employee_id": emp["id"],
            "period_type": "monthly",
            "evaluation_date": "2026-12-08",
            "period_month": "2026-12",
            "attendance_score": 92,
            "punctuality_score": 90,
            "leave_compliance_score": 95,
            "conduct_engagement_score": 88,
            "submit_for_approval": True,
        },
    )
    assert hr_eval.status_code == 201, hr_eval.text
    decision = client.post(
        f"/api/hr-evaluations/{hr_eval.json()['id']}/decision",
        headers=admin_h,
        json={"decision": "approved", "remarks": "Signed off for guard test"},
    )
    assert decision.status_code == 200, decision.text

    locked_list = {b["id"]: b for b in client.get("/api/uploads/batches", headers=admin_h).json()}
    assert locked_list[signed["id"]]["is_locked"] is True
    assert locked_list[signed["id"]]["deletable"] is False
    blocked = client.delete(f"/api/uploads/batches/{signed['id']}", headers=admin_h)
    assert blocked.status_code == 409
    assert "signed off" in blocked.json()["detail"].lower()

    # Empty commits are rejected instead of reporting a successful empty import.
    empty = client.post(
        "/api/uploads/scrum/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-09",
            "period_type": "daily",
            "original_filename": "empty.xlsx",
            "file_hash": "empty-hash",
            "rows": [],
        },
    )
    assert empty.status_code == 422


def test_unified_activity_logs_and_per_page_clear(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "hr-logs@co.com", "full_name": "HR Logs", "password": "Password1!", "role": "hr"},
    )
    hr_h = login_headers(client, "hr-logs@co.com", "Password1!")

    logs = client.get("/api/system/logs?category=all&limit=20", headers=admin_h).json()
    assert logs["items"] and logs["counts"]["all"] >= 1
    assert logs["counts"]["session"] >= 1
    assert any(item["category"] == "session" for item in logs["items"])

    # Category counts describe the whole filtered set, not only the selected tab.
    sessions = client.get("/api/system/logs?category=session&limit=20", headers=admin_h).json()
    assert sessions["counts"]["audit"] >= 1
    assert all(item["category"] == "session" for item in sessions["items"])

    audit_item = next(item for item in logs["items"] if item["category"] in ("audit", "security"))
    cleared = client.post(
        "/api/system/logs/clear",
        headers=admin_h,
        json={"ids": [audit_item["id"]], "scope": "all"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["deleted"] >= 1

    active = next(item for item in sessions["items"] if item["status"] == "active")
    protected = client.post(
        "/api/system/logs/clear",
        headers=admin_h,
        json={"ids": [active["id"]], "scope": "all"},
    )
    assert protected.status_code == 409

    assert client.get("/api/system/logs", headers=hr_h).status_code == 200
    assert client.post("/api/system/logs/clear", headers=hr_h, json={"ids": [audit_item["id"]]}).status_code == 403
    assert client.post("/api/system/logs/clear", headers=admin_h, json={"ids": []}).status_code == 400

    # A Project Manager sees only their own activity, never another user's rows.
    client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "pm-logs@co.com", "full_name": "PM Logs", "password": "Password1!", "role": "project_manager"},
    )
    pm_h = login_headers(client, "pm-logs@co.com", "Password1!")
    pm_logs = client.get("/api/system/logs?category=all&limit=200", headers=pm_h).json()
    assert pm_logs["items"]
    assert all(item["actor"] == "pm-logs@co.com" for item in pm_logs["items"])

    # Clearing IDs that no longer exist reports an error instead of fake success.
    missing = client.post("/api/system/logs/clear", headers=admin_h, json={"ids": ["audit-999999"], "scope": "all"})
    assert missing.status_code == 404


def test_backup_delete_endpoint(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    created = client.post("/api/backups", headers=admin_h)
    assert created.status_code == 201, created.text
    filename = created.json()["filename"]

    deleted = client.delete(f"/api/backups/{filename}", headers=admin_h)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert all(item["filename"] != filename for item in client.get("/api/backups", headers=admin_h).json())

    assert client.delete(f"/api/backups/{filename}", headers=admin_h).status_code == 404
    assert client.delete("/api/backups/..%2Fsecret.zip", headers=admin_h).status_code in (400, 404)
    audit = client.get("/api/audit-logs?action=DB_BACKUP_DELETED", headers=admin_h).json()
    assert any(row["entity_id"] == filename for row in audit)


def test_monthly_signoff_sequence_and_terminal_states(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    emp = _employee(client, admin_h, code="EMP7002", name="Gate User")

    from app.models.evaluation import MonthlyEvaluation

    with SessionLocal() as db:
        monthly = MonthlyEvaluation(employee_id=emp["id"], period_month="2026-12")
        db.add(monthly)
        db.commit()
        monthly_id = monthly.id

    # PMO and management cannot skip the HR gate.
    assert client.post(f"/api/monthly/{monthly_id}/pmo-approve", headers=admin_h, json={"decision": "approved"}).status_code == 409
    assert client.post(f"/api/monthly/{monthly_id}/management-approve", headers=admin_h, json={"decision": "approved"}).status_code == 409

    # Rejection requires a reason, and HR is terminal once recorded.
    assert client.post(f"/api/monthly/{monthly_id}/hr-approve", headers=admin_h, json={"decision": "rejected"}).status_code == 400
    hr_ok = client.post(f"/api/monthly/{monthly_id}/hr-approve", headers=admin_h, json={"decision": "approved", "remarks": "HR complete"})
    assert hr_ok.status_code == 200 and hr_ok.json()["status"] == "hr_approved"
    assert client.post(f"/api/monthly/{monthly_id}/hr-approve", headers=admin_h, json={"decision": "approved", "remarks": "again"}).status_code == 409

    assert client.post(f"/api/monthly/{monthly_id}/pmo-approve", headers=admin_h, json={"decision": "rejected"}).status_code == 400
    pmo_ok = client.post(f"/api/monthly/{monthly_id}/pmo-approve", headers=admin_h, json={"decision": "approved", "remarks": "PMO complete"})
    assert pmo_ok.status_code == 200 and pmo_ok.json()["status"] == "finalized"
    assert client.post(f"/api/monthly/{monthly_id}/pmo-approve", headers=admin_h, json={"decision": "approved"}).status_code == 409

    mgmt = client.post(f"/api/monthly/{monthly_id}/management-approve", headers=admin_h, json={"decision": "approved", "remarks": "Signed"})
    assert mgmt.status_code == 200 and mgmt.json()["status"] == "finalized"
    assert client.post(f"/api/monthly/{monthly_id}/management-approve", headers=admin_h, json={"decision": "approved"}).status_code == 409


def test_hr_evaluation_decision_guards(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    emp = _employee(client, admin_h, code="EMP7003", name="Guard Eval User")

    draft = client.post(
        "/api/hr-evaluations",
        headers=admin_h,
        json={
            "employee_id": emp["id"],
            "period_type": "monthly",
            "evaluation_date": "2026-12-08",
            "period_month": "2026-12",
            "attendance_score": 80,
            "punctuality_score": 80,
            "leave_compliance_score": 80,
            "conduct_engagement_score": 80,
        },
    )
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    assert client.post(f"/api/hr-evaluations/{draft_id}/decision", headers=admin_h, json={"decision": "rejected"}).status_code == 400

    approved = client.post(f"/api/hr-evaluations/{draft_id}/decision", headers=admin_h, json={"decision": "approved", "remarks": "Approved once"})
    assert approved.status_code == 200
    assert client.post(f"/api/hr-evaluations/{draft_id}/decision", headers=admin_h, json={"decision": "approved", "remarks": "Again"}).status_code == 409


def test_mcp_token_create_and_delete(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    me = client.get("/api/auth/me", headers=admin_h).json()

    created = client.post(
        "/api/mcp/tokens",
        headers=admin_h,
        json={"name": "qa-token", "user_id": me["id"], "expires_in_days": 7, "rate_limit_per_minute": 10},
    )
    assert created.status_code == 201, created.text
    token_id = created.json()["id"]
    assert created.json()["token"].startswith("fryday_mcp_")

    deleted = client.delete(f"/api/mcp/tokens/{token_id}", headers=admin_h)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert all(t["id"] != token_id for t in client.get("/api/mcp/tokens", headers=admin_h).json())
    assert client.delete(f"/api/mcp/tokens/{token_id}", headers=admin_h).status_code == 404

    audit = client.get("/api/audit-logs?action=MCP_TOKEN_DELETED", headers=admin_h).json()
    assert any(str(row["entity_id"]) == str(token_id) for row in audit)

    # Built-in tools survive token deletion.
    tools = client.get("/api/mcp/tools", headers=admin_h).json()["tools"]
    assert any(t["name"] == "get_missing_eods" for t in tools)


def test_upload_batch_status_skipped_and_resolution_flow(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    emp = _employee(client, admin_h, code="EMP7004", name="Status User")

    # First import saves a record.
    _scrum_batch(client, admin_h, emp["id"], report_date="2026-12-10", file_hash="status-1")
    # Second import for the same employee/day is preserved (overwrite not confirmed)
    # and the batch is reported as skipped instead of a misleading partial success.
    second = _scrum_batch(client, admin_h, emp["id"], report_date="2026-12-10", file_hash="status-2")
    batches = {b["id"]: b for b in client.get("/api/uploads/batches", headers=admin_h).json()}
    assert batches[second["id"]]["status"] == "skipped"
    assert batches[second["id"]]["total_records"] == 0

    # An unmatched row makes the batch partial; resolving it flips the batch to processed.
    unmatched_batch = client.post(
        "/api/uploads/scrum/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-11",
            "period_type": "daily",
            "original_filename": "unmatched.xlsx",
            "file_hash": "status-unmatched",
            "overwrite_existing": True,
            "rows": [
                {
                    "include": True,
                    "employee_id": None,
                    "raw_employee_name": "Totally Unknown Person",
                    "project_name": "Project Status",
                    "completed_tasks": "Needs manual mapping",
                    "pending_tasks": "None",
                    "match_status": "unmatched",
                    "match_confidence": 0.0,
                }
            ],
        },
    )
    assert unmatched_batch.status_code == 200, unmatched_batch.text
    batch_id = unmatched_batch.json()["id"]
    batches = {b["id"]: b for b in client.get("/api/uploads/batches", headers=admin_h).json()}
    assert batches[batch_id]["status"] == "partial"
    assert batches[batch_id]["unmatched_records"] == 1

    queue = client.get("/api/uploads/unmatched", headers=admin_h).json()
    target = next(item for item in queue if item["record_type"] == "scrum" and item["raw_identifier"] == "Totally Unknown Person")
    resolved = client.post(
        "/api/uploads/resolve-unmatched",
        headers=admin_h,
        json={"record_type": "scrum", "record_id": target["record_id"], "employee_id": emp["id"], "save_alias": True},
    )
    assert resolved.status_code == 200, resolved.text
    batches = {b["id"]: b for b in client.get("/api/uploads/batches", headers=admin_h).json()}
    assert batches[batch_id]["status"] == "processed"
    assert batches[batch_id]["matched_records"] == 1
    assert batches[batch_id]["unmatched_records"] == 0


def test_admin_action_progresses_challenges(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.get("/api/challenges/me", headers=admin_h)  # creates this period's missions
    created = client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "xp-admin@co.com", "full_name": "XP Admin Action", "password": "Password1!", "role": "hr"},
    )
    assert created.status_code == 201, created.text

    summary = client.get("/api/challenges/me", headers=admin_h).json()
    daily = {m["key"]: m for m in summary["today_missions"]}
    weekly = {m["key"]: m for m in summary["weekly_missions"]}
    # Daily missions are excused on non-working days (e.g. weekends).
    if daily["sa_ops_daily"]["status"] != "excused":
        assert daily["sa_ops_daily"]["progress"] >= 1
        assert daily["sa_ops_daily"]["status"] == "completed"
    assert weekly["sa_admin_week"]["progress"] >= 1
    assert summary["stats"]["xp_total"] >= 5

    # Five real admin actions complete the weekly mission and pay its bonus.
    for i in range(4):
        created = client.post(
            "/api/users",
            headers=admin_h,
            json={"email": f"xp-admin-{i}@co.com", "full_name": f"XP Admin {i}", "password": "Password1!", "role": "hr"},
        )
        assert created.status_code == 201, created.text
    summary = client.get("/api/challenges/me", headers=admin_h).json()
    weekly = {m["key"]: m for m in summary["weekly_missions"]}
    assert weekly["sa_admin_week"]["progress"] >= 5
    assert weekly["sa_admin_week"]["status"] == "completed"
    assert weekly["sa_admin_week"]["xp_awarded"] == 30


def test_password_reset_flow(test_env, monkeypatch):
    client, _ = test_env
    sent = {}

    def fake_send(db, *, to, subject, html_body, text_body=None):
        sent.update({"to": to, "subject": subject, "body": html_body})
        return {"sent": True, "recipients": [to]}

    monkeypatch.setattr("app.api.auth.send_email", fake_send)

    generic = client.post("/api/auth/forgot-password", json={"email": "admin@teampulse.com"})
    assert generic.status_code == 200
    assert sent["to"] == "admin@teampulse.com"
    token = re.search(r"reset=([^\"]+)", sent["body"]).group(1)

    weak = client.post("/api/auth/reset-password", json={"token": token, "new_password": "weak"})
    assert weak.status_code == 422

    ok = client.post("/api/auth/reset-password", json={"token": token, "new_password": "NewAdmin@12345"})
    assert ok.status_code == 200, ok.text

    # A reset link is single-use.
    reused = client.post("/api/auth/reset-password", json={"token": token, "new_password": "Another@12345"})
    assert reused.status_code == 400

    assert client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "Admin@12345!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "admin@teampulse.com", "password": "NewAdmin@12345"}).status_code == 200

    # Unknown emails get the same generic answer (no account enumeration).
    unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200
    assert unknown.json() == generic.json()


def test_public_seo_endpoints(test_env):
    client, _ = test_env
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Sitemap:" in robots.text and "Disallow: /api/" in robots.text

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "<urlset" in sitemap.text and "<loc>" in sitemap.text

    llms = client.get("/llms.txt")
    assert llms.status_code == 200
    assert llms.text.startswith("# Fryday")
    assert "## Links" in llms.text

    index = client.get("/")
    assert index.status_code == 200
    assert 'property="og:title"' in index.text
    assert "application/ld+json" in index.text
    assert "FAQPage" in index.text
    assert 'rel="canonical"' in index.text


def test_app_shell_and_download_metadata_are_public(test_env):
    client, _ = test_env
    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers.get("service-worker-allowed") == "/"
    assert "fryday" in sw.text.lower()

    downloads = client.get("/api/app/downloads")
    assert downloads.status_code == 200
    body = downloads.json()
    assert body["pwa"]["available"] is True
    assert set(body["platforms"]) == {"windows"}
    assert all("available" in info for info in body["platforms"].values())
