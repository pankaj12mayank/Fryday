"""Background job scheduling (APScheduler) with database-persisted schedules and run observability."""

from collections.abc import Callable
from datetime import date, datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import SessionLocal
from app.models.system import JobRun, ScheduledJob, utcnow
from app.models.user import User

JobHandler = Callable[[Session], dict]

DEFAULT_JOBS: list[dict] = [
    {
        "name": "daily_pulse",
        "job_type": "daily_pulse",
        "schedule_cron": "0 18 * * *",
        "run_day_of_month": None,
        "enabled": True,
    },
    {
        "name": "morning_digest",
        "job_type": "morning_digest",
        "schedule_cron": "0 8 * * *",
        "run_day_of_month": None,
        "enabled": True,
    },
    {
        "name": "monthly_generation",
        "job_type": "monthly_generation",
        "schedule_cron": "0 3 1 * *",
        "run_day_of_month": "1",
        "enabled": True,
    },
    {
        "name": "nightly_backup",
        "job_type": "nightly_backup",
        "schedule_cron": "0 2 * * *",
        "run_day_of_month": None,
        "enabled": True,
    },
    {
        "name": "challenge_refresh",
        "job_type": "challenge_refresh",
        "schedule_cron": "30 0 * * *",
        "run_day_of_month": None,
        "enabled": True,
    },
    {
        "name": "challenge_weekly_digest",
        "job_type": "challenge_weekly_digest",
        "schedule_cron": "0 9 * * 1",
        "run_day_of_month": None,
        "enabled": True,
    },
]

_JOB_HANDLERS: dict[str, JobHandler] = {}


def register_job_handler(job_type: str, handler: JobHandler) -> None:
    """Register (or replace) the execution handler for a job type."""
    _JOB_HANDLERS[job_type] = handler


def get_job_handler(job_type: str) -> JobHandler | None:
    """Return the registered execution handler for a job type, if any."""
    return _JOB_HANDLERS.get(job_type)


def unregister_job_handler(job_type: str) -> None:
    """Remove a registered job handler (used by tests and hot reloads)."""
    _JOB_HANDLERS.pop(job_type, None)


def _register_default_handlers() -> None:
    """Register built-in job handlers that are ready for execution."""

    def _run_nightly_backup(db: Session) -> dict:
        from app.services.backup_service import create_database_backup

        return create_database_backup(db, encrypt=True, upload_s3=True, prune=True)

    def _run_daily_pulse(db: Session) -> dict:
        from app.services.scoring_service import compute_daily_performance
        today = datetime.now(timezone.utc).date()
        records = compute_daily_performance(db, today)
        return {"processed": len(records), "target_date": str(today)}

    def _run_morning_digest(db: Session) -> dict:
        from app.services.dashboard_service import get_overview_dashboard
        from app.services.email_service import send_template_email
        from app.services.settings_service import get_settings_map
        today = datetime.now(timezone.utc).date()
        settings_map = get_settings_map(db)
        enabled = str(settings_map.get("notification_email_enabled", "true")).lower() in {"1", "true", "yes", "on"}
        if not enabled:
            return {"message": "Morning digest skipped: email notifications disabled.", "sent": 0}
        overview = get_overview_dashboard(db, today, None)
        kpis = overview.get("kpis", {})
        recipients = [u.email for u in db.query(User).filter(User.is_active.is_(True), User.role.in_(["super_admin", "project_manager", "hr"])).all() if u.email]
        sent, errors = 0, []
        for r in recipients:
            ctx = {
                "date": str(today), "recipient_name": r,
                "missing_eods": kpis.get("missing_eod_today", 0),
                "open_blockers": kpis.get("open_blockers", 0),
                "late_absent": kpis.get("late_or_absent_today", 0),
            }
            try:
                res = send_template_email(db, template_key_prefix="daily_digest", to=r, context=ctx)
                if res.get("sent"):
                    sent += 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"{r}:{type(e).__name__}")
        return {"message": "Morning digest executed.", "sent": sent, "recipients": len(recipients), "errors": errors[:10]}

    def _run_challenge_refresh(db: Session) -> dict:
        from app.services.challenge_service import refresh_all_challenges

        return refresh_all_challenges(db)

    def _run_challenge_weekly_digest(db: Session) -> dict:
        from app.services.challenge_service import send_weekly_digests

        return send_weekly_digests(db)

    register_job_handler("nightly_backup", _run_nightly_backup)
    register_job_handler("daily_pulse", _run_daily_pulse)
    register_job_handler("morning_digest", _run_morning_digest)
    register_job_handler("challenge_refresh", _run_challenge_refresh)
    register_job_handler("challenge_weekly_digest", _run_challenge_weekly_digest)


