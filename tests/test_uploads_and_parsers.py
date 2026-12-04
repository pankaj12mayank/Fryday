"""Tests for Scrum PDF (PyMuPDF), HRMS Excel (Pandas/OpenPyXL), Bulk EOD, and Unmatched Resolution."""

from io import BytesIO
import pymupdf as fitz
import openpyxl
from tests.conftest import login_headers


def _make_scrum_pdf(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_scrum_pdf_hrms_excel_bulk_eod_and_unmatched_resolution(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create one known employee
    emp_res = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP101",
            "full_name": "Riya Sharma",
            "email": "riya@company.com",
            "department": "Engineering",
            "designation": "Software Engineer",
        },
    )
    riya_id = emp_res.json()["id"]

    # Create second employee later resolved from unmatched
    emp2_res = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP102",
            "full_name": "Kabir Mehta",
            "email": "kabir@company.com",
            "department": "QA",
            "designation": "QA Engineer",
        },
    )
    kabir_id = emp2_res.json()["id"]

    # 1. Scrum PDF upload (one exact match, one unmatched nickname)
    pdf_bytes = _make_scrum_pdf([
        "Daily Scrum Report - 2026-12-01",
        "Employee: [EMP101] Riya Sharma",
        "Yesterday: Completed auth endpoints",
        "Today: Building dashboard charts",
        "Blockers: Waiting for staging credentials",
        "Employee: K. Mehta",
        "Yesterday: Smoke test suite",
        "Today: Regression testing",
        "Blockers: None",
    ])
    scr_res = client.post(
        "/api/uploads/scrum-pdf",
        headers=admin_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("scrum.pdf", pdf_bytes, "application/pdf")},
    )
    assert scr_res.status_code == 200, scr_res.text
    scr_data = scr_res.json()
    assert scr_data["total_records"] == 2
    assert scr_data["matched_records"] == 1
    assert scr_data["unmatched_records"] == 1
    assert scr_data["summary_stats"]["blockers_detected"] == 1

    # 2. HRMS Excel upload
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Employee Name", "Attendance Date", "Status", "Check In", "Check Out"])
    ws.append(["EMP101", "Riya Sharma", "2026-12-01", "Present", "10:05", "18:35"])
    ws.append(["EMP102", "Kabir Mehta", "2026-12-01", "WFH", "09:15", "18:00"])
    xbuf = BytesIO()
    wb.save(xbuf)

    hrm_res = client.post(
        "/api/uploads/hrms-excel",
        headers=admin_h,
        data={"report_date": "2026-12-01"},
        files={"file": ("hrms.xlsx", xbuf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert hrm_res.status_code == 200, hrm_res.text
    assert hrm_res.json()["matched_records"] == 2
    assert hrm_res.json()["summary_stats"]["late_count"] == 1  # Riya checked in at 10:05 (> 09:30 + 15m)

    # Check template endpoint works
    tpl = client.get("/api/uploads/hrms-template", headers=admin_h)
    assert tpl.status_code == 200 and tpl.content[:2] == b"PK"

    # 3. Bulk EOD submission
    eod_text = """--- Riya Sharma ---
Completed: Finished dashboard endpoints
Planned: Add chart tooltips
Hours: 8.5

--- K. Mehta ---
Completed: Verified regression checklist
Blockers: None
Hours: 8"""
    eod_res = client.post(
        "/api/uploads/eod-bulk",
        headers=admin_h,
        json={"eod_date": "2026-12-01", "raw_text": eod_text},
    )
    assert eod_res.status_code == 200, eod_res.text
    assert eod_res.json()["total_records"] == 2

    # 4. Unmatched queue should have K. Mehta from Scrum and EOD
    unm = client.get("/api/uploads/unmatched", headers=admin_h).json()
    assert len(unm) == 2

    for item in unm:
        r = client.post(
            "/api/uploads/resolve-unmatched",
            headers=admin_h,
            json={
                "record_type": item["record_type"],
                "record_id": item["record_id"],
                "employee_id": kabir_id,
                "save_alias": True,
            },
        )
        assert r.status_code == 200

    # Queue is now empty and alias "K. Mehta" saved on Kabir
    assert client.get("/api/uploads/unmatched", headers=admin_h).json() == []
    kabir = client.get(f"/api/employees/{kabir_id}", headers=admin_h).json()
    assert "K. Mehta" in kabir["aliases"]
    assert riya_id != kabir_id
