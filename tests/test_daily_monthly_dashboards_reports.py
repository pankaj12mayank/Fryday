"""End-to-end tests for Daily Pulse, Monthly Evaluations, Dashboards, Reports, Settings, and Audit Logs."""

from io import BytesIO
import openpyxl
from tests.conftest import create_pm_project, login_headers


def test_daily_monthly_dashboards_reports_audit_settings(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    client.post("/api/users", headers=admin_h, json={"email": "hr@co.com", "full_name": "HR Lead", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmo@co.com", "full_name": "PMO Lead", "password": "Password1!", "role": "project_manager"})
    hr_h = login_headers(client, "hr@co.com", "Password1!")
    pmo_h = login_headers(client, "pmo@co.com", "Password1!")

    emp = client.post(
        "/api/employees",
        headers=hr_h,
        json={"employee_code": "EMP301", "full_name": "Elena Cruz", "email": "elena@co.com", "department": "Data", "designation": "Analyst"},
    ).json()
    create_pm_project(client, pmo_h, [emp["id"]], code="DLV", name="Delivery")

    # Upload HRMS Excel for 2026-12-01 (on-time present)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Check Out"])
    ws.append(["EMP301", "Elena Cruz", "2026-12-01", "Present", "09:20", "18:10"])
    xbuf = BytesIO()
    wb.save(xbuf)
    assert client.post(
        "/api/uploads/hrms-excel",
        headers=hr_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("att.xlsx", xbuf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).status_code == 200

    # Submit EOD, skip Scrum -> triggers MISSING_SCRUM discrepancy
    assert client.post(
        "/api/uploads/eod-single",
        headers=pmo_h,
        json={"eod_date": "2026-12-01", "employee_id": emp["id"], "completed_tasks": "Built ETL", "hours_logged": 8},
    ).status_code == 201

    # Compute Daily Pulse
    comp = client.post("/api/daily/compute", headers=admin_h, json={"record_date": "2026-12-01"})
    assert comp.status_code == 200 and comp.json()["computed_count"] == 1

    daily = client.get("/api/daily?record_date=2026-12-01", headers=admin_h).json()
    assert len(daily) == 1
    rec_id = daily[0]["id"]
    assert "MISSING_SCRUM" in daily[0]["discrepancies"]
    assert daily[0]["hr_daily_score"] == 100.0
    assert daily[0]["pmo_daily_score"] < 100.0

    # Evidence drawer endpoint
    ev = client.get(f"/api/daily/{rec_id}/evidence", headers=admin_h)
    assert ev.status_code == 200
    assert ev.json()["hrms"]["status"] == "present"
    assert ev.json()["eod"]["completed_tasks"] == "Built ETL"

    # Strict role enforcement on daily reviews
    assert client.post(f"/api/daily/{rec_id}/hr-review", headers=pmo_h, json={"status": "approved"}).status_code == 403
    assert client.post(f"/api/daily/{rec_id}/pmo-review", headers=hr_h, json={"status": "approved"}).status_code == 403

    assert client.post(f"/api/daily/{rec_id}/hr-review", headers=hr_h, json={"status": "approved", "comment": "On time"}).status_code == 200
    assert client.post(f"/api/daily/{rec_id}/pmo-review", headers=pmo_h, json={"status": "flagged", "comment": "Missing Scrum"}).status_code == 200

    # Monthly generation & dual approval workflow
    gen = client.post("/api/monthly/generate", headers=admin_h, json={"period_month": "2026-12"})
    assert gen.status_code == 200 and gen.json()["generated_count"] == 1

    monthly = client.get("/api/monthly?period_month=2026-12", headers=admin_h).json()
    m_id = monthly[0]["id"]
    assert monthly[0]["status"] == "draft"

    # HR approves first -> hr_approved
    r1 = client.post(f"/api/monthly/{m_id}/hr-approve", headers=hr_h, json={"decision": "approved", "override_score": 98, "remarks": "Great attendance"})
    assert r1.status_code == 200 and r1.json()["status"] == "hr_approved"

    # PMO approves second -> finalized
    r2 = client.post(f"/api/monthly/{m_id}/pmo-approve", headers=pmo_h, json={"decision": "approved", "override_score": 82, "remarks": "Improve scrum"})
    assert r2.status_code == 200 and r2.json()["status"] == "finalized"
    # Composite = 98 * 0.4 + 82 * 0.6 = 39.2 + 49.2 = 88.4
    assert r2.json()["overall_score"] == 88.4

    # Dashboards
    ov = client.get("/api/dashboards/overview?target_date=2026-12-01", headers=admin_h)
    assert ov.status_code == 200
    ov_data = ov.json()
    for field in ("total_employees", "total_active_employees", "eod_submitted_today", "missing_eod_today", "late_submissions_today", "open_blockers", "delayed_tasks"):
        assert field in ov_data["kpis"]
    assert "hr_monthly_overview" in ov_data and "pmo_monthly_overview" in ov_data
    assert "employees_requiring_attention" in ov_data

    ta = client.get("/api/dashboards/team-analytics?period_month=2026-12", headers=admin_h)
    assert ta.status_code == 200 and ta.json()["summary"]["total_teams"] == 1

    assert client.get("/api/dashboards/hr?target_date=2026-12-01", headers=hr_h).status_code == 200
    assert client.get("/api/dashboards/pmo?target_date=2026-12-01", headers=pmo_h).status_code == 200
    e360 = client.get(f"/api/dashboards/employee/{emp['id']}?period_month=2026-12", headers=admin_h)
    assert e360.status_code == 200 and e360.json()["summary"]["overall_score"] == 88.4

    # Reports preview + XLSX, CSV, PDF exports
    prev = client.get("/api/reports/preview?report_type=monthly&period_month=2026-12", headers=admin_h)
    assert prev.status_code == 200 and prev.json()["total_rows"] == 1

    xlsx = client.get("/api/reports/export?report_type=monthly&format=xlsx&period_month=2026-12", headers=admin_h)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"

    csv_r = client.get("/api/reports/export?report_type=daily&format=csv&target_date=2026-12-01", headers=admin_h)
    assert csv_r.status_code == 200 and b"Elena Cruz" in csv_r.content

    pdf_r = client.get("/api/reports/export?report_type=monthly&format=pdf&period_month=2026-12", headers=admin_h)
    assert pdf_r.status_code == 200 and pdf_r.content[:4] == b"%PDF"

    # Settings validation (must sum to 100)
    bad_set = client.put("/api/settings", headers=admin_h, json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "60"}})
    assert bad_set.status_code == 400
    good_set = client.put("/api/settings", headers=admin_h, json={"settings": {"hr_weight_pct": "50", "pmo_weight_pct": "50"}})
    assert good_set.status_code == 200

    # Audit logs recorded
    aud = client.get("/api/audit-logs", headers=admin_h)
    assert aud.status_code == 200 and len(aud.json()) >= 5
