"""Tests for MCP server: token auth, role/project scope, confirm requirement, and audit logging."""

from datetime import date

from app.models.system import AuditLog
from tests.conftest import create_pm_project, login_headers


def _setup_two_pms(client):
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # PM A
    r = client.post("/api/users", headers=admin_h, json={"email": "pm.a@co.com", "full_name": "PM A", "password": "Password1!", "role": "project_manager"})
    assert r.status_code == 201
    pm_a_user = r.json()
    # PM B
    r = client.post("/api/users", headers=admin_h, json={"email": "pm.b@co.com", "full_name": "PM B", "password": "Password1!", "role": "project_manager"})
    assert r.status_code == 201
    pm_b_user = r.json()

    # Employees
    e1 = client.post("/api/employees", headers=admin_h, json={"employee_code": "MCP_E1", "full_name": "MCP Emp 1", "email": "mcp1@co.com", "department": "Eng", "designation": "Dev"})
    e2 = client.post("/api/employees", headers=admin_h, json={"employee_code": "MCP_E2", "full_name": "MCP Emp 2", "email": "mcp2@co.com", "department": "Eng", "designation": "Dev"})
    assert e1.status_code == 201 and e2.status_code == 201
    e1_id = e1.json()["id"]
    e2_id = e2.json()["id"]

    pm_a_h = login_headers(client, "pm.a@co.com", "Password1!")
    pm_b_h = login_headers(client, "pm.b@co.com", "Password1!")
    p1 = create_pm_project(client, pm_a_h, [e1_id], code="MCPA", name="MCP Project A")
    p2 = create_pm_project(client, pm_b_h, [e2_id], code="MCPB", name="MCP Project B")

    # Seed EOD for employee 2 only (so employee 1 is missing)
    today = date.today().isoformat()
    up = client.post(
        "/api/uploads/eod-single",
        headers=admin_h,
        json={
            "employee_id": e2_id,
            "eod_date": today,
            "project_name": "MCP Project B",
            "completed_tasks": "Did work",
            "pending_tasks": "",
            "blockers": "",
            "planned_next": "Next work",
        },
    )
    assert up.status_code == 201, up.text

    return {
        "admin_h": admin_h,
        "pm_a_h": pm_a_h,
        "pm_b_h": pm_b_h,
        "pm_a_user": pm_a_user,
        "pm_b_user": pm_b_user,
        "e1_id": e1_id,
        "e2_id": e2_id,
        "p1": p1,
        "p2": p2,
        "today": today,
    }


def test_mcp_pm_token_cannot_see_other_pm_project(test_env):
    client, _ = test_env
    ctx = _setup_two_pms(client)

    # Admin creates MCP token for PM A
    tok_res = client.post(
        "/api/mcp/tokens",
        headers=ctx["admin_h"],
        json={"name": "pm-a-token", "user_id": ctx["pm_a_user"]["id"], "description": "test"},
    )
    assert tok_res.status_code == 201, tok_res.text
    token = tok_res.json()["token"]

    # PM A can list tools via MCP bearer token
    tools_res = client.get("/api/mcp/tools", headers={"Authorization": f"Bearer {token}"})
    assert tools_res.status_code == 200
    tool_names = {t["name"] for t in tools_res.json()["tools"]}
    assert "get_missing_eods" in tool_names
    assert "run_daily_pulse" in tool_names

    # Missing EODs scoped to PM A project -> should include emp1 only
    miss = client.post(
        "/api/mcp/tools/call",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "get_missing_eods", "arguments": {"target_date": ctx["today"]}},
    )
    assert miss.status_code == 200, miss.text
    missing_ids = {e["employee_id"] for e in miss.json()["result"]["missing_eods"]}
    assert ctx["e1_id"] in missing_ids
    assert ctx["e2_id"] not in missing_ids

    # PM A cannot trace evidence for employee in PM B project
    denied = client.post(
        "/api/mcp/tools/call",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "trace_employee_monthly_evidence", "arguments": {"employee_id": ctx["e2_id"], "period_month": ctx["today"][:7]}},
    )
    assert denied.status_code == 403


def test_mcp_write_tool_requires_confirm_and_audits(test_env):
    client, SessionLocal = test_env
    ctx = _setup_two_pms(client)

    tok_res = client.post(
        "/api/mcp/tokens",
        headers=ctx["admin_h"],
        json={"name": "pm-a-write", "user_id": ctx["pm_a_user"]["id"]},
    )
    assert tok_res.status_code == 201
    token = tok_res.json()["token"]

    # Without confirm -> refused
    no_confirm = client.post(
        "/api/mcp/tools/call",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "run_daily_pulse", "arguments": {"target_date": ctx["today"]}},
    )
    assert no_confirm.status_code == 400
    assert "confirm" in no_confirm.json()["detail"].lower()

    # With confirm=true -> allowed and scoped
    ok = client.post(
        "/api/mcp/tools/call",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "run_daily_pulse", "arguments": {"target_date": ctx["today"], "confirm": True}},
    )
    assert ok.status_code == 200, ok.text
    result = ok.json()["result"]
    assert result["computed"] >= 1
    assert ctx["e2_id"] not in result["employee_ids"]
    assert ctx["e1_id"] in result["employee_ids"]

    # Audit log has MCP calls
    with SessionLocal() as db:
        actions = {a.action for a in db.query(AuditLog).filter(AuditLog.action.like("MCP_%")).all()}
        assert "MCP_TOOL_CALL" in actions
        assert "MCP_TOOL_RESULT" in actions or "MCP_TOOL_DENIED_CONFIRM" in actions
