"""REST APIs for HR/PMO Criteria, Leave Records, Blockers, Delivery Records, Performance Evidence, and Notifications."""

from datetime import date, datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, ensure_project_access, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.models.employee import Employee
from app.models.operations import (
    Blocker,
    DeliveryRecord,
    HrPerformanceCriterion,
    LeaveRecord,
    Notification,
    PerformanceEvidence,
    PmoPerformanceCriterion,
)
from app.models.user import User
from app.services.challenge_service import record_event

router = APIRouter(tags=["Criteria, Leaves, Blockers, Deliveries, Evidence & Notifications"])


def _apply_employee_scope(query, employee_column, db: Session, user: User):
    """Restrict an employee-linked query to the caller's project scope."""
    allowed = scoped_employee_ids(db, user)
    if allowed is None:
        return query
    if not allowed:
        return query.filter(employee_column == -1)
    return query.filter(employee_column.in_(allowed))


class CriterionCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    weight_pct: float = Field(ge=0, le=100)
    max_score: float = Field(default=100.0, gt=0, le=100)


class LeaveCreate(BaseModel):
    employee_id: int
    leave_type: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date
    days_count: float = Field(default=1.0, gt=0)
    status: Literal["pending", "approved", "rejected", "cancelled"] = "approved"
    reason: str | None = None


class BlockerCreate(BaseModel):
    employee_id: int | None = None
    project_id: int | None = None
    task_id: int | None = None
    reported_date: date
    title: str = Field(min_length=2, max_length=255)
    description: str | None = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"


class BlockerResolve(BaseModel):
    status: Literal["open", "in_progress", "resolved", "escalated"]
    resolution_notes: str | None = None


