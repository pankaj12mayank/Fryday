"""Tests for Prompt 5 (Scrum PDF/Excel, OCR, HRMS Mapping, Strict Matching, Overwrite Guard) and Prompt 6 (Bulk EOD Text/TXT/CSV)."""

from io import BytesIO
import json
import openpyxl
from tests.conftest import login_headers


def test_prompt5_strict_matching_manual_column_mapping_and_overwrite_guard(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    rahul = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP901", "full_name": "Rahul Sharma", "email": "rahul@co.com", "department": "Eng", "designation": "Dev"},
    ).json()
    client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP902", "full_name": "Priya Nair", "email": "priya@co.com", "department": "Eng", "designation": "Dev"},
    )

    # 1. HRMS Excel with non-standard headers + 1 invalid date + 1 ambiguous first-name-only ("Rahul")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Staff Code", "Staff Name", "Work Day", "Punch In", "Punch Out", "Leave Typ", "Leave Stat", "Rem Bal"])
    ws.append(["", "Rahul", "2026-12-03", "09:45", "18:30", "", "", ""])
    ws.append(["EMP902", "Priya Nair", "2026-12-03", "09:15", "18:00", "Casual", "approved", "6"])
    ws.append(["EMP902", "Priya Nair", "invalid-date", "09:15", "18:00", "", "", ""])
    xbuf = BytesIO()
    wb.save(xbuf)
    raw_xlsx = xbuf.getvalue()

    # Initial auto-preview misses custom header "Staff Code" -> Rahul matched as ambiguous (NOT guessed!)
    prev1 = client.post(
        "/api/uploads/hrms/preview",
        headers=admin_h,
        data={"report_date": "2026-12-03"},
        files={"file": ("custom_hrms.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev1.status_code == 200, prev1.text
    p1 = prev1.json()
    assert "Staff Code" in p1["available_headers"]

    # Apply manual column mapping
    mapping = {
        "employee_code": "Staff Code",
        "employee_name": "Staff Name",
        "attendance_date": "Work Day",
        "check_in": "Punch In",
        "check_out": "Punch Out",
        "leave_type": "Leave Typ",
        "leave_status": "Leave Stat",
        "leave_balance": "Rem Bal",
    }
    prev2 = client.post(
        "/api/uploads/hrms/preview",
        headers=admin_h,
        data={"report_date": "2026-12-03", "column_mapping": json.dumps(mapping)},
        files={"file": ("custom_hrms.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev2.status_code == 200, prev2.text
    p2 = prev2.json()
    assert len(p2["errors"]) == 1  # invalid-date caught cleanly without losing valid rows
    assert len(p2["rows"]) == 2
    by_name = {r["raw_employee_name"]: r for r in p2["rows"]}
    # Strict rule: "Rahul" vs "Rahul Sharma" is ambiguous and NEVER auto-assigned!
    assert by_name["Rahul"]["match_status"] == "ambiguous"
    assert by_name["Rahul"]["employee_id"] is None
    assert len(by_name["Rahul"]["candidates"]) >= 1
    assert by_name["Priya Nair"]["match_status"] == "matched"
    assert by_name["Priya Nair"]["leave_balance"] == 6.0

    # Confirm Rahul manually & commit
    commit_rows = []
    for r in p2["rows"]:
        cr = dict(r)
        if r["raw_employee_name"] == "Rahul":
            cr["employee_id"] = rahul["id"]
            cr["save_alias"] = True
        commit_rows.append(cr)

    c1 = client.post(
        "/api/uploads/hrms/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-03",
            "original_filename": "custom_hrms.xlsx",
            "file_hash": p2["file_hash"],
            "overwrite_existing": False,
            "rows": commit_rows,
        },
    )
    assert c1.status_code == 200, c1.text
    assert c1.json()["matched_records"] == 2

    # Re-commit without overwrite confirmation is blocked (409)
    c_dup = client.post(
        "/api/uploads/hrms/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-03",
            "original_filename": "custom_hrms.xlsx",
            "file_hash": p2["file_hash"],
            "overwrite_existing": False,
            "rows": commit_rows,
        },
    )
    assert c_dup.status_code == 409

    # Explicit overwrite_existing=True updates cleanly
    c_ow = client.post(
        "/api/uploads/hrms/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-03",
            "original_filename": "custom_hrms.xlsx",
            "file_hash": p2["file_hash"],
            "overwrite_existing": True,
            "rows": commit_rows,
        },
    )
    assert c_ow.status_code == 200

    # 2. Scrum Excel upload preview + commit (weekly cadence)
    swb = openpyxl.Workbook()
    sws = swb.active
    sws.append(["Employee ID", "Members", "Project", "Yesterday", "Today", "Blockers", "Delivery Date", "Status"])
    sws.append(["EMP901", "Rahul Sharma", "Project Alpha", "Auth API", "Dashboard UI", "None", "2026-12-05", "In Process"])
    sbuf = BytesIO()
    swb.save(sbuf)
    sp = client.post(
        "/api/uploads/scrum/preview",
        headers=admin_h,
        data={"report_date": "2026-12-03", "period_type": "weekly"},
        files={"file": ("weekly_scrum.xlsx", sbuf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert sp.status_code == 200, sp.text
    sp_data = sp.json()
    assert sp_data["rows"][0]["project_name"] == "Project Alpha"
    assert sp_data["rows"][0]["delivery_date"] == "2026-12-05"
    sc = client.post(
        "/api/uploads/scrum/commit",
        headers=admin_h,
        json={
            "report_date": "2026-12-03",
            "period_type": "weekly",
            "original_filename": "weekly_scrum.xlsx",
            "file_hash": sp_data["file_hash"],
            "overwrite_existing": False,
            "rows": sp_data["rows"],
        },
    )
    assert sc.status_code == 200 and sc.json()["matched_records"] == 1


def test_prompt6_bulk_eod_text_txt_csv_preview_and_correction(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    rahul = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP951", "full_name": "Rahul", "email": "rahul2@co.com", "department": "Eng", "designation": "Dev"},
    ).json()
    priya = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP952", "full_name": "Priya", "email": "priya2@co.com", "department": "Eng", "designation": "Dev"},
    ).json()

    sample_text = """Employee: Rahul
Project: Project A
Completed: Login API
Pending: Dashboard API
Blocked: Third-party API access

Employee: Priya
Project: Project B
Completed: Payment integration
Pending: Payment testing
Blocked: None"""

    # 1. Text Preview
    prev = client.post("/api/uploads/eod-bulk/preview", headers=admin_h, data={"eod_date": "2026-12-03", "raw_text": sample_text})
    assert prev.status_code == 200, prev.text
    pdata = prev.json()
    assert len(pdata["rows"]) == 2
    assert pdata["rows"][0]["employee_id"] == rahul["id"]
    assert pdata["rows"][0]["project_name"] == "Project A"
    assert pdata["rows"][0]["pending_tasks"] == "Dashboard API"
    assert pdata["rows"][0]["blockers"] == "Third-party API access"
    assert pdata["rows"][1]["employee_id"] == priya["id"]
    assert pdata["rows"][1]["blockers"] is None

    # Commit with manual correction
    pdata["rows"][0]["next_day_commitments"] = "Complete Dashboard API after key grant"
    comm = client.post(
        "/api/uploads/eod-bulk/commit",
        headers=admin_h,
        json={
            "eod_date": "2026-12-03",
            "original_filename": "pasted.txt",
            "file_hash": pdata["file_hash"],
            "overwrite_existing": False,
            "rows": pdata["rows"],
        },
    )
    assert comm.status_code == 200 and comm.json()["matched_records"] == 2

    # 2. CSV upload preview
    csv_bytes = b"Employee Name,Project,Completed,Pending,Blocked,Hours\nRahul,Project A,Bug fixes,Unit tests,None,8\n"
    prev_csv = client.post(
        "/api/uploads/eod-bulk/preview",
        headers=admin_h,
        data={"eod_date": "2026-12-04"},
        files={"file": ("eod.csv", csv_bytes, "text/csv")},
    )
    assert prev_csv.status_code == 200 and prev_csv.json()["rows"][0]["hours_logged"] == 8.0

    # 3. TXT file upload preview (with missing project -> missing_information flagged)
    txt_bytes = b"Employee: Priya\nCompleted: QA signoff\n"
    prev_txt = client.post(
        "/api/uploads/eod-bulk/preview",
        headers=admin_h,
        data={"eod_date": "2026-12-04"},
        files={"file": ("eod.txt", txt_bytes, "text/plain")},
    )
    assert prev_txt.status_code == 200
    assert "project" in prev_txt.json()["rows"][0]["missing_information"]
