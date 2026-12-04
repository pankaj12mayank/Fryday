"""REST APIs for Departments, Designations, Projects, and Employee Project Assignments."""

from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_project_access, scoped_project_ids
from app.core.security import get_current_user, require_roles
from app.models.employee import Employee
from app.models.organization import (
    Department,
    Designation,
    EmployeeProjectAssignment,
    Project,
    ProjectManagerAssignment,
)
from app.models.user import User

router = APIRouter(tags=["Organization & Projects"])


class DepartmentCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    head_employee_id: int | None = None


class DesignationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    level: str | None = Field(default=None, max_length=48)
    department_id: int | None = None
    description: str | None = None


class ProjectCreate(BaseModel):
    project_code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    client_name: str | None = None
    pmo_owner_id: int | None = None
    status: Literal["active", "on_hold", "completed", "archived"] = "active"
    start_date: date | None = None
    target_end_date: date | None = None
    description: str | None = None


class AssignmentCreate(BaseModel):
    employee_id: int
    project_id: int | None = None
    role_in_project: str = Field(default="Contributor", max_length=100)
    allocation_pct: float = Field(default=100.0, ge=1, le=100)
    start_date: date | None = None
    end_date: date | None = None


class ProjectManagerAssignmentCreate(BaseModel):
    user_id: int


# ---- Departments ----
@router.get("/departments")
def list_departments_master(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Department).order_by(Department.name.asc()).all()


@router.post("/departments", status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    if db.query(Department).filter((Department.code == payload.code.strip()) | (Department.name == payload.name.strip())).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department code or name already exists.")
    dept = Department(
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        description=payload.description,
        head_employee_id=payload.head_employee_id,
    )
    db.add(dept)
    db.flush()
    log_audit(db, action="CREATE_DEPARTMENT", entity_type="department", entity_id=dept.id, user=current_user, details={"name": dept.name}, request=request)
    db.commit()
    db.refresh(dept)
    return dept


# ---- Designations ----
@router.get("/designations")
def list_designations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Designation).order_by(Designation.title.asc()).all()


