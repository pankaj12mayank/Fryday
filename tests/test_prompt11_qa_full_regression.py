"""Independent QA tests for Prompt 11 – Historical Immutability, Backup/Restore Round-Trip, Search/Filters & Monitoring."""

from io import BytesIO
import openpyxl

from tests.conftest import login_headers


def _make_hrms_xlsx(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Check Out", "Leave Type", "Leave Status"])
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_historical_records_remain_unchanged_after_new_uploads(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    emp = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "HIST01", "full_name": "Arjun Mehta", "email": "arjun@co.com", "department": "Eng", "designation": "SWE"},
    ).json()

    # Day 1: Present 09:00 on 2026-12-01 + EOD
    day1_xlsx = _make_hrms_xlsx([["HIST01", "Arjun Mehta", "2026-12-01", "present", "09:00", "18:00", "", ""]])
    assert client.post(
        "/api/uploads/hrms-excel",
        headers=admin_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("day1.xlsx", day1_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).status_code == 200
    assert client.post(
        "/api/uploads/eod-bulk",
        headers=admin_h,
        json={"eod_date": "2026-12-01", "raw_text": "Employee: Arjun Mehta\nProject: Core\nCompleted: Schema v1\nPending: None\nBlocked: None\n"},
    ).status_code == 200
    assert client.post("/api/daily/compute", headers=admin_h, json={"record_date": "2026-12-01"}).status_code == 200

    day1_hrms_before = client.get(f"/api/uploads/hrms?attendance_date=2026-12-01&employee_id={emp['id']}", headers=admin_h).json()
    day1_eod_before = client.get(f"/api/uploads/eod?eod_date=2026-12-01&employee_id={emp['id']}", headers=admin_h).json()
    day1_daily_before = client.get("/api/daily?record_date=2026-12-01", headers=admin_h).json()

    # Day 2 upload (late on 2026-12-02 + new EOD)
    day2_xlsx = _make_hrms_xlsx([["HIST01", "Arjun Mehta", "2026-12-02", "present", "10:45", "18:30", "", ""]])
    assert client.post(
        "/api/uploads/hrms-excel",
        headers=admin_h,
        data={"report_date": "2026-12-02"},
        files={"file": ("day2.xlsx", day2_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).status_code == 200
    assert client.post(
        "/api/uploads/eod-bulk",
        headers=admin_h,
        json={"eod_date": "2026-12-02", "raw_text": "Employee: Arjun Mehta\nProject: Core\nCompleted: API v2\nPending: Tests\nBlocked: None\n"},
    ).status_code == 200

    # Conflicting upload for Day 1 WITHOUT overwrite_existing must NOT alter historical record
    day1_changed_xlsx = _make_hrms_xlsx([["HIST01", "Arjun Mehta", "2026-12-01", "absent", "", "", "", ""]])
    prev = client.post(
        "/api/uploads/hrms/preview",
        headers=admin_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("day1_new.xlsx", day1_changed_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev.status_code == 200
    p_data = prev.json()
    assert p_data["rows"][0]["is_duplicate_record"] is True
    # Commit with overwrite_existing=False keeps historical Day 1 intact
    c_res = client.post(
        "/api/uploads/hrms/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-01",
            "original_filename": "day1_new.xlsx",
            "file_hash": p_data["file_hash"],
            "overwrite_existing": False,
            "rows": [dict(r, include=True) for r in p_data["rows"]],
        },
    )
    assert c_res.status_code == 200

    day1_hrms_after = client.get(f"/api/uploads/hrms?attendance_date=2026-12-01&employee_id={emp['id']}", headers=admin_h).json()
    day1_eod_after = client.get(f"/api/uploads/eod?eod_date=2026-12-01&employee_id={emp['id']}", headers=admin_h).json()
    day1_daily_after = client.get("/api/daily?record_date=2026-12-01", headers=admin_h).json()

    assert len(day1_hrms_after) == 1 and day1_hrms_after[0]["status"] == day1_hrms_before[0]["status"] == "present"
    assert day1_hrms_after[0]["check_in"] == day1_hrms_before[0]["check_in"]
    assert day1_eod_after[0]["completed_tasks"] == day1_eod_before[0]["completed_tasks"]
    assert day1_daily_after[0]["hr_daily_score"] == day1_daily_before[0]["hr_daily_score"]


def test_backup_restore_roundtrip_health_metrics_and_filters(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Health & System Metrics + X-Request-ID header
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["storage"]["backups_ready"] is True
    assert "x-request-id" in {k.lower() for k in health.headers.keys()}

    metrics = client.get("/api/system/metrics", headers=admin_h)
    assert metrics.status_code == 200
    assert metrics.json()["users_total"] >= 1

    # Seed employees + tasks for filter & backup QA
    e_keep = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "BK101", "full_name": "Neha Kapoor", "email": "neha@co.com", "department": "Finance", "designation": "Analyst"},
    ).json()
    client.post(
        "/api/tasks",
        headers=admin_h,
        json={"title": "Q4 Audit Prep", "employee_id": e_keep["id"], "project_name": "Audit2026", "priority": "high", "status": "in_progress"},
    )

    # Search & filter checks
    assert len(client.get("/api/employees?search=Neha&department=Finance", headers=admin_h).json()) == 1
    assert len(client.get("/api/employees?search=Neha&department=Engineering", headers=admin_h).json()) == 0
    assert len(client.get("/api/tasks?search=Audit&priority=high&status_filter=in_progress", headers=admin_h).json()) == 1

    # Create backup before creating extra post-backup employee
    bk = client.post("/api/backups", headers=admin_h)
    assert bk.status_code == 201
    bk_name = bk.json()["filename"]

    client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "BK999", "full_name": "Temp Post Backup", "email": "tempbk@co.com", "department": "QA", "designation": "QA"},
    )
    assert len(client.get("/api/employees", headers=admin_h).json()) == 2

    # Path traversal blocked
    assert client.post("/api/backups/.._secret.zip/restore", headers=admin_h).status_code in (400, 404)

    # Restore backup atomically -> Temp Post Backup removed, Neha & Task remain
    rest = client.post(f"/api/backups/{bk_name}/restore", headers=admin_h)
    assert rest.status_code == 200, rest.text
    assert rest.json()["restored_from"] == bk_name

    emps_after = client.get("/api/employees", headers=admin_h).json()
    assert [e["employee_code"] for e in emps_after] == ["BK101"]
    assert len(client.get("/api/tasks", headers=admin_h).json()) == 1
    assert any(a["action"] == "DB_BACKUP_RESTORED" for a in client.get("/api/audit-logs?action=DB_BACKUP_RESTORED", headers=admin_h).json())