_register_default_handlers()


def _cron_to_trigger(cron: str) -> CronTrigger | None:
    """Convert a simple APScheduler cron expression (e.g. ``0 18 * * *``) into a CronTrigger."""
    parts = [part.strip() for part in (cron or "").split() if part.strip()]
    if len(parts) < 2:
        return None
    try:
        minute = int(parts[0])
        hour = int(parts[1])
    except ValueError:
        return None
    day_of_month = parts[2] if len(parts) > 2 else "*"
    month_of_year = parts[3] if len(parts) > 3 else "*"
    day_of_week = parts[4] if len(parts) > 4 else "*"
    year = parts[5] if len(parts) > 5 else "*"
    return CronTrigger(minute=minute, hour=hour, day=day_of_month, month=month_of_year, day_of_week=day_of_week, year=year)


def _scheduled_job_fn(job_name: str) -> Callable[[], None]:
    """Build a no-argument APScheduler job function that executes a named job via its DB schedule."""

    def _run() -> None:
        db = SessionLocal()
        try:
            job = db.query(ScheduledJob).filter(ScheduledJob.name == job_name).first()
            job_type = job.job_type if job else job_name
            run_job(
                db,
                job_name=job_name,
                job_type=job_type,
                triggered_by="schedule",
                handler=get_job_handler(job_type),
            )
        finally:
            db.close()

    return _run


def sync_scheduler_jobs(scheduler: BackgroundScheduler, db: Session) -> list[str]:
    """Add or refresh APScheduler jobs from the enabled ScheduledJob rows persisted in the database."""
    added: list[str] = []
    for job in db.query(ScheduledJob).order_by(ScheduledJob.name).all():
        if not job.enabled:
            continue
        trigger = _cron_to_trigger(job.schedule_cron)
        if trigger is None:
            continue
        scheduler.add_job(
            func=_scheduled_job_fn(job.name),
            trigger=trigger,
            id=job.name,
            replace_existing=True,
        )
        added.append(job.name)
    return added


def ensure_default_jobs(db: Session) -> list[ScheduledJob]:
    """Create default scheduled jobs that are missing (idempotent, safe for restarts)."""
    existing = {job.name for job in db.query(ScheduledJob.name).all()}
    created: list[ScheduledJob] = []
    for item in DEFAULT_JOBS:
        if item["name"] in existing:
            continue
        job = ScheduledJob(**item)  # type: ignore[arg-type]
        db.add(job)
        created.append(job)
    if created:
        db.commit()
    return db.query(ScheduledJob).order_by(ScheduledJob.name).all()


def list_jobs(db: Session) -> list[ScheduledJob]:
    """Return all scheduled jobs ordered by name."""
    return db.query(ScheduledJob).order_by(ScheduledJob.name).all()


def get_job(db: Session, name: str) -> ScheduledJob | None:
    """Return a scheduled job by name, or None when missing."""
    return db.query(ScheduledJob).filter(ScheduledJob.name == name).first()


