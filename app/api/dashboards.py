"""Dashboard API endpoints for Overview, HR, PMO, and Employee 360 views."""

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.scoping import ensure_employee_access, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.models.user import User
from app.services.dashboard_service import (
    get_employee_360_dashboard,
    get_hr_dashboard,
    get_overview_dashboard,
    get_pmo_dashboard,
    get_team_analytics,
)

router = APIRouter(prefix="/dashboards", tags=["Dashboards"])


@router.get("/overview")
def overview_dashboard(
    target_date: date | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    use_date = target_date or date.today()
    return get_overview_dashboard(db, use_date, scoped_employee_ids(db, current_user))


@router.get("/hr")
def hr_dashboard(
    target_date: date | None = None,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    return get_hr_dashboard(db, target_date or date.today())


@router.get("/pmo")
def pmo_dashboard(
    target_date: date | None = None,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    return get_pmo_dashboard(db, target_date or date.today(), scoped_employee_ids(db, current_user))


@router.get("/employee/{employee_id}")
def employee_360_dashboard(
    employee_id: int,
    period_month: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_employee_access(db, current_user, employee_id)

    use_month = period_month or date.today().strftime("%Y-%m")
    data = get_employee_360_dashboard(db, employee_id, use_month)
    if not data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return data


@router.get("/team-analytics")
def team_analytics_dashboard(
    period_month: str | None = None,
    department: str | None = None,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    use_month = period_month or date.today().strftime("%Y-%m")
    return get_team_analytics(db, use_month, department, scoped_employee_ids(db, current_user))
