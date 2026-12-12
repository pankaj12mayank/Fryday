"""Tests for the Fryday background scheduler: default jobs, CRUD permissions and run idempotency."""

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.system import JobRun, ScheduledJob
from app.services import scheduler_service
from tests.conftest import login_headers


def _create_user(SessionLocal, email: str, role: str) -> None:
    from app.models.user import User as _User

    with SessionLocal() as db:
        db.add(_User(email=email, full_name=email, password_hash=hash_password("Password1!"), role=role, is_active=True))
        db.commit()


def test_default_scheduled_jobs_created(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    assert client.get("/api/schedules", headers=admin_h).status_code == 200

    with SessionLocal() as db:
        jobs = db.query(ScheduledJob).all()
        names = {job.name for job in jobs}
        assert names == {"daily_pulse", "morning_digest", "monthly_generation", "nightly_backup", "challenge_refresh", "challenge_weekly_digest"}
        assert len(jobs) == 6
        assert all(job.enabled for job in jobs)


def test_scheduled_job_crud_and_role_permissions(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    created = client.post(
        "/api/schedules",
        headers=admin_h,
        json={"name": "qa_digest_job", "job_type": "morning_digest", "schedule_cron": "15 9 * * *", "run_day_of_month": None, "enabled": True},
    )
    assert created.status_code == 201, created.text
    assert created.json()["schedule_cron"] == "15 9 * * *"

    updated = client.put("/api/schedules/qa_digest_job", headers=admin_h, json={"schedule_cron": "30 10 * * *", "enabled": False})
    assert updated.status_code == 200, updated.text
    assert updated.json()["schedule_cron"] == "30 10 * * *"
    assert updated.json()["enabled"] is False

    dup = client.post(
        "/api/schedules",
        headers=admin_h,
        json={"name": "qa_digest_job", "job_type": "morning_digest", "schedule_cron": "0 8 * * *", "enabled": True},
    )
    assert dup.status_code == 409

    deleted = client.delete("/api/schedules/qa_digest_job", headers=admin_h)
    assert deleted.status_code == 200

    # HR is read-only for schedules.
    _create_user(SessionLocal, "hr_sched@co.com", "hr")
    hr_h = login_headers(client, "hr_sched@co.com", "Password1!")
    assert client.get("/api/schedules", headers=hr_h).status_code == 200
    assert client.put("/api/schedules/daily_pulse", headers=hr_h, json={"enabled": False}).status_code == 403
    assert client.delete("/api/schedules/daily_pulse", headers=hr_h).status_code == 403
    assert (
        client.post(
            "/api/schedules",
            headers=hr_h,
            json={"name": "hr_job", "job_type": "morning_digest", "schedule_cron": "0 8 * * *", "enabled": True},
        ).status_code
        == 403
    )

    # Project Manager may read schedules but not change them.
    _create_user(SessionLocal, "pm_sched@co.com", "project_manager")
    pm_h = login_headers(client, "pm_sched@co.com", "Password1!")
    assert client.get("/api/schedules", headers=pm_h).status_code == 200
    assert client.put("/api/schedules/daily_pulse", headers=pm_h, json={"enabled": False}).status_code == 403
    assert client.delete("/api/schedules/daily_pulse", headers=pm_h).status_code == 403
    assert client.post("/api/schedules/nightly_backup/run", headers=pm_h).status_code == 403

    # Employee role is valid again and can sign in; it is self-service only.
    _create_user(SessionLocal, "emp_sched@co.com", "employee")
    emp_login = client.post("/api/auth/login", json={"email": "emp_sched@co.com", "password": "Password1!"})
    assert emp_login.status_code == 200, emp_login.text
    emp_h = {"Authorization": f"Bearer {emp_login.json()['access_token']}"}
    assert client.get("/api/schedules", headers=emp_h).status_code == 403


def test_scheduled_job_nightly_backup_run_logs_success(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    backup_run = client.post("/api/schedules/nightly_backup/run", headers=admin_h)
    assert backup_run.status_code == 200, backup_run.text
    assert backup_run.json()["status"] == "success"

    with SessionLocal() as db:
        run = db.query(JobRun).filter(JobRun.job_name == "nightly_backup").order_by(JobRun.id.desc()).first()
        assert run is not None
        assert run.status == "success"
        assert run.triggered_by == "manual"
        assert run.error is None


def test_scheduled_job_failure_is_recorded(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    # Use a dedicated job with a handler that fails to verify failure recording.
    with SessionLocal() as db:
        db.add(ScheduledJob(name="qa_fail_job", job_type="qa_fail_job", schedule_cron="0 9 * * *", run_day_of_month=None, enabled=True))
        db.commit()

    def _boom(db: Session) -> dict:
        raise RuntimeError("boom")

    scheduler_service.register_job_handler("qa_fail_job", _boom)
    try:
        result = client.post("/api/schedules/qa_fail_job/run", headers=admin_h)
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "failed"
    finally:
        scheduler_service.unregister_job_handler("qa_fail_job")

    with SessionLocal() as db:
        job = db.query(ScheduledJob).filter(ScheduledJob.name == "qa_fail_job").first()
        assert job is not None
        assert job.last_run_status == "failed"
        assert job.last_error

        run = db.query(JobRun).filter(JobRun.job_name == "qa_fail_job").order_by(JobRun.id.desc()).first()
        assert run is not None
        assert run.status == "failed"
        assert run.error
        assert run.finished_at is not None


def test_scheduled_job_duplicate_run_is_idempotent(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        db.add(
            ScheduledJob(
                name="qa_dup_job",
                job_type="qa_dup_job",
                schedule_cron="0 9 * * *",
                run_day_of_month=None,
                enabled=True,
            )
        )
        db.commit()

        calls = {"count": 0}

        def _qa_handler(db: Session) -> dict:
            calls["count"] += 1
            return {"ok": True}

        scheduler_service.register_job_handler("qa_dup_job", _qa_handler)
        try:
            first = scheduler_service.run_job(
                db,
                job_name="qa_dup_job",
                job_type="qa_dup_job",
                triggered_by="schedule",
                handler=_qa_handler,
            )
            assert first["status"] == "success"
            assert calls["count"] == 1

            second = scheduler_service.run_job(
                db,
                job_name="qa_dup_job",
                job_type="qa_dup_job",
                triggered_by="schedule",
                handler=_qa_handler,
            )
            assert second["status"] == "skipped"
            assert calls["count"] == 1
        finally:
            scheduler_service.unregister_job_handler("qa_dup_job")
