"""Employee task and delivery tracking endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, ensure_project_access, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.models.employee import Employee
from app.models.operations import DeliveryRecord, EmployeeTaskHistory
from app.models.organization import Project
from app.models.task import Task
from app.models.user import User
from app.schemas.task import TaskCreate, TaskOut, TaskUpdate, TaskVerifyRequest
from app.services.challenge_service import record_event, record_for_employee
from app.services.notification_service import notify

router = APIRouter(prefix="/tasks", tags=["Tasks & Delivery"])


def _task_to_out(t: Task, emp: Employee | None) -> TaskOut:
    return TaskOut(
        id=t.id,
        task_code=t.task_code,
        title=t.title,
        description=t.description,
        employee_id=t.employee_id,
        employee_name=emp.full_name if emp else None,
        employee_code=emp.employee_code if emp else None,
        department=emp.department if emp else None,
        project_name=t.project_name,
        sprint_name=t.sprint_name,
        priority=t.priority,
        status=t.status,
        due_date=t.due_date,
        completed_at=t.completed_at,
        estimated_hours=t.estimated_hours,
        actual_hours=t.actual_hours,
        is_on_time=t.is_on_time,
        verification_status=t.verification_status,
        verification_notes=t.verification_notes,
        assigned_by=t.assigned_by,
        verified_by=t.verified_by,
        verified_at=t.verified_at,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def _next_task_code(db: Session) -> str:
    last = db.query(Task).order_by(Task.id.desc()).first()
    next_num = (last.id + 101) if last else 101
    candidate = f"TP-{next_num}"
    while db.query(Task).filter(Task.task_code == candidate).first():
        next_num += 1
        candidate = f"TP-{next_num}"
    return candidate


@router.get("", response_model=list[TaskOut])
def list_tasks(
    employee_id: int | None = None,
    project_name: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Task)
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        q = q.filter(Task.employee_id.in_(allowed)) if allowed else q.filter(Task.employee_id == -1)
    if employee_id:
        q = q.filter(Task.employee_id == employee_id)

    if project_name:
        q = q.filter(Task.project_name.ilike(f"%{project_name.strip()}%"))
    if status_filter:
        q = q.filter(Task.status == status_filter)
    if priority:
        q = q.filter(Task.priority == priority)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(or_(Task.title.ilike(like), Task.task_code.ilike(like), Task.project_name.ilike(like)))

    emps = {e.id: e for e in db.query(Employee).all()}
    rows = q.order_by(Task.due_date.asc().nullslast(), Task.id.desc()).all()
    return [_task_to_out(t, emps.get(t.employee_id)) for t in rows]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, payload.employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned employee not found.")
    ensure_employee_access(db, current_user, emp.id)

    code = payload.task_code.strip() if payload.task_code else _next_task_code(db)
    if db.query(Task).filter(Task.task_code == code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task code already exists.")

    completed_at = None
    is_on_time = None
    if payload.status == "completed":
        completed_at = datetime.now(timezone.utc)
        if payload.due_date:
            is_on_time = completed_at.date() <= payload.due_date

    proj = db.query(Project).filter(Project.name == payload.project_name.strip()).first()
    if proj:
        ensure_project_access(db, current_user, proj.id)
    elif current_user.role == "project_manager":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tasks can only be created for your assigned projects.")
    task = Task(
        task_code=code,
        title=payload.title.strip(),
        description=payload.description,
        employee_id=emp.id,
        project_id=proj.id if proj else None,
        project_name=payload.project_name.strip(),
        sprint_name=payload.sprint_name.strip() if payload.sprint_name else None,
        priority=payload.priority,
        status=payload.status,
        due_date=payload.due_date,
        completed_at=completed_at,
        estimated_hours=payload.estimated_hours,
        actual_hours=payload.actual_hours,
        is_on_time=is_on_time,
        assigned_by=current_user.id,
    )
    db.add(task)
    db.flush()
    db.add(
        EmployeeTaskHistory(
            task_id=task.id,
            employee_id=emp.id,
            changed_by=current_user.id,
            previous_status=None,
            new_status=task.status,
            hours_logged=task.actual_hours,
            comment="Task created",
        )
    )
    log_audit(
        db,
        action="CREATE_TASK",
        entity_type="task",
        entity_id=task.id,
        user=current_user,
        details={"task_code": task.task_code, "employee_id": emp.id},
        request=request,
    )
    if emp.user_id:
        notify(
            db,
            emp.user_id,
            "New task assigned",
            f"{task.title} ({task.task_code}) is assigned to you.",
            category="task",
            link_view="tasks",
            employee_id=emp.id,
        )
    db.commit()
    db.refresh(task)
    return _task_to_out(task, emp)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    ensure_employee_access(db, current_user, task.employee_id)
    if current_user.role in ("super_admin", "project_manager"):
        data = payload.model_dump(exclude_unset=True)
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions to modify tasks.")

    if "employee_id" in data and data["employee_id"] is not None:
        if not db.get(Employee, data["employee_id"]):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target employee not found.")
        ensure_employee_access(db, current_user, data["employee_id"])
    if "project_name" in data and data["project_name"]:
        new_proj = db.query(Project).filter(Project.name == str(data["project_name"]).strip()).first()
        if new_proj:
            ensure_project_access(db, current_user, new_proj.id)
        elif current_user.role == "project_manager":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tasks can only be moved to your assigned projects.")

    prev_status = task.status
    for k, v in data.items():
        setattr(task, k, v)

    if data.get("status") == "completed":
        if not task.completed_at:
            task.completed_at = datetime.now(timezone.utc)
        if task.due_date:
            task.is_on_time = task.completed_at.date() <= task.due_date
        else:
            task.is_on_time = True
        # Only one delivery record per completion transition, never per PATCH.
        if prev_status != "completed":
            delay_days = max(0, (task.completed_at.date() - task.due_date).days) if task.due_date else 0
            existing_delivery = (
                db.query(DeliveryRecord).filter(DeliveryRecord.task_id == task.id).order_by(DeliveryRecord.id.desc()).first()
            )
            delivery_values = dict(
                employee_id=task.employee_id,
                project_id=task.project_id,
                delivery_date=task.completed_at.date(),
                planned_date=task.due_date,
                status="on_time" if task.is_on_time else "delayed",
                delay_days=delay_days,
                notes="Completed via task update",
            )
            if existing_delivery:
                for key, value in delivery_values.items():
                    setattr(existing_delivery, key, value)
            else:
                db.add(DeliveryRecord(task_id=task.id, **delivery_values))
    elif "status" in data and data["status"] != "completed":
        task.completed_at = None
        task.is_on_time = None
        # Reverting a completion removes the derived delivery record.
        db.query(DeliveryRecord).filter(DeliveryRecord.task_id == task.id).delete(synchronize_session=False)

    if prev_status != task.status or "actual_hours" in data:
        db.add(
            EmployeeTaskHistory(
                task_id=task.id,
                employee_id=task.employee_id,
                changed_by=current_user.id,
                previous_status=prev_status,
                new_status=task.status,
                hours_logged=task.actual_hours,
                comment="Task updated",
            )
        )

    log_audit(
        db,
        action="UPDATE_TASK",
        entity_type="task",
        entity_id=task.id,
        user=current_user,
        details={"updated_fields": list(data.keys()), "status": task.status},
        request=request,
    )
    db.commit()
    db.refresh(task)
    if prev_status != "completed" and task.status == "completed":
        record_for_employee(db, task.employee_id, "task_completed", "task", task.id)
    emp = db.get(Employee, task.employee_id)
    return _task_to_out(task, emp)


@router.post("/{task_id}/verify", response_model=TaskOut)
def verify_task(
    task_id: int,
    payload: TaskVerifyRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    ensure_employee_access(db, current_user, task.employee_id)

    prev_status = task.status
    task.verification_status = payload.verification_status
    task.verification_notes = payload.verification_notes
    task.verified_by = current_user.id
    task.verified_at = datetime.now(timezone.utc)
    if payload.verification_status == "needs_rework" and task.status == "completed":
        task.status = "in_progress"

    db.add(
        EmployeeTaskHistory(
            task_id=task.id,
            employee_id=task.employee_id,
            changed_by=current_user.id,
            previous_status=prev_status,
            new_status=task.status,
            hours_logged=task.actual_hours,
            comment=f"PMO verification: {payload.verification_status}",
        )
    )
    if payload.verification_status in ("approved", "needs_rework") and prev_status == "completed":
        today_d = datetime.now(timezone.utc).date()
        delay_days = max(0, (today_d - task.due_date).days) if task.due_date else 0
        delivery_values = dict(
            employee_id=task.employee_id,
            project_id=task.project_id,
            delivery_date=today_d,
            planned_date=task.due_date,
            status="rework" if payload.verification_status == "needs_rework" else ("on_time" if delay_days == 0 else "delayed"),
            delay_days=delay_days,
            quality_score=100.0 if payload.verification_status == "approved" else 60.0,
            verified_by=current_user.id,
            notes=payload.verification_notes,
        )
        # Upsert: verifying twice must not double the delivery counts.
        existing_delivery = (
            db.query(DeliveryRecord).filter(DeliveryRecord.task_id == task.id).order_by(DeliveryRecord.id.desc()).first()
        )
        if existing_delivery:
            for key, value in delivery_values.items():
                setattr(existing_delivery, key, value)
        else:
            db.add(DeliveryRecord(task_id=task.id, **delivery_values))

    log_audit(
        db,
        action="VERIFY_TASK",
        entity_type="task",
        entity_id=task.id,
        user=current_user,
        details={"verification_status": payload.verification_status},
        request=request,
    )
    db.commit()
    db.refresh(task)
    record_event(db, current_user, "task_verified", "task", task.id)
    emp = db.get(Employee, task.employee_id)
    return _task_to_out(task, emp)


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    ensure_employee_access(db, current_user, task.employee_id)
    code = task.task_code
    db.delete(task)
    log_audit(db, action="DELETE_TASK", entity_type="task", entity_id=task_id, user=current_user, details={"task_code": code}, request=request)
    db.commit()
    return {"message": "Task deleted."}


@router.get("/{task_id}/history")
def get_task_history(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    ensure_employee_access(db, current_user, task.employee_id)
    return (
        db.query(EmployeeTaskHistory)
        .filter(EmployeeTaskHistory.task_id == task_id)
        .order_by(EmployeeTaskHistory.created_at.desc(), EmployeeTaskHistory.id.desc())
        .all()
    )
