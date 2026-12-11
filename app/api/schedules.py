"""Scheduled background job management endpoints (Super Admin & Project Manager write, HR read-only)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.user import User
from app.schemas.system import ScheduledJobCreate, ScheduledJobOut, ScheduledJobUpdate
from app.services import scheduler_service
from app.services.challenge_service import record_repeatable_event

router = APIRouter(tags=["Scheduled Jobs"])


@router.get("/schedules", response_model=list[ScheduledJobOut])
def list_scheduled_jobs(
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
) -> list[ScheduledJobOut]:
    """List all background job schedules (read-only for HR)."""
    jobs = scheduler_service.list_jobs(db)
    return [ScheduledJobOut.model_validate(job) for job in jobs]


@router.post("/schedules", response_model=ScheduledJobOut, status_code=status.HTTP_201_CREATED)
def create_scheduled_job(
    payload: ScheduledJobCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
) -> ScheduledJobOut:
    """Create a new background job schedule (Super Admin / Project Manager only)."""
    if scheduler_service.get_job(db, payload.name) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Scheduled job already exists.")
    job = scheduler_service.create_job(
        db,
        name=payload.name,
        job_type=payload.job_type,
        schedule_cron=payload.schedule_cron,
        run_day_of_month=payload.run_day_of_month,
        enabled=payload.enabled,
        user=current_user,
    )
    db.commit()
    return ScheduledJobOut.model_validate(job)


@router.put("/schedules/{name}", response_model=ScheduledJobOut)
def update_scheduled_job(
    name: str,
    payload: ScheduledJobUpdate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
) -> ScheduledJobOut:
    """Update a scheduled job (cron, day-of-month, enabled)."""
    job = scheduler_service.get_job(db, name)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled job not found.")
    scheduler_service.update_job(
        db,
        job=job,
        schedule_cron=payload.schedule_cron,
        run_day_of_month=payload.run_day_of_month,
        enabled=payload.enabled,
        user=current_user,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "scheduler")
    return ScheduledJobOut.model_validate(job)


@router.delete("/schedules/{name}")
def delete_scheduled_job(
    name: str,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
) -> dict:
    """Delete a scheduled job."""
    deleted = scheduler_service.delete_job(db, name=name, user=current_user)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled job not found.")
    return {"message": f"Scheduled job {name} deleted."}


@router.post("/schedules/{name}/run")
def run_scheduled_job(
    name: str,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
) -> dict:
    """Trigger a scheduled job manually (Super Admin / Project Manager only)."""
    job = scheduler_service.get_job(db, name)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled job not found.")
    result = scheduler_service.run_job(
        db,
        job_name=job.name,
        job_type=job.job_type,
        triggered_by="manual",
        user=current_user,
        handler=scheduler_service.get_job_handler(job.job_type),
    )
    return result
