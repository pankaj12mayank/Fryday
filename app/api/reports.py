"""Reports preview, employee monthly dossiers, role-enforced access, and multi-format export endpoints."""

from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, scoped_employee_ids
from app.core.security import get_current_user
from app.models.user import User
from app.services.report_service import (
    build_employee_monthly_dossier,
    build_report_dataset,
    export_csv,
    export_employee_dossier_pdf,
    export_employee_dossier_xlsx,
    export_management_summary_pdf,
    export_pdf,
    export_xlsx,
)

router = APIRouter(prefix="/reports", tags=["Reports & Export"])

ReportType = Literal["daily", "monthly", "hr_monthly", "pmo_monthly", "management_summary", "attendance", "tasks"]

_ROLE_ALLOWED_REPORTS: dict[str, set[str]] = {
    "super_admin": {"daily", "monthly", "hr_monthly", "pmo_monthly", "management_summary", "attendance", "tasks"},
    "project_manager": {"daily", "monthly", "pmo_monthly", "tasks"},
    "hr": {"daily", "monthly", "hr_monthly", "attendance"},
}


def _enforce_report_access(current_user: User, report_type: str) -> None:
    allowed = _ROLE_ALLOWED_REPORTS.get(current_user.role, set())
    if report_type not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role}' is not authorized to access '{report_type}' reports.",
        )


def _scope_employee(current_user: User, db: Session, requested_emp_id: int | None) -> int | None:
    if requested_emp_id is not None:
        ensure_employee_access(db, current_user, requested_emp_id)
    return requested_emp_id


@router.get("/dossier")
def get_employee_monthly_dossier(
    employee_id: int,
    period_month: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_emp_id = _scope_employee(current_user, db, employee_id)
    if scoped_emp_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    use_month = period_month or date.today().strftime("%Y-%m")
    dossier = build_employee_monthly_dossier(db, scoped_emp_id, use_month)
    if not dossier:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return dossier


@router.get("/dossier/export")
def export_employee_monthly_dossier(
    request: Request,
    employee_id: int,
    period_month: str | None = None,
    format: Literal["pdf", "xlsx"] = "pdf",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scoped_emp_id = _scope_employee(current_user, db, employee_id)
    if scoped_emp_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    use_month = period_month or date.today().strftime("%Y-%m")
    dossier = build_employee_monthly_dossier(db, scoped_emp_id, use_month)
    if not dossier:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    log_audit(
        db,
        action="EXPORT_EMPLOYEE_DOSSIER",
        entity_type="report",
        entity_id=scoped_emp_id,
        user=current_user,
        details={"period_month": use_month, "format": format},
        request=request,
    )
    db.commit()

    code = dossier["employee_details"]["employee_code"]
    fname = f"fryday_employee_{code}_{use_month}.{format}"
    if format == "pdf":
        return Response(
            content=export_employee_dossier_pdf(dossier),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    return Response(
        content=export_employee_dossier_xlsx(dossier),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/preview")
def preview_report(
    report_type: ReportType,
    target_date: date | None = None,
    period_month: str | None = None,
    department: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _enforce_report_access(current_user, report_type)
    scoped_emp_id = _scope_employee(current_user, db, employee_id)

    title, headers, rows = build_report_dataset(
        db,
        report_type=report_type,
        target_date=target_date,
        period_month=period_month,
        department=department,
        employee_id=scoped_emp_id,
        employee_ids=scoped_employee_ids(db, current_user),
    )
    return {"title": title, "headers": headers, "rows": rows, "total_rows": len(rows)}


@router.get("/export")
def export_report(
    request: Request,
    report_type: ReportType,
    format: Literal["xlsx", "csv", "pdf"] = "xlsx",
    target_date: date | None = None,
    period_month: str | None = None,
    department: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _enforce_report_access(current_user, report_type)
    scoped_emp_id = _scope_employee(current_user, db, employee_id)
    use_month = period_month or date.today().strftime("%Y-%m")
    allowed_employee_ids = scoped_employee_ids(db, current_user)

    if report_type == "management_summary" and format == "pdf":
        content = export_management_summary_pdf(db, use_month, department, allowed_employee_ids)
        log_audit(db, action="EXPORT_REPORT", entity_type="report", user=current_user, details={"report_type": report_type, "format": format}, request=request)
        db.commit()
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="fryday_management_summary_{use_month}.pdf"'},
        )

    title, headers, rows = build_report_dataset(
        db,
        report_type=report_type,
        target_date=target_date,
        period_month=period_month,
        department=department,
        employee_id=scoped_emp_id,
        employee_ids=allowed_employee_ids,
    )

    log_audit(
        db,
        action="EXPORT_REPORT",
        entity_type="report",
        user=current_user,
        details={"report_type": report_type, "format": format, "rows": len(rows)},
        request=request,
    )
    db.commit()

    base_name = f"fryday_{report_type}_{(period_month or (target_date.isoformat() if target_date else date.today().isoformat()))}"

    if format == "csv":
        return Response(
            content=export_csv(headers, rows),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
        )
    if format == "pdf":
        return Response(
            content=export_pdf(title, headers, rows),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
        )
    return Response(
        content=export_xlsx(title, headers, rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{base_name}.xlsx"'},
    )