def create_job(
    db: Session,
    *,
    name: str,
    job_type: str,
    schedule_cron: str,
    run_day_of_month: str | None,
    enabled: bool,
    user: User | None = None,
) -> ScheduledJob:
    """Create a new scheduled job and audit-log the administrative action."""
    job = ScheduledJob(
        name=name,
        job_type=job_type,
        schedule_cron=schedule_cron,
        run_day_of_month=run_day_of_month,
        enabled=enabled,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    log_audit(
        db,
        action="SCHEDULED_JOB_CREATED",
        entity_type="scheduled_job",
        entity_id=name,
        user=user,
        details={"job_type": job_type, "schedule_cron": schedule_cron, "enabled": enabled},
    )
    db.commit()
    return job


def update_job(
    db: Session,
    *,
    job: ScheduledJob,
    schedule_cron: str | None = None,
    run_day_of_month: str | None = None,
    enabled: bool | None = None,
    user: User | None = None,
) -> ScheduledJob:
    """Update a scheduled job and audit-log the administrative action."""
    if schedule_cron is not None:
        job.schedule_cron = schedule_cron
    if run_day_of_month is not None:
        job.run_day_of_month = run_day_of_month
    if enabled is not None:
        job.enabled = enabled
    job.updated_by = user.id if user else None
    db.commit()
    log_audit(
        db,
        action="SCHEDULED_JOB_UPDATED",
        entity_type="scheduled_job",
        entity_id=job.name,
        user=user,
        details={"schedule_cron": job.schedule_cron, "enabled": job.enabled, "run_day_of_month": job.run_day_of_month},
    )
    db.commit()
    return job


def delete_job(db: Session, *, name: str, user: User | None = None) -> bool:
    """Delete a scheduled job and audit-log the administrative action."""
    job = db.query(ScheduledJob).filter(ScheduledJob.name == name).first()
    if job is None:
        return False
    db.delete(job)
    db.commit()
    log_audit(
        db,
        action="SCHEDULED_JOB_DELETED",
        entity_type="scheduled_job",
        entity_id=name,
        user=user,
        details={"job_type": job.job_type},
    )
    db.commit()
    return True


def _to_utc_date(value: datetime) -> date:
    """Coerce a possibly timezone-naive datetime to a UTC calendar date."""
    normalized = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return normalized.date()


def run_job(
    db: Session,
    *,
    job_name: str,
    job_type: str,
    triggered_by: str,
    user: User | None = None,
    handler: JobHandler | None = None,
) -> dict:
    """Execute a job once, honouring idempotent skip for repeated scheduled runs of the same day."""
    job = db.query(ScheduledJob).filter(ScheduledJob.name == job_name).first()
    run_day: date = date.fromisoformat(job.run_day_of_month) if job and job.run_day_of_month else date.today()
    last_run_at = job.last_run_at if job else None
    last_run_status = job.last_run_status if job else None

    idempotent_skip = (
        triggered_by == "schedule"
        and job is not None
        and job.enabled
        and last_run_status == "success"
        and last_run_at is not None
        and _to_utc_date(last_run_at) == run_day
    )
    if idempotent_skip and job is not None:
        return {"job_name": job_name, "status": "skipped", "idempotent": True, "run_day": run_day.isoformat()}

    start = utcnow()
    status_value = "success"
    error_value: str | None = None
    details_value: dict = {}
    duration_ms = 0
    if handler is None:
        status_value = "failed"
        error_value = "No job handler registered."
    else:
        try:
            outcome = handler(db)
            details_value = outcome if isinstance(outcome, dict) else {"value": str(outcome)}
        except Exception as exc:  # noqa: BLE001
            status_value = "failed"
            error_value = f"{type(exc).__name__}: {exc}"
            details_value = {"error": str(exc)}
    finished = utcnow()
    duration_ms = int((finished - start).total_seconds() * 1000)
    db.add(
        JobRun(
            job_name=job_name,
            status=status_value,
            started_at=start,
            finished_at=finished,
            duration_ms=duration_ms,
            triggered_by=triggered_by,
            details=details_value,
            error=error_value,
        )
    )
    if job is not None:
        job.last_run_at = finished
        job.last_run_status = status_value
        job.last_error = error_value
        job.last_run_details = details_value

    db.commit()
    log_audit(
        db,
        action="SCHEDULED_JOB_RUN" if triggered_by == "schedule" else "JOB_RUN_MANUAL",
        entity_type="scheduled_job",
        entity_id=job_name,
        user=user,
        details={"status": status_value, "triggered_by": triggered_by, "job_type": job_type, "error": error_value},
    )
    db.commit()
    return {"job_name": job_name, "status": status_value, "duration_ms": duration_ms}
