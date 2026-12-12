"""Global workspace search across employees, projects, tasks and users.

Results are role-scoped with the same helpers the rest of the API uses, so a
search can never reveal a record the caller could not open directly.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.scoping import filter_employee_query, scoped_employee_ids, scoped_project_ids
from app.core.security import get_current_user
from app.models.employee import Employee
from app.models.organization import Project
from app.models.task import Task
from app.models.user import User

router = APIRouter(tags=["Search"])


def _pattern(term: str) -> str:
    return f"%{term}%"


@router.get("/search")
def global_search(
    q: str = Query(min_length=2, max_length=80),
    limit: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    term = q.strip()
    pattern = _pattern(term)
    results: dict = {"query": term, "employees": [], "projects": [], "tasks": [], "users": []}

    employee_query = filter_employee_query(db.query(Employee), db, current_user).filter(
        or_(
            Employee.full_name.ilike(pattern),
            Employee.employee_code.ilike(pattern),
            Employee.email.ilike(pattern),
            Employee.department.ilike(pattern),
        )
    )
    results["employees"] = [
        {
            "id": emp.id,
            "label": emp.full_name,
            "sub": f"{emp.employee_code} · {emp.department}",
            "view": "employees",
        }
        for emp in employee_query.order_by(Employee.full_name.asc()).limit(limit).all()
    ]

    project_ids = scoped_project_ids(db, current_user)
    project_query = db.query(Project)
    if project_ids is not None:
        project_query = (
            project_query.filter(Project.id.in_(project_ids)) if project_ids else project_query.filter(Project.id == -1)
        )
    project_query = project_query.filter(
        or_(
            Project.name.ilike(pattern),
            Project.project_code.ilike(pattern),
            Project.client_name.ilike(pattern),
        )
    )
    results["projects"] = [
        {
            "id": project.id,
            "label": project.name,
            "sub": f"{project.project_code} · {project.status}",
            "view": "employees",
        }
        for project in project_query.order_by(Project.name.asc()).limit(limit).all()
    ]

    allowed_employees = scoped_employee_ids(db, current_user)
    task_query = db.query(Task)
    if allowed_employees is not None:
        task_query = (
            task_query.filter(Task.employee_id.in_(allowed_employees))
            if allowed_employees
            else task_query.filter(Task.id == -1)
        )
    task_query = task_query.filter(
        or_(Task.title.ilike(pattern), Task.task_code.ilike(pattern), Task.project_name.ilike(pattern))
    )
    results["tasks"] = [
        {
            "id": task.id,
            "label": task.title,
            "sub": f"{task.task_code} · {task.status}",
            "view": "tasks",
        }
        for task in task_query.order_by(Task.created_at.desc()).limit(limit).all()
    ]

    if current_user.role in ("super_admin", "project_manager", "hr"):
        user_query = db.query(User).filter(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
        results["users"] = [
            {
                "id": user.id,
                "label": user.full_name,
                "sub": f"{user.email} · {user.role}",
                "view": "users" if current_user.role in ("super_admin", "project_manager") else "employees",
            }
            for user in user_query.order_by(User.full_name.asc()).limit(limit).all()
        ]

    return results