# ---- HR & PMO Performance Criteria ----
@router.get("/criteria/hr")
def list_hr_criteria(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(HrPerformanceCriterion).order_by(HrPerformanceCriterion.id.asc()).all()


@router.post("/criteria/hr", status_code=status.HTTP_201_CREATED)
def create_hr_criterion(
    payload: CriterionCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    if db.query(HrPerformanceCriterion).filter(HrPerformanceCriterion.code == code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="HR criterion code already exists.")
    item = HrPerformanceCriterion(code=code, name=payload.name.strip(), description=payload.description, weight_pct=payload.weight_pct, max_score=payload.max_score)
    db.add(item)
    db.flush()
    log_audit(db, action="CREATE_HR_CRITERION", entity_type="hr_criterion", entity_id=item.id, user=current_user, details={"code": code}, request=request)
    db.commit()
    db.refresh(item)
    return item


@router.get("/criteria/pmo")
def list_pmo_criteria(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(PmoPerformanceCriterion).order_by(PmoPerformanceCriterion.id.asc()).all()


@router.post("/criteria/pmo", status_code=status.HTTP_201_CREATED)
def create_pmo_criterion(
    payload: CriterionCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    if db.query(PmoPerformanceCriterion).filter(PmoPerformanceCriterion.code == code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="PMO criterion code already exists.")
    item = PmoPerformanceCriterion(code=code, name=payload.name.strip(), description=payload.description, weight_pct=payload.weight_pct, max_score=payload.max_score)
    db.add(item)
    db.flush()
    log_audit(db, action="CREATE_PMO_CRITERION", entity_type="pmo_criterion", entity_id=item.id, user=current_user, details={"code": code}, request=request)
    db.commit()
    db.refresh(item)
    return item


# ---- Leave Records ----
@router.get("/leaves")
def list_leaves(
    employee_id: int | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _apply_employee_scope(db.query(LeaveRecord), LeaveRecord.employee_id, db, current_user)
    if employee_id:
        q = q.filter(LeaveRecord.employee_id == employee_id)
    if status_filter:
        q = q.filter(LeaveRecord.status == status_filter)
    return q.order_by(LeaveRecord.start_date.desc()).all()


@router.post("/leaves", status_code=status.HTTP_201_CREATED)
def create_leave_record(
    payload: LeaveCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date cannot precede start_date.")
    if not db.get(Employee, payload.employee_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    rec = LeaveRecord(
        employee_id=payload.employee_id,
        leave_type=payload.leave_type.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        days_count=payload.days_count,
        status=payload.status,
        reason=payload.reason,
        approved_by=current_user.id if payload.status == "approved" else None,
        approved_at=datetime.now(timezone.utc) if payload.status == "approved" else None,
    )
    db.add(rec)
    db.flush()
    log_audit(db, action="CREATE_LEAVE_RECORD", entity_type="leave_record", entity_id=rec.id, user=current_user, details={"employee_id": payload.employee_id, "leave_type": payload.leave_type}, request=request)
    db.commit()
    db.refresh(rec)
    return rec


# ---- Blockers ----
@router.get("/blockers")
def list_blockers(
    status_filter: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _apply_employee_scope(db.query(Blocker), Blocker.employee_id, db, current_user)
    if employee_id:
        q = q.filter(Blocker.employee_id == employee_id)
    if status_filter:
        q = q.filter(Blocker.status == status_filter)
    return q.order_by(Blocker.reported_date.desc(), Blocker.id.desc()).all()


@router.post("/blockers", status_code=status.HTTP_201_CREATED)
def create_blocker(
    payload: BlockerCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    emp_id = payload.employee_id
    if emp_id is not None:
        ensure_employee_access(db, current_user, emp_id)
    if payload.project_id is not None:
        ensure_project_access(db, current_user, payload.project_id)
    blk = Blocker(
        employee_id=emp_id,
        project_id=payload.project_id,
        task_id=payload.task_id,
        source_type="manual",
        reported_date=payload.reported_date,
        title=payload.title.strip(),
        description=payload.description,
        severity=payload.severity,
        owner_id=current_user.id,
    )
    db.add(blk)
    db.flush()
    log_audit(db, action="CREATE_BLOCKER", entity_type="blocker", entity_id=blk.id, user=current_user, details={"title": blk.title, "severity": blk.severity}, request=request)
    db.commit()
    db.refresh(blk)
    return blk


@router.patch("/blockers/{blocker_id}")
def update_blocker_status(
    blocker_id: int,
    payload: BlockerResolve,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    blk = db.get(Blocker, blocker_id)
    if not blk:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blocker not found.")
    if blk.employee_id is not None:
        ensure_employee_access(db, current_user, blk.employee_id)
    if blk.project_id is not None:
        ensure_project_access(db, current_user, blk.project_id)
    prev_status = blk.status
    blk.status = payload.status
    blk.resolution_notes = payload.resolution_notes
    if payload.status == "resolved":
        blk.resolved_by = current_user.id
        blk.resolved_at = datetime.now(timezone.utc)
    log_audit(db, action="UPDATE_BLOCKER", entity_type="blocker", entity_id=blk.id, user=current_user, details={"status": blk.status}, request=request)
    db.commit()
    db.refresh(blk)
    if payload.status == "resolved" and prev_status != "resolved":
        record_event(db, current_user, "blocker_resolved", "blocker", blk.id)
    return blk


# ---- Delivery Records & Performance Evidence ----
@router.get("/deliveries")
def list_deliveries(
    employee_id: int | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _apply_employee_scope(db.query(DeliveryRecord), DeliveryRecord.employee_id, db, current_user)
    if employee_id:
        q = q.filter(DeliveryRecord.employee_id == employee_id)
    if status_filter:
        q = q.filter(DeliveryRecord.status == status_filter)
    return q.order_by(DeliveryRecord.delivery_date.desc(), DeliveryRecord.id.desc()).all()


@router.get("/evidence")
def list_performance_evidence(
    employee_id: int | None = None,
    period_month: str | None = None,
    domain: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _apply_employee_scope(db.query(PerformanceEvidence), PerformanceEvidence.employee_id, db, current_user)
    if employee_id:
        q = q.filter(PerformanceEvidence.employee_id == employee_id)
    if period_month:
        q = q.filter(PerformanceEvidence.period_month == period_month)
    if domain:
        q = q.filter(PerformanceEvidence.domain == domain)
    return q.order_by(PerformanceEvidence.evidence_date.desc(), PerformanceEvidence.id.desc()).limit(250).all()


# ---- Notifications ----
@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        q = q.filter(Notification.is_read.is_(False))
    return q.order_by(Notification.created_at.desc()).limit(50).all()


@router.patch("/notifications/{notif_id}/read")
def mark_notification_read(
    notif_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = db.get(Notification, notif_id)
    if not notif or notif.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.is_read = True
    notif.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": notif.id, "is_read": True}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).update(
        {"is_read": True, "read_at": now}, synchronize_session=False
    )
    db.commit()
    return {"message": "All notifications marked as read."}
