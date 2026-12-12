"""Employee master directory endpoints."""

from io import BytesIO
from typing import cast
import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, filter_employee_query, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.core.upload_security import read_upload_limited, validate_uploaded_file
from app.models.employee import Employee
from app.models.user import User
from app.schemas.employee import EmployeeCreate, EmployeeOut, EmployeeUpdate

router = APIRouter(prefix="/employees", tags=["Employees"])


@router.get("", response_model=list[EmployeeOut])
def list_employees(
    response: Response,
    search: str | None = None,
    department: str | None = None,
    status_filter: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Employee)
    q = filter_employee_query(q, db, current_user)
    if department:
        q = q.filter(Employee.department == department)
    if status_filter:
        q = q.filter(Employee.status == status_filter)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Employee.full_name.ilike(like),
                Employee.employee_code.ilike(like),
                Employee.email.ilike(like),
                Employee.designation.ilike(like),
                Employee.team_name.ilike(like),
            )
        )
    response.headers["X-Total-Count"] = str(q.count())
    q = q.order_by(Employee.employee_code.asc())
    if limit is not None:
        q = q.offset(offset).limit(limit)
    return q.all()


@router.get("/departments", response_model=list[str])
def list_departments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Employee.department).distinct().order_by(Employee.department.asc())
    scoped = scoped_employee_ids(db, current_user)
    if scoped is not None:
        query = query.filter(Employee.id.in_(scoped)) if scoped else query.filter(Employee.id == -1)
    rows = query.all()
    return [r[0] for r in rows if r[0]]


@router.get("/template/download")
def download_employee_template(current_user: User = Depends(require_roles("super_admin", "hr"))):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Employees"
    headers = [
        "Employee Code",
        "Full Name",
        "Email",
        "Department",
        "Designation",
        "Team Name",
        "Employment Type",
        "Joining Date",
        "Status",
        "Aliases",
    ]
    ws.append(headers)
    fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    font = Font(color="FFFFFF", bold=True)
    for i in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=i)
        c.fill = fill
        c.font = font
        ws.column_dimensions[get_column_letter(i)].width = 20
    buf = BytesIO()
    wb.save(buf)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="fryday_employee_template.xlsx"'},
    )


