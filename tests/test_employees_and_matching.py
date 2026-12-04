"""Tests for Employee Management, Excel import/template, and Employee Matching."""

from io import BytesIO
import openpyxl
from tests.conftest import login_headers


def test_employee_crud_and_excel_import(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create employee
    res = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP001",
            "full_name": "Aarav Patel",
            "email": "aarav@company.com",
            "department": "Engineering",
            "designation": "Backend Engineer",
            "team_name": "Platform",
            "aliases": ["Aarav P", "apatel"],
        },
    )
    assert res.status_code == 201
    emp_id = res.json()["id"]

    # Duplicate code rejected
    dup = client.post(
        "/api/employees",
        headers=admin_h,
        json={
            "employee_code": "EMP001",
            "full_name": "Other",
            "email": "other@company.com",
            "department": "Engineering",
            "designation": "QA",
        },
    )
    assert dup.status_code == 409

    # Download employee template
    tpl = client.get("/api/employees/template/download", headers=admin_h)
    assert tpl.status_code == 200
    assert tpl.content[:2] == b"PK"

    # Bulk import Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Employee Code", "Full Name", "Email", "Department", "Designation", "Aliases"])
    ws.append(["EMP002", "Neha Verma", "neha@company.com", "Product", "PMO Analyst", "Neha V."])
    buf = BytesIO()
    wb.save(buf)

    imp = client.post(
        "/api/employees/import",
        headers=admin_h,
        files={"file": ("emps.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp.status_code == 200
    assert imp.json()["created"] == 1

    listed = client.get("/api/employees?search=Neha", headers=admin_h)
    assert len(listed.json()) == 1
    assert listed.json()[0]["employee_code"] == "EMP002"

    # Update & delete
    upd = client.patch(f"/api/employees/{emp_id}", headers=admin_h, json={"designation": "Lead Engineer"})
    assert upd.status_code == 200
    assert upd.json()["designation"] == "Lead Engineer"
