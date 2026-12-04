"""Centralised project-scope helpers for project_manager data isolation.

Only the ``project_manager`` role is project-scoped. ``super_admin`` and ``hr``
receive ``None`` from the scope helpers, which callers treat as "no project
filter".  An explicit empty set means the PM owns no projects and therefore has
access to no project-linked records.

The ``employee`` role is self-service only: it receives the set holding just its
own linked employee profile, so it can never reach directory or management data
of anybody else.
"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.organization import (
    EmployeeProjectAssignment,
    Project,
    ProjectManagerAssignment,
)
from app.models.user import User


def is_project_manager(user: User) -> bool:
    return user.role == "project_manager"


def is_employee(user: User) -> bool:
    return user.role == "employee"


def scoped_project_ids(db: Session, user: User) -> set[int] | None:
    """Return project IDs visible to ``user``; ``None`` means unrestricted."""
    if is_project_manager(user):
        owned = {
            pid
            for (pid,) in db.query(Project.id).filter(Project.pmo_owner_id == user.id).all()
        }
        assigned = {
            pid
            for (pid,) in (
                db.query(ProjectManagerAssignment.project_id)
                .filter(
                    ProjectManagerAssignment.user_id == user.id,
                    ProjectManagerAssignment.is_active.is_(True),
                )
                .all()
            )
        }
        return owned | assigned
    return None


def scoped_project_names(db: Session, user: User) -> set[str] | None:
    project_ids = scoped_project_ids(db, user)
    if project_ids is None:
        return None
    if not project_ids:
        return set()
    return {
        name
        for (name,) in db.query(Project.name).filter(Project.id.in_(project_ids)).all()
        if name
    }


def scoped_employee_ids(db: Session, user: User) -> set[int] | None:
    """Return employee IDs visible to ``user``; ``None`` means unrestricted.

    ``employee`` accounts are self-service only and therefore resolve to their
    own linked employee profile.  ``super_admin``/``hr`` keep unrestricted access.
    """
    if is_employee(user):
        emp = db.query(Employee).filter(Employee.user_id == user.id).first()
        return {emp.id} if emp else set()
    project_ids = scoped_project_ids(db, user)
    if project_ids is None:
        return None
    if not project_ids:
        return set()
    return {
        eid
        for (eid,) in (
            db.query(EmployeeProjectAssignment.employee_id)
            .filter(
                EmployeeProjectAssignment.project_id.in_(project_ids),
                EmployeeProjectAssignment.is_active.is_(True),
            )
            .all()
        )
    }


def ensure_employee_access(db: Session, user: User, employee_id: int) -> None:
    allowed = scoped_employee_ids(db, user)
    if allowed is not None and employee_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Employee is outside your assigned projects.",
        )


def ensure_project_access(db: Session, user: User, project_id: int) -> None:
    allowed = scoped_project_ids(db, user)
    if allowed is not None and project_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Project is outside your assigned projects.",
        )


def filter_employee_query(query, db: Session, user: User):
    """Apply PM project scope to an ``Employee`` query."""
    allowed = scoped_employee_ids(db, user)
    if allowed is None:
        return query
    if not allowed:
        return query.filter(Employee.id == -1)
    return query.filter(Employee.id.in_(allowed))
