"""Tests for Prompt 2 models, duplicate import prevention, invalid-row resilience, and REST APIs."""

from io import BytesIO
import openpyxl
from tests.conftest import login_headers


def test_prompt2_organization_criteria_blockers_leaves_deliveries_evidence_notifications(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # 1. Default HR (6 Prompt 3 params) & PMO (4) Criteria bootstrapped
    hr_crit = client.get("/api/criteria/hr", headers=admin_h)
    assert hr_crit.status_code == 200 and len(hr_crit.json()) == 6
    pmo_crit = client.get("/api/criteria/pmo", headers=admin_h)
    assert pmo_crit.status_code == 200 and len(pmo_crit.json()) == 8

    assert client.post(
        "/api/criteria/hr",
        headers=admin_h,
        json={"code": "HR_TRAINING", "name": "Training Compliance", "weight_pct": 10},
    ).status_code == 201

    # 2. Departments, Designations, Projects, Project Assignments
    dept = client.post("/api/departments", headers=admin_h, json={"code": "ENG", "name": "Engineering"}).json()
    desig = client.post("/api/designations", headers=admin_h, json={"title": "Senior Engineer", "department_id": dept["id"]}).json()
    assert desig["department_id"] == dept["id"]

    emp = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP501", "full_name": "Meera Nair", "email": "meera@company.com", "department": "Engineering", "designation": "Senior Engineer"},
    ).json()

    proj = client.post(
        "/api/projects",
        headers=admin_h,
        json={"project_code": "PRJ-01", "name": "Core Platform"},
    ).json()
    asg = client.post(
        f"/api/projects/{proj['id']}/assignments",
        headers=admin_h,
        json={"employee_id": emp["id"], "role_in_project": "Tech Lead", "allocation_pct": 100},
    )
    assert asg.status_code == 201

    # 3. Duplicate import prevention & invalid/duplicate row isolation in HRMS Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Leave Type"])
    ws.append(["EMP501", "Meera Nair", "2026-12-02", "on_leave", "", "Casual Leave"])
    # Duplicate row inside same file for same employee+date should be skipped without losing row 1
    ws.append(["EMP501", "Meera Nair", "2026-12-02", "present", "09:10", ""])
    xbuf = BytesIO()
    wb.save(xbuf)
    raw_xlsx = xbuf.getvalue()

    up1 = client.post(
        "/api/uploads/hrms-excel",
        headers=admin_h,
        data={"report_date": "2026-12-02"},
        files={"file": ("hrms_dedup.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up1.status_code == 200
    assert up1.json()["total_records"] == 1  # valid row saved, duplicate skipped
    assert len(up1.json()["error_details"]) == 1

    # Re-uploading identical file for same date must be rejected (409)
    up2 = client.post(
        "/api/uploads/hrms-excel",
        headers=admin_h,
        data={"report_date": "2026-12-02"},
        files={"file": ("hrms_dedup.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up2.status_code == 409

    # Leave record auto-created from HRMS on_leave row
    leaves = client.get(f"/api/leaves?employee_id={emp['id']}", headers=admin_h).json()
    assert len(leaves) == 1 and leaves[0]["leave_type"] == "Casual Leave"

    # 4. Bulk EOD duplicate prevention + Blocker & Notification generation
    eod_text = "--- Meera Nair ---\nCompleted: Architecture doc\nBlockers: DB firewall rule pending\nHours: 7"
    b1 = client.post("/api/uploads/eod-bulk", headers=admin_h, json={"eod_date": "2026-12-02", "raw_text": eod_text})
    assert b1.status_code == 200
    b2 = client.post("/api/uploads/eod-bulk", headers=admin_h, json={"eod_date": "2026-12-02", "raw_text": eod_text})
    assert b2.status_code == 409

    blockers = client.get("/api/blockers", headers=admin_h).json()
    assert len(blockers) >= 1 and blockers[0]["source_type"] == "eod"
    blk_id = blockers[0]["id"]
    res_blk = client.patch(f"/api/blockers/{blk_id}", headers=admin_h, json={"status": "resolved", "resolution_notes": "Firewall opened"})
    assert res_blk.status_code == 200 and res_blk.json()["status"] == "resolved"

    notifs = client.get("/api/notifications", headers=admin_h).json()
    assert len(notifs) >= 1
    assert client.post("/api/notifications/read-all", headers=admin_h).status_code == 200

    # 5. Task history & Delivery records + Performance evidence
    tk = client.post(
        "/api/tasks",
        headers=admin_h,
        json={"title": "Deploy service", "employee_id": emp["id"], "project_name": "Core Platform", "due_date": "2026-12-05"},
    ).json()
    assert client.patch(f"/api/tasks/{tk['id']}", headers=admin_h, json={"status": "completed", "actual_hours": 5}).status_code == 200
    assert client.post(f"/api/tasks/{tk['id']}/verify", headers=admin_h, json={"verification_status": "approved"}).status_code == 200

    hist = client.get(f"/api/tasks/{tk['id']}/history", headers=admin_h).json()
    assert len(hist) == 3  # created, completed, verified
    deliveries = client.get(f"/api/deliveries?employee_id={emp['id']}", headers=admin_h).json()
    assert len(deliveries) >= 1

    assert client.post("/api/daily/compute", headers=admin_h, json={"record_date": "2026-12-02"}).status_code == 200
    ev = client.get(f"/api/evidence?employee_id={emp['id']}", headers=admin_h).json()
    assert len(ev) >= 2
