"""Tests for Authentication, Bootstrap Admin, Zero Invented Employees, and User Management."""

from tests.conftest import login_headers


def test_bootstrap_admin_and_no_invented_employees(test_env):
    client, _ = test_env
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"

    headers = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "super_admin"

    # Zero invented employees must exist initially
    emps = client.get("/api/employees", headers=headers)
    assert emps.status_code == 200
    assert emps.json() == []


def test_user_crud_and_change_password(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create HR and PMO users
    r_hr = client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "hr@company.com", "full_name": "HR Lead", "password": "Password123!", "role": "hr"},
    )
    assert r_hr.status_code == 201
    hr_id = r_hr.json()["id"]

    # HR has read-only user visibility and cannot create users
    hr_h = login_headers(client, "hr@company.com", "Password123!")
    assert client.get("/api/users", headers=hr_h).status_code == 200
    denied = client.post(
        "/api/users",
        headers=hr_h,
        json={"email": "x@company.com", "full_name": "X", "password": "Password123!", "role": "hr"},
    )
    assert denied.status_code == 403

    # Only the supported roles are accepted; unknown roles are rejected.
    bad_role = client.post(
        "/api/users",
        headers=admin_h,
        json={"email": "badrole@company.com", "full_name": "Bad", "password": "Password123!", "role": "hacker"},
    )
    assert bad_role.status_code == 422

    # Change password works
    chg = client.post(
        "/api/auth/change-password",
        headers=hr_h,
        json={"current_password": "Password123!", "new_password": "NewPassword123!"},
    )
    assert chg.status_code == 200
    new_hr_h = login_headers(client, "hr@company.com", "NewPassword123!")
    assert client.get("/api/auth/me", headers=new_hr_h).status_code == 200

    # Admin updates user
    upd = client.patch(f"/api/users/{hr_id}", headers=admin_h, json={"full_name": "HR Director"})
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "HR Director"
