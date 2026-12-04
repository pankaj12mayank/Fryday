"""Tests for Prompt 3 – 6-Parameter (1-5) HR Performance Evaluation System."""

from io import BytesIO
import openpyxl
from tests.conftest import login_headers


def test_hr_six_parameter_evaluation_workflow_and_evidence(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.post("/api/users", headers=admin_h, json={"email": "hrlead@co.com", "full_name": "HR Reviewer", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmolead@co.com", "full_name": "PMO Lead", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hrlead@co.com", "Password1!")
    pmo_h = login_headers(client, "pmolead@co.com", "Password1!")

    emp = client.post(
        "/api/employees",
        headers=hr_h,
        json={"employee_code": "EMP701", "full_name": "Sana Khan", "email": "sana@co.com", "department": "HR Operations", "designation": "HR Generalist"},
    ).json()

    # Upload verified HRMS Excel with 1 present + 1 late + 1 on_leave row
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Leave Type"])
    ws.append(["EMP701", "Sana Khan", "2026-12-01", "present", "09:20", ""])
    ws.append(["EMP701", "Sana Khan", "2026-12-02", "present", "10:05", ""])
    ws.append(["EMP701", "Sana Khan", "2026-12-03", "on_leave", "", "Casual Leave"])
    buf = BytesIO()
    wb.save(buf)
    assert client.post(
        "/api/uploads/hrms-excel",
        headers=hr_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("hrms_sana.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).status_code == 200

    # Metadata & factual evidence preview
    meta = client.get("/api/hr-evaluations/parameters-meta", headers=hr_h)
    assert meta.status_code == 200 and len(meta.json()) == 6

    ev_prev = client.get(f"/api/hr-evaluations/evidence-preview?employee_id={emp['id']}&period_month=2026-12", headers=hr_h)
    assert ev_prev.status_code == 200
    assert ev_prev.json()["punctuality"]["late_days"] == 1
    assert ev_prev.json()["leave_management"]["leave_count"] == 1

    base_params = [
        {"parameter_key": "authority", "score": 4, "evidence": "Policy rollout completed cleanly", "remarks": "Fair decisions", "review_date": "2026-12-03", "improvement_requirement": "Document escalation matrix"},
        {"parameter_key": "punctuality", "score": 3, "evidence": ev_prev.json()["punctuality"]["summary"], "remarks": "1 late day noted", "review_date": "2026-12-03", "improvement_requirement": "Zero late check-ins next month"},
        {"parameter_key": "responsiveness", "score": 5, "evidence": "Average HR ticket response under 2h", "remarks": "Very responsive", "review_date": "2026-12-03", "improvement_requirement": "Maintain SLA"},
        {"parameter_key": "leave_management", "score": 4, "evidence": ev_prev.json()["leave_management"]["summary"], "remarks": "Accurate leave logs", "review_date": "2026-12-03", "improvement_requirement": "Share weekly leave calendar"},
        {"parameter_key": "people_conflict_management", "score": 4, "evidence": "Resolved 2 onboarding queries calmly", "remarks": "Good follow-up", "review_date": "2026-12-03", "improvement_requirement": "Log resolution summaries within 24h"},
        {"parameter_key": "workplace_behaviour", "score": 4, "evidence": "Peer & manager conduct feedback", "remarks": "Professional conduct", "review_date": "2026-12-03", "improvement_requirement": "None"},
    ]

    # Validation: score > 5 rejected
    bad_params = [dict(base_params[0], score=6), *base_params[1:]]
    assert client.post(
        "/api/hr-evaluations",
        headers=hr_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": bad_params},
    ).status_code == 422

    # Validation: incomplete parameter list rejected
    assert client.post(
        "/api/hr-evaluations",
        headers=hr_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": base_params[:3]},
    ).status_code == 422

    # PMO cannot create HR evaluations
    assert client.post(
        "/api/hr-evaluations",
        headers=pmo_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": base_params},
    ).status_code == 403

    # HR creates draft evaluation
    created = client.post(
        "/api/hr-evaluations",
        headers=hr_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-03", "period_month": "2026-12", "parameters": base_params, "hr_remarks": "Draft review"},
    )
    assert created.status_code == 201, created.text
    ev_data = created.json()
    assert len(ev_data["parameters"]) == 6
    assert ev_data["overall_rating_5"] == 4.0
    assert ev_data["overall_hr_score"] == 80.0
    assert ev_data["approval_status"] == "draft"

    # Update draft parameter score (punctuality 3 -> 4, mean becomes 25/6 = 4.17)
    updated_params = [dict(p, score=4) if p["parameter_key"] == "punctuality" else p for p in base_params]
    upd = client.patch(f"/api/hr-evaluations/{ev_data['id']}", headers=hr_h, json={"parameters": updated_params})
    assert upd.status_code == 200
    assert upd.json()["overall_rating_5"] == 4.17

    # HR approves and locks evaluation
    dec = client.post(f"/api/hr-evaluations/{ev_data['id']}/decision", headers=hr_h, json={"decision": "approved", "remarks": "Approved by HR"})
    assert dec.status_code == 200 and dec.json()["approval_status"] == "approved"
    assert client.patch(f"/api/hr-evaluations/{ev_data['id']}", headers=hr_h, json={"hr_remarks": "Tamper"}).status_code == 400