@router.post("/import")
async def import_employees_excel(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    raw = await read_upload_limited(file)
    try:
        validate_uploaded_file(raw, file.filename, (".xlsx", ".xls"))
    except HTTPException as exc:
        log_audit(
            db,
            action="UPLOAD_VALIDATION_FAILED",
            entity_type="employee_import",
            user=current_user,
            details={"filename": file.filename, "reason": exc.detail},
            request=request,
        )
        db.commit()
        raise
    try:
        df = pd.read_excel(BytesIO(raw), engine="openpyxl")
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid Excel file: {exc}") from exc

    if df.empty:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded Excel workbook has no rows.")

    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    required = {"employee_code", "full_name", "email", "department", "designation"}
    missing = required - set(df.columns)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing required columns: {', '.join(sorted(missing))}",
        )

    created_count = 0
    updated_count = 0
    errors: list[dict] = []

    for idx, row in df.iterrows():
        code = str(row["employee_code"]).strip() if pd.notna(row["employee_code"]) else ""
        name = str(row["full_name"]).strip() if pd.notna(row["full_name"]) else ""
        email = str(row["email"]).strip().lower() if pd.notna(row["email"]) else ""
        dept = str(row["department"]).strip() if pd.notna(row["department"]) else ""
        desig = str(row["designation"]).strip() if pd.notna(row["designation"]) else ""

        if not (code and name and email and dept and desig):
            errors.append({"row": int(cast(int, idx)) + 2, "error": "Missing required value."})
            continue

        team = str(row["team_name"]).strip() if "team_name" in df.columns and pd.notna(row["team_name"]) else None
        emp_type = str(row["employment_type"]).strip() if "employment_type" in df.columns and pd.notna(row["employment_type"]) else "full_time"
        emp_status = str(row["status"]).strip().lower() if "status" in df.columns and pd.notna(row["status"]) else "active"
        if emp_status not in ("active", "inactive", "on_leave"):
            emp_status = "active"

        joining_date = None
        if "joining_date" in df.columns and pd.notna(row["joining_date"]):
            try:
                joining_date = pd.to_datetime(row["joining_date"]).date()
            except Exception:
                joining_date = None

        aliases = []
        if "aliases" in df.columns and pd.notna(row["aliases"]):
            aliases = [a.strip() for a in str(row["aliases"]).split(",") if a.strip()]

        existing = db.query(Employee).filter(or_(Employee.employee_code == code, Employee.email == email)).first()
        if existing:
            existing.full_name = name
            existing.department = dept
            existing.designation = desig
            existing.team_name = team
            existing.employment_type = emp_type
            existing.status = emp_status
            if joining_date:
                existing.joining_date = joining_date
            if aliases:
                existing.aliases = list({*(existing.aliases or []), *aliases})
            updated_count += 1
        else:
            db.add(
                Employee(
                    employee_code=code,
                    full_name=name,
                    email=email,
                    department=dept,
                    designation=desig,
                    team_name=team,
                    employment_type=emp_type,
                    joining_date=joining_date,
                    status=emp_status,
                    aliases=aliases,
                )
            )
            created_count += 1

    log_audit(
        db,
        action="IMPORT_EMPLOYEES",
        entity_type="employee",
        user=current_user,
        details={"filename": file.filename, "created": created_count, "updated": updated_count, "errors": len(errors)},
        request=request,
    )
    db.commit()
    return {"created": created_count, "updated": updated_count, "errors": errors}


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    code = payload.employee_code.strip()
    email = payload.email.lower().strip()
    if db.query(Employee).filter(Employee.employee_code == code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee code already exists.")
    if db.query(Employee).filter(Employee.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee email already exists.")

    emp = Employee(
        employee_code=code,
        full_name=payload.full_name.strip(),
        email=email,
        department=payload.department.strip(),
        designation=payload.designation.strip(),
        team_name=payload.team_name.strip() if payload.team_name else None,
        employment_type=payload.employment_type,
        joining_date=payload.joining_date,
        status=payload.status,
        aliases=[a.strip() for a in payload.aliases if a.strip()],
        user_id=payload.user_id,
        reporting_manager_id=payload.reporting_manager_id,
        hr_owner_id=payload.hr_owner_id,
        pmo_owner_id=payload.pmo_owner_id,
    )
    db.add(emp)
    db.flush()
    log_audit(
        db,
        action="CREATE_EMPLOYEE",
        entity_type="employee",
        entity_id=emp.id,
        user=current_user,
        details={"employee_code": emp.employee_code, "full_name": emp.full_name},
        request=request,
    )
    db.commit()
    db.refresh(emp)
    return emp


@router.get("/{employee_id}", response_model=EmployeeOut)
def get_employee(
    employee_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    ensure_employee_access(db, current_user, emp.id)
    return emp


@router.patch("/{employee_id}", response_model=EmployeeOut)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    data = payload.model_dump(exclude_unset=True)
    if "employee_code" in data and data["employee_code"]:
        dup = db.query(Employee).filter(Employee.employee_code == data["employee_code"].strip(), Employee.id != employee_id).first()
        if dup:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee code already exists.")
    if "email" in data and data["email"]:
        data["email"] = data["email"].lower().strip()
        dup = db.query(Employee).filter(Employee.email == data["email"], Employee.id != employee_id).first()
        if dup:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee email already exists.")
    if "aliases" in data and data["aliases"] is not None:
        data["aliases"] = [a.strip() for a in data["aliases"] if a.strip()]

    for k, v in data.items():
        setattr(emp, k, v)

    log_audit(
        db,
        action="UPDATE_EMPLOYEE",
        entity_type="employee",
        entity_id=emp.id,
        user=current_user,
        details={"updated_fields": list(data.keys())},
        request=request,
    )
    db.commit()
    db.refresh(emp)
    return emp


@router.delete("/{employee_id}")
def delete_employee(
    employee_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    code = emp.employee_code
    db.delete(emp)
    log_audit(
        db,
        action="DELETE_EMPLOYEE",
        entity_type="employee",
        entity_id=employee_id,
        user=current_user,
        details={"employee_code": code},
        request=request,
    )
    db.commit()
    return {"message": "Employee deleted."}
