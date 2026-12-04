"""Tests for Tasks, HR/PMO strict evaluation separation, and RBAC."""

from tests.conftest import login_headers


def test_strict_hr_pmo_separation_and_task_flow(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Create HR and project manager users
    client.post("/api/users", headers=admin_h, json={"email": "hr@t.com", "full_name": "HR", "password": "Password1!", "role": "hr"})
    client.post("/api/users", headers=admin_h, json={"email": "pmo@t.com", "full_name": "PMO", "password": "Password1!", "role": "project_manager"})
    emp = client.post(
        "/api/employees",
        headers=admin_h,
        json={"employee_code": "EMP201", "full_name": "Dev One", "email": "dev1@t.com", "department": "Eng", "designation": "Dev"},
    ).json()

    hr_h = login_headers(client, "hr@t.com", "Password1!")
    pmo_h = login_headers(client, "pmo@t.com", "Password1!")

    # Project manager owns a project and the employee is assigned to it
    project = client.post(
        "/api/projects",
        headers=pmo_h,
        json={"project_code": "ALPHA", "name": "Alpha"},
    ).json()
    assert client.post(
        f"/api/projects/{project['id']}/assignments",
        headers=pmo_h,
        json={"employee_id": emp["id"], "allocation_pct": 100},
    ).status_code == 201

    # PM creates task, updates it to completed, and verifies it
    tk = client.post(
        "/api/tasks",
        headers=pmo_h,
        json={"title": "Build API", "employee_id": emp["id"], "project_name": "Alpha", "due_date": "2026-12-10"},
    )
    assert tk.status_code == 201
    task_id = tk.json()["id"]

    upd = client.patch(f"/api/tasks/{task_id}", headers=pmo_h, json={"status": "completed", "actual_hours": 6})
    assert upd.status_code == 200
    assert upd.json()["status"] == "completed"

    ver = client.post(f"/api/tasks/{task_id}/verify", headers=pmo_h, json={"verification_status": "approved", "verification_notes": "Clean"})
    assert ver.status_code == 200
    assert ver.json()["verification_status"] == "approved"

    # Strict separation: PMO CANNOT create HR evaluation
    pmo_tries_hr = client.post(
        "/api/hr-evaluations",
        headers=pmo_h,
        json={
            "employee_id": emp["id"],
            "evaluation_date": "2026-12-01",
            "period_month": "2026-12",
            "attendance_score": 90,
            "punctuality_score": 90,
            "leave_compliance_score": 90,
            "conduct_engagement_score": 90,
        },
    )
    assert pmo_tries_hr.status_code == 403

    # Strict separation: HR CANNOT create PMO evaluation
    hr_tries_pmo = client.post(
        "/api/pmo-evaluations",
        headers=hr_h,
        json={
            "employee_id": emp["id"],
            "evaluation_date": "2026-12-01",
            "period_month": "2026-12",
            "delivery_timeliness_score": 90,
            "quality_ownership_score": 90,
            "scrum_eod_discipline_score": 90,
            "blocker_management_score": 90,
        },
    )
    assert hr_tries_pmo.status_code == 403

    # HR creates and approves HR evaluation
    hr_ev = client.post(
        "/api/hr-evaluations",
        headers=hr_h,
        json={
            "employee_id": emp["id"],
            "evaluation_date": "2026-12-01",
            "period_month": "2026-12",
            "attendance_score": 100,
            "punctuality_score": 80,
            "leave_compliance_score": 90,
            "conduct_engagement_score": 95,
            "evidence_refs": [{"type": "hrms", "id": 1}],
            "submit_for_approval": True,
        },
    )
    assert hr_ev.status_code == 201
    hr_ev_id = hr_ev.json()["id"]
    dec = client.post(f"/api/hr-evaluations/{hr_ev_id}/decision", headers=hr_h, json={"decision": "approved", "remarks": "Verified"})
    assert dec.status_code == 200 and dec.json()["approval_status"] == "approved"

    # Locked once approved
    locked = client.patch(f"/api/hr-evaluations/{hr_ev_id}", headers=hr_h, json={"attendance_score": 50})
    assert locked.status_code == 400