@router.post("/designations", status_code=status.HTTP_201_CREATED)
def create_designation(
    payload: DesignationCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    if db.query(Designation).filter(Designation.title == payload.title.strip()).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Designation already exists.")
    des = Designation(
        title=payload.title.strip(),
        level=payload.level,
        department_id=payload.department_id,
        description=payload.description,
    )
    db.add(des)
    db.flush()
    log_audit(db, action="CREATE_DESIGNATION", entity_type="designation", entity_id=des.id, user=current_user, details={"title": des.title}, request=request)
    db.commit()
    db.refresh(des)
    return des


# ---- Projects & Assignments ----
@router.get("/projects")
def list_projects(
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Project)
    allowed = scoped_project_ids(db, current_user)
    if allowed is not None:
        q = q.filter(Project.id.in_(allowed)) if allowed else q.filter(Project.id == -1)
    if status_filter:
        q = q.filter(Project.status == status_filter)
    return q.order_by(Project.created_at.desc()).all()


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    if db.query(Project).filter((Project.project_code == payload.project_code.strip()) | (Project.name == payload.name.strip())).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project code or name already exists.")
    proj = Project(
        project_code=payload.project_code.strip().upper(),
        name=payload.name.strip(),
        client_name=payload.client_name,
        pmo_owner_id=payload.pmo_owner_id or current_user.id,
        status=payload.status,
        start_date=payload.start_date,
        target_end_date=payload.target_end_date,
        description=payload.description,
    )
    db.add(proj)
    db.flush()
    log_audit(db, action="CREATE_PROJECT", entity_type="project", entity_id=proj.id, user=current_user, details={"project_code": proj.project_code}, request=request)
    db.commit()
    db.refresh(proj)
    return proj


@router.get("/project-assignments")
def list_project_assignments(
    project_id: int | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(EmployeeProjectAssignment)
    allowed = scoped_project_ids(db, current_user)
    if allowed is not None:
        q = q.filter(EmployeeProjectAssignment.project_id.in_(allowed)) if allowed else q.filter(EmployeeProjectAssignment.id == -1)
    if project_id:
        q = q.filter(EmployeeProjectAssignment.project_id == project_id)
    if employee_id:
        q = q.filter(EmployeeProjectAssignment.employee_id == employee_id)
    emps = {e.id: e for e in db.query(Employee).all()}
    projs = {p.id: p for p in db.query(Project).all()}
    return [
        {
            "id": a.id,
            "employee_id": a.employee_id,
            "employee_name": emps[a.employee_id].full_name if a.employee_id in emps else None,
            "project_id": a.project_id,
            "project_name": projs[a.project_id].name if a.project_id in projs else None,
            "role_in_project": a.role_in_project,
            "allocation_pct": a.allocation_pct,
            "is_active": a.is_active,
            "start_date": a.start_date,
            "end_date": a.end_date,
        }
        for a in q.order_by(EmployeeProjectAssignment.id.desc()).all()
    ]


@router.post("/projects/{project_id}/assignments", status_code=status.HTTP_201_CREATED)
def assign_employee_to_project(
    project_id: int,
    payload: AssignmentCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    proj = db.get(Project, project_id)
    emp = db.get(Employee, payload.employee_id)
    if not proj or not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project or employee not found.")
    ensure_project_access(db, current_user, proj.id)
    existing = db.query(EmployeeProjectAssignment).filter(
        EmployeeProjectAssignment.employee_id == emp.id,
        EmployeeProjectAssignment.project_id == proj.id,
    ).first()
    if existing:
        existing.role_in_project = payload.role_in_project
        existing.allocation_pct = payload.allocation_pct
        existing.is_active = True
        asg = existing
    else:
        asg = EmployeeProjectAssignment(
            employee_id=emp.id,
            project_id=proj.id,
            role_in_project=payload.role_in_project,
            allocation_pct=payload.allocation_pct,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        db.add(asg)
    db.flush()
    log_audit(db, action="ASSIGN_PROJECT_MEMBER", entity_type="project_assignment", entity_id=asg.id, user=current_user, details={"project_id": proj.id, "employee_id": emp.id}, request=request)
    db.commit()
    db.refresh(asg)
    return asg


@router.get("/projects/{project_id}/managers")
def list_project_managers(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    ensure_project_access(db, current_user, proj.id)
    rows = (
        db.query(ProjectManagerAssignment)
        .filter(ProjectManagerAssignment.project_id == proj.id, ProjectManagerAssignment.is_active.is_(True))
        .all()
    )
    return rows


@router.post("/projects/{project_id}/managers", status_code=status.HTTP_201_CREATED)
def assign_project_manager(
    project_id: int,
    payload: ProjectManagerAssignmentCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    ensure_project_access(db, current_user, proj.id)
    user = db.get(User, payload.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.role != "project_manager":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only project_manager users can be assigned to projects.")
    existing = db.query(ProjectManagerAssignment).filter(
        ProjectManagerAssignment.project_id == proj.id,
        ProjectManagerAssignment.user_id == user.id,
    ).first()
    if existing:
        existing.is_active = True
        row = existing
    else:
        row = ProjectManagerAssignment(project_id=proj.id, user_id=user.id)
        db.add(row)
    db.flush()
    log_audit(db, action="ASSIGN_PROJECT_MANAGER", entity_type="project_manager_assignment", entity_id=row.id, user=current_user, details={"project_id": proj.id, "user_id": user.id}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/projects/{project_id}/managers/{user_id}")
def remove_project_manager(
    project_id: int,
    user_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    ensure_project_access(db, current_user, proj.id)
    row = db.query(ProjectManagerAssignment).filter(
        ProjectManagerAssignment.project_id == proj.id,
        ProjectManagerAssignment.user_id == user_id,
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project manager assignment not found.")
    row.is_active = False
    log_audit(db, action="REMOVE_PROJECT_MANAGER", entity_type="project_manager_assignment", entity_id=row.id, user=current_user, details={"project_id": proj.id, "user_id": user_id}, request=request)
    db.commit()
    return {"message": "Project manager assignment removed."}
