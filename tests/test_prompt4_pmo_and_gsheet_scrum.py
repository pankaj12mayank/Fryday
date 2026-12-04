"""Tests for Prompt 4 – 8-Parameter PMO Performance Module & Google Sheets Scrum PDF Parsing."""

from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from tests.conftest import create_pm_project, login_headers


def _make_google_sheets_scrum_pdf() -> bytes:
    """Generate a PDF mirroring the exact Google Sheets Scrum table layout."""
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(letter))
    data = [
        ["Members", "Designation", "Today", "Yesterday", "Adhocs/Hurdels", "Expected\nDate", "Status"],
        ["Vikram", "SSE", "Finish payment gateway\nFix PG hook bug", "Tested OpenVysa API", "Staging webhook timeout", "3 Dec 2026", "Start Today"],
        ["", "", "NA", "Code review", "", "3 Dec 2026", "Start Today"],
        ["", "", "", "", "", "", ""],
        ["Nisha", "QA", "Run regression suite", "ON Leave", "", "3 Dec 2026", "In Process"],
    ]
    tbl = Table(data)
    tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    doc.build([tbl])
    return out.getvalue()


def test_pmo_eight_parameter_evaluation_and_google_sheets_scrum_pdf(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.post("/api/users", headers=admin_h, json={"email": "hr2@co.com", "full_name": "HR", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmo2@co.com", "full_name": "PMO Reviewer", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hr2@co.com", "Password1!")
    pmo_h = login_headers(client, "pmo2@co.com", "Password1!")

    emp1 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP801", "full_name": "Vikram", "email": "vikram@co.com", "department": "Tech", "designation": "SSE"},
    ).json()
    emp2 = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP802", "full_name": "Nisha", "email": "nisha@co.com", "department": "QA", "designation": "QA"},
    ).json()
    create_pm_project(client, pmo_h, [emp1["id"], emp2["id"]], code="PMO4", name="Tech Delivery")

    # 1. Upload Google Sheets-style Scrum PDF
    pdf_bytes = _make_google_sheets_scrum_pdf()
    up = client.post(
        "/api/uploads/scrum-pdf",
        headers=pmo_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("Tech_Scrum_3_Dec_2026.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 200, up.text
    assert up.json()["total_records"] == 2
    assert up.json()["matched_records"] == 2
    assert up.json()["summary_stats"]["blockers_detected"] == 1

    entries = client.get("/api/uploads/scrum?entry_date=2026-12-03", headers=pmo_h).json()
    by_emp = {e["employee_id"]: e for e in entries}
    assert by_emp[emp1["id"]]["has_blocker"] is True
    assert "Staging webhook timeout" in by_emp[emp1["id"]]["blockers"]
    assert "Code review" in by_emp[emp1["id"]]["yesterday_work"]
    assert by_emp[emp2["id"]]["attendance_flag"] == "on_leave"

    # 2. PMO metadata & factual evidence preview
    meta = client.get("/api/pmo-evaluations/parameters-meta", headers=pmo_h)
    assert meta.status_code == 200 and len(meta.json()) == 8

    ev_prev = client.get(f"/api/pmo-evaluations/evidence-preview?employee_id={emp1['id']}&period_month=2026-12", headers=pmo_h)
    assert ev_prev.status_code == 200
    assert ev_prev.json()["daily_scrum_management"]["scrum_entries"] == 1
    assert ev_prev.json()["adhoc_and_blockers"]["blocker_count"] == 1

    params_8 = [
        {"parameter_key": "daily_scrum_management", "score": 5, "monthly_evidence": "All scrum updates logged", "expected_result": "100% scrum", "actual_result": "100% logged", "reviewer_remarks": "Consistent", "improvement_areas": "None"},
        {"parameter_key": "scrum_eod_submission", "score": 4, "monthly_evidence": "EODs submitted on time", "expected_result": "On-time EOD", "actual_result": "95% on-time", "reviewer_remarks": "Good", "improvement_areas": "Add hour estimates"},
        {"parameter_key": "adhoc_management", "score": 4, "monthly_evidence": "Webhook timeout triaged", "expected_result": "Rapid triage", "actual_result": "Escalated same day", "reviewer_remarks": "Prompt", "improvement_areas": "Share RCA earlier"},
        {"parameter_key": "task_switching_management", "score": 4, "monthly_evidence": "Smooth PG hook switch", "expected_result": "Clear handoffs", "actual_result": "Status updated cleanly", "reviewer_remarks": "Clear", "improvement_areas": "None"},
        {"parameter_key": "resource_allocation", "score": 4, "monthly_evidence": "100% Core allocation", "expected_result": "Balanced load", "actual_result": "Optimal load", "reviewer_remarks": "Balanced", "improvement_areas": "None"},
        {"parameter_key": "delivery_time_response", "score": 4, "monthly_evidence": "On-time sprint commits", "expected_result": ">=90% on-time", "actual_result": "92% on-time", "reviewer_remarks": "Solid", "improvement_areas": "Buffer external dependencies"},
        {"parameter_key": "quality_of_work", "score": 5, "monthly_evidence": "Zero rework on PG fixes", "expected_result": "First-pass QA", "actual_result": "Accepted first pass", "reviewer_remarks": "High quality", "improvement_areas": "None"},
        {"parameter_key": "overall_work_performance", "score": 4, "monthly_evidence": "Strong ownership", "expected_result": "Full ownership", "actual_result": "Delivered end-to-end", "reviewer_remarks": "Reliable", "improvement_areas": "Mentor juniors"},
    ]

    # Validation & strict HR/PMO separation
    assert client.post(
        "/api/pmo-evaluations",
        headers=hr_h,
        json={"employee_id": emp1["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": params_8},
    ).status_code == 403

    assert client.post(
        "/api/pmo-evaluations",
        headers=pmo_h,
        json={"employee_id": emp1["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": params_8[:4]},
    ).status_code == 422

    bad_score = [dict(params_8[0], score=6), *params_8[1:]]
    assert client.post(
        "/api/pmo-evaluations",
        headers=pmo_h,
        json={"employee_id": emp1["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": bad_score},
    ).status_code == 422

    # Create draft PMO evaluation -> edit -> approve -> verify locked
    res = client.post(
        "/api/pmo-evaluations",
        headers=pmo_h,
        json={"employee_id": emp1["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": params_8, "pmo_remarks": "Strong month"},
    )
    assert res.status_code == 201, res.text
    ev = res.json()
    assert len(ev["parameters"]) == 8
    assert ev["overall_rating_5"] == 4.25
    assert ev["overall_pmo_score"] == 85.0

    upd_p = [dict(p, score=5) if p["parameter_key"] == "overall_work_performance" else p for p in params_8]
    upd = client.patch(f"/api/pmo-evaluations/{ev['id']}", headers=pmo_h, json={"parameters": upd_p})
    assert upd.status_code == 200
    assert upd.json()["overall_rating_5"] == 4.38

    dec = client.post(f"/api/pmo-evaluations/{ev['id']}/decision", headers=pmo_h, json={"decision": "approved", "remarks": "Approved by PMO"})
    assert dec.status_code == 200 and dec.json()["approval_status"] == "approved"
    assert client.patch(f"/api/pmo-evaluations/{ev['id']}", headers=pmo_h, json={"pmo_remarks": "Edit"}).status_code == 400
