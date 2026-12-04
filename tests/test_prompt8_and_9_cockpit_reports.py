"""Tests for Prompt 8 (Daily Management Cockpit) and Prompt 9 (Employee-Wise Monthly Dossiers & Management Reports)."""

from datetime import date
from io import BytesIO
import openpyxl
from pypdf import PdfReader

from app.models.operations import Blocker
from app.models.uploads import UploadBatch
from tests.conftest import create_pm_project, login_headers


def _make_hrms_excel(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Leave Type", "Leave Status"])
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_prompt8_daily_cockpit_filters_and_exceptions(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create HR & PMO reviewers
    client.post("/api/users", headers=admin_h, json={"email": "hr8@co.com", "full_name": "HR Monitor", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmo8@co.com", "full_name": "PMO Monitor", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hr8@co.com", "Password1!")
    pmo_h = login_headers(client, "pmo8@co.com", "Password1!")

    # Create 2 employees across departments
    e1 = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP810",
            "full_name": "Rahul Sharma",
            "email": "rahul8@co.com",
            "department": "Engineering",
            "designation": "Senior Engineer",
        },
    ).json()
    e2 = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP811",
            "full_name": "Priya Verma",
            "email": "priya8@co.com",
            "department": "QA",
            "designation": "QA Engineer",
        },
    ).json()

    # PM-owned projects and allocations (also establishes PM employee scope)
    proj_a = client.post("/api/projects", headers=pmo_h, json={"project_code": "PRJ-A", "name": "Project A"}).json()
    proj_b = client.post("/api/projects", headers=pmo_h, json={"project_code": "PRJ-B", "name": "Project B"}).json()
    for project_id, employee_id, allocation in [
        (proj_a["id"], e1["id"], 70.0),
        (proj_b["id"], e1["id"], 50.0),
        (proj_b["id"], e2["id"], 100.0),
    ]:
        assert client.post(
            f"/api/projects/{project_id}/assignments",
            headers=pmo_h,
            json={"employee_id": employee_id, "allocation_pct": allocation},
        ).status_code == 201

    target_date = "2026-12-03"

    # 1. HRMS Excel: Rahul on time, Priya present but late (and missing EOD -> triggers both missing_eod & hrms_attendance_discrepancies)
    hrms_bytes = _make_hrms_excel([
        ["EMP810", "Rahul Sharma", target_date, "present", "09:10", "", ""],
        ["EMP811", "Priya Verma", target_date, "present", "10:40", "", ""],
    ])
    up_hrms = client.post(
        "/api/uploads/hrms-excel",
        headers=hr_h,
        data={"report_date": target_date},
        files={"file": ("hrms_dec03.xlsx", hrms_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up_hrms.status_code == 200, up_hrms.text

    # 2. Bulk EOD: Rahul submits on Project C with blocker (without Scrum -> triggers scrum_vs_eod_mismatch); Priya misses EOD
    bulk_text = (
        "Employee: Rahul Sharma\n"
        "Project: Project C\n"
        "Completed: Auth patch\n"
        "Pending: Dashboard sync\n"
        "Blocked: Staging firewall issue\n"
        "Next: Deploy staging\n"
    )
    up_eod = client.post(
        "/api/uploads/eod-bulk",
        headers=pmo_h,
        json={"eod_date": target_date, "raw_text": bulk_text},
    )
    assert up_eod.status_code == 200, up_eod.text

    # 3. Overdue task + unassigned backlog task + over-allocated assignment (>100%) + escalated blocker + import error batch
    t_overdue = client.post(
        "/api/tasks",
        headers=pmo_h,
        json={
            "title": "Critical API contract",
            "employee_id": e1["id"],
            "project_name": "Project A",
            "priority": "critical",
            "status": "in_progress",
            "due_date": "2026-12-01",  # Past target_date -> tasks_delayed
        },
    )
    assert t_overdue.status_code == 201, t_overdue.text

    t_unlinked = client.post(
        "/api/tasks",
        headers=admin_h,
        json={
            "title": "Unlinked backlog item",
            "employee_id": e2["id"],
            "project_name": "Unmapped Project",
            "priority": "medium",
            "status": "backlog",
        },
    )
    assert t_unlinked.status_code == 201, t_unlinked.text

    with SessionLocal() as db:
        db.add(Blocker(
            employee_id=e1["id"],
            project_id=proj_a["id"],
            title="Production webhook outage",
            description="Downstream gateway returning 502",
            severity="critical",
            status="escalated",
            source_type="manual",
            reported_date=date(2026, 12, 3),
        ))
        db.add(UploadBatch(
            batch_type="scrum_pdf",
            original_filename="broken_scrum.pdf",
            file_hash="abc123err",
            report_date=date(2026, 12, 3),
            status="partial",
            total_records=5,
            matched_records=3,
            unmatched_records=2,
            error_details=[{"row": 2, "reason": "Missing date"}],
        ))
        db.commit()

    # Compute daily records first so daily table & pending actions are populated
    comp = client.post("/api/daily/compute", headers=admin_h, json={"record_date": target_date})
    assert comp.status_code == 200, comp.text

    # 4. Call Prompt 8 Daily Cockpit
    cockpit = client.get(f"/api/daily/cockpit?record_date={target_date}", headers=pmo_h)
    assert cockpit.status_code == 200, cockpit.text
    data = cockpit.json()

    assert data["record_date"] == target_date
    summary = data["summary"]
    assert summary["total_records_processed"] >= 2
    assert summary["records_requiring_review"] >= 1
    assert summary["critical_delivery_issues"] >= 1
    assert summary["pending_actions"] >= 1
    assert summary["data_import_errors"] >= 3  # 1 error_detail + 2 unmatched_records

    exc = data["exceptions"]
    assert any(item["employee_name"] == "Priya Verma" for item in exc["missing_eod"])
    assert any(item["employee_name"] == "Rahul Sharma" for item in exc["tasks_delayed"])
    assert any("webhook outage" in (item.get("title") or "").lower() or "firewall" in (item.get("title") or "").lower() for item in exc["new_blockers"])
    assert any(item["employee_name"] == "Rahul Sharma" and item["issue"] == "overallocated" for item in exc["resource_allocation_issues"])
    assert any(item["employee_name"] == "Rahul Sharma" for item in exc["unresolved_escalations"])
    assert any(item["employee_name"] == "Priya Verma" and item["issue"] == "LATE_CHECKIN" for item in exc["hrms_attendance_discrepancies"])
    assert any(item["employee_name"] == "Rahul Sharma" for item in exc["scrum_vs_eod_mismatches"])
    assert any(item["type"] == "task_unlinked_project" for item in exc["unassigned_tasks"])

    # 5. Test filters: department=QA isolates Priya only
    qa_cockpit = client.get(f"/api/daily/cockpit?record_date={target_date}&department=QA", headers=pmo_h)
    assert qa_cockpit.status_code == 200
    assert len(qa_cockpit.json()["records"]) == 1
    assert qa_cockpit.json()["records"][0]["employee_name"] == "Priya Verma"

    # Project filter isolates Rahul (Project A)
    proj_cockpit = client.get(f"/api/daily/cockpit?record_date={target_date}&project_name=Project%20A", headers=pmo_h)
    assert proj_cockpit.status_code == 200
    assert len(proj_cockpit.json()["records"]) == 1
    assert proj_cockpit.json()["records"][0]["employee_name"] == "Rahul Sharma"

    # Employee filter isolates Rahul
    rahul_cockpit = client.get(f"/api/daily/cockpit?record_date={target_date}&employee_id={e1['id']}", headers=pmo_h)
    assert rahul_cockpit.status_code == 200
    assert len(rahul_cockpit.json()["records"]) == 1
    assert rahul_cockpit.json()["records"][0]["employee_name"] == "Rahul Sharma"


def test_prompt9_employee_dossier_and_monthly_report_exports(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.post("/api/users", headers=admin_h, json={"email": "hr9@co.com", "full_name": "HR Director", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmo9@co.com", "full_name": "PMO Director", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hr9@co.com", "Password1!")
    pmo_h = login_headers(client, "pmo9@co.com", "Password1!")

    emp = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP901",
            "full_name": "Ananya Iyer",
            "email": "ananya@co.com",
            "department": "Engineering",
            "designation": "Tech Lead",
        },
    ).json()
    create_pm_project(client, pmo_h, [emp["id"]], code="PM9", name="Core Platform")

    # HRMS, EOD, Tasks, Delivery rework observation
    hrms_bytes = _make_hrms_excel([
        ["EMP901", "Ananya Iyer", "2026-12-01", "present", "09:15", "", ""],
        ["EMP901", "Ananya Iyer", "2026-12-02", "on_leave", "", "Sick Leave", "approved"],
    ])
    assert client.post(
        "/api/uploads/hrms-excel",
        headers=hr_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("hrms_ananya.xlsx", hrms_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).status_code == 200

    assert client.post(
        "/api/uploads/eod-bulk",
        headers=pmo_h,
        json={
            "eod_date": "2026-12-01",
            "raw_text": "Employee: Ananya Iyer\nProject: Core Platform\nCompleted: OAuth migration\nPending: Token cleanup\nBlocked: None\n",
        },
    ).status_code == 200

    t = client.post(
        "/api/tasks",
        headers=pmo_h,
        json={
            "title": "OAuth migration",
            "employee_id": emp["id"],
            "project_name": "Core Platform",
            "priority": "high",
            "status": "completed",
            "due_date": "2026-12-10",
        },
    )
    assert t.status_code == 201
    task_id = t.json()["id"]
    assert client.post(
        f"/api/tasks/{task_id}/verify",
        headers=pmo_h,
        json={"verification_status": "needs_rework", "verification_notes": "Add refresh token unit test"},
    ).status_code == 200

    # Create & approve HR 6-parameter and PMO 8-parameter evaluations
    hr_params = [
        {"parameter_key": "authority", "score": 5, "evidence": "Owned release gate decisions", "remarks": "Strong ownership", "improvement_requirement": "Document escalation playbook"},
        {"parameter_key": "punctuality", "score": 5, "evidence": "Zero late check-ins", "remarks": "Always punctual", "improvement_requirement": "None"},
        {"parameter_key": "responsiveness", "score": 4, "evidence": "Fast Slack & ticket replies", "remarks": "Responsive", "improvement_requirement": "Close aged threads faster"},
        {"parameter_key": "leave_management", "score": 5, "evidence": "Sick leave logged in HRMS prior to shift", "remarks": "Compliant", "improvement_requirement": "None"},
        {"parameter_key": "people_conflict_management", "score": 4, "evidence": "Facilitated architecture debate constructively", "remarks": "Collaborative", "improvement_requirement": "None"},
        {"parameter_key": "workplace_behaviour", "score": 5, "evidence": "Mentor feedback positive", "remarks": "Role model", "improvement_requirement": "None"},
    ]
    hr_ev = client.post(
        "/api/hr-evaluations",
        headers=hr_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-05", "period_month": "2026-12", "parameters": hr_params, "hr_remarks": "Consistent HR leader"},
    )
    assert hr_ev.status_code == 201, hr_ev.text
    assert client.post(f"/api/hr-evaluations/{hr_ev.json()['id']}/decision", headers=hr_h, json={"decision": "approved", "remarks": "HR Verified"}).status_code == 200

    pmo_params = [
        {"parameter_key": "daily_scrum_management", "score": 5, "monthly_evidence": "Daily scrum clear", "expected_result": "100%", "actual_result": "100%", "reviewer_remarks": "Strong lead", "improvement_areas": "None"},
        {"parameter_key": "scrum_eod_submission", "score": 4, "monthly_evidence": "EOD submitted cleanly", "expected_result": "Daily EOD", "actual_result": "100%", "reviewer_remarks": "Detailed", "improvement_areas": "Include hours"},
        {"parameter_key": "adhoc_management", "score": 4, "monthly_evidence": "Handled hotfix", "expected_result": "Quick triage", "actual_result": "Resolved", "reviewer_remarks": "Good", "improvement_areas": "None"},
        {"parameter_key": "task_switching_management", "score": 4, "monthly_evidence": "Managed context switches", "expected_result": "Zero drops", "actual_result": "Clean handoff", "reviewer_remarks": "Good", "improvement_areas": "None"},
        {"parameter_key": "resource_allocation", "score": 5, "monthly_evidence": "Balanced team sprint", "expected_result": "100% util", "actual_result": "Balanced", "reviewer_remarks": "Optimal", "improvement_areas": "None"},
        {"parameter_key": "delivery_time_response", "score": 4, "monthly_evidence": "On schedule", "expected_result": "On time", "actual_result": "On time", "reviewer_remarks": "Reliable", "improvement_areas": "None"},
        {"parameter_key": "quality_of_work", "score": 3, "monthly_evidence": "1 QA rework requested", "expected_result": "First-pass QA", "actual_result": "Needs refresh test", "reviewer_remarks": "Minor test gap", "improvement_areas": "Expand unit coverage"},
        {"parameter_key": "overall_work_performance", "score": 4, "monthly_evidence": "Delivered OAuth migration", "expected_result": "High ownership", "actual_result": "High ownership", "reviewer_remarks": "Valuable contributor", "improvement_areas": "None"},
    ]
    pmo_ev = client.post(
        "/api/pmo-evaluations",
        headers=pmo_h,
        json={"employee_id": emp["id"], "evaluation_date": "2026-12-05", "period_month": "2026-12", "parameters": pmo_params, "pmo_remarks": "Solid delivery overall"},
    )
    assert pmo_ev.status_code == 201, pmo_ev.text
    assert client.post(f"/api/pmo-evaluations/{pmo_ev.json()['id']}/decision", headers=pmo_h, json={"decision": "approved", "remarks": "PMO Verified"}).status_code == 200

    # Generate Monthly Evaluation and approve both sides
    gen = client.post("/api/monthly/generate", headers=admin_h, json={"period_month": "2026-12", "employee_ids": [emp["id"]]})
    assert gen.status_code == 200
    monthly_list = client.get("/api/monthly?period_month=2026-12", headers=admin_h).json()
    assert len(monthly_list) == 1
    m_id = monthly_list[0]["id"]
    assert client.post(f"/api/monthly/{m_id}/hr-approve", headers=hr_h, json={"decision": "approved", "remarks": "Strong HR compliance"}).status_code == 200
    assert client.post(f"/api/monthly/{m_id}/pmo-approve", headers=pmo_h, json={"decision": "approved", "remarks": "Good PMO execution"}).status_code == 200

    # 1. Dossier JSON explicitly separates measured_data & reviewer_observations
    dossier_res = client.get(f"/api/reports/dossier?employee_id={emp['id']}&period_month=2026-12", headers=admin_h)
    assert dossier_res.status_code == 200, dossier_res.text
    dossier = dossier_res.json()
    assert dossier["reporting_month"] == "2026-12"
    assert dossier["employee_details"]["employee_code"] == "EMP901"
    assert "attendance_summary" in dossier["measured_data"]
    assert "leave_summary" in dossier["measured_data"]
    assert dossier["measured_data"]["quality_and_rework_observations"]["rework_count"] == 1
    assert "strengths" in dossier["reviewer_observations"]
    assert "improvement_areas" in dossier["reviewer_observations"]
    assert len(dossier["reviewer_observations"]["hr_performance"]["parameters"]) == 6
    assert len(dossier["reviewer_observations"]["pmo_performance"]["parameters"]) == 8
    assert dossier["reviewer_observations"]["final_approved_performance_rating"]["approval_status"] == "finalized"

    # 2. Individual Employee PDF
    emp_pdf = client.get(f"/api/reports/dossier/export?employee_id={emp['id']}&period_month=2026-12&format=pdf", headers=admin_h)
    assert emp_pdf.status_code == 200
    assert emp_pdf.content[:4] == b"%PDF"
    pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(emp_pdf.content)).pages)
    assert "MEASURED DATA" in pdf_text
    assert "REVIEWER OBSERVATIONS" in pdf_text
    assert "Ananya Iyer" in pdf_text

    # 3. Individual Employee Excel
    emp_xlsx = client.get(f"/api/reports/dossier/export?employee_id={emp['id']}&period_month=2026-12&format=xlsx", headers=admin_h)
    assert emp_xlsx.status_code == 200
    assert emp_xlsx.content[:2] == b"PK"
    wb = openpyxl.load_workbook(BytesIO(emp_xlsx.content))
    assert "Summary & Rating" in wb.sheetnames
    assert "HR Parameters (1-5)" in wb.sheetnames
    assert "PMO Parameters (1-5)" in wb.sheetnames

    # 4. Team Excel, HR Monthly Report, PMO Monthly Report, Management Summary PDF
    for rtype, fmt, magic in [
        ("monthly", "xlsx", b"PK"),
        ("hr_monthly", "xlsx", b"PK"),
        ("hr_monthly", "pdf", b"%PDF"),
        ("pmo_monthly", "xlsx", b"PK"),
        ("pmo_monthly", "pdf", b"%PDF"),
        ("management_summary", "pdf", b"%PDF"),
        ("management_summary", "xlsx", b"PK"),
    ]:
        resp = client.get(f"/api/reports/export?report_type={rtype}&format={fmt}&period_month=2026-12", headers=admin_h)
        assert resp.status_code == 200, f"Failed {rtype}.{fmt}: {resp.text}"
        assert resp.content[:len(magic)] == magic, f"Bad magic bytes for {rtype}.{fmt}"

    # 5. Preview endpoint works for new report types
    for rtype in ("hr_monthly", "pmo_monthly", "management_summary"):
        prev = client.get(f"/api/reports/preview?report_type={rtype}&period_month=2026-12", headers=admin_h)
        assert prev.status_code == 200, prev.text
        assert prev.json()["total_rows"] >= 1
