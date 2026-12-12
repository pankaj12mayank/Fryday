"""File uploads (Scrum PDF/Excel + OCR, HRMS Excel + Mapping), Bulk EOD (Text/TXT/CSV), Previews & Safe Commits."""

from datetime import date, datetime, time, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, ensure_project_access, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.core.upload_security import read_upload_limited, validate_uploaded_file
from app.models.employee import Employee
from app.models.evaluation import DailyPerformanceRecord, HrEvaluation, MonthlyEvaluation, PmoEvaluation
from app.models.operations import Blocker, LeaveRecord, Notification
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry, UploadBatch
from app.models.user import User
from app.schemas.uploads import (
    BulkEodSubmitRequest,
    EodCommitRequest,
    EodReviewRequest,
    EodSubmissionOut,
    HrmsAttendanceOut,
    HrmsCommitRequest,
    ResolveUnmatchedRequest,
    ScrumCommitRequest,
    ScrumEntryOut,
    SingleEodSubmitRequest,
    UploadBatchOut,
)
from app.services.challenge_service import record_eod_events, record_event, record_for_employee_rows
from app.services.eod_parser import parse_bulk_eod_csv, parse_bulk_eod_text
from app.services.hrms_parser import generate_hrms_template_xlsx, parse_hrms_excel_detailed
from app.services.matching_service import EmployeeMatcher, resolve_unmatched_record
from app.services.scrum_parser import parse_scrum_pdf, parse_scrum_spreadsheet
from app.services.settings_service import get_int_setting, get_settings_map

router = APIRouter(prefix="/uploads", tags=["Uploads & Data Ingestion"])


def _emp_lookup(db: Session) -> dict[int, Employee]:
    return {e.id: e for e in db.query(Employee).all()}


def _scope_employee_query(query, employee_column, db: Session, user: User):
    """Apply a PM project scope to an employee-linked ingestion query."""
    allowed = scoped_employee_ids(db, user)
    if allowed is None:
        return query
    if not allowed:
        return query.filter(employee_column == -1)
    return query.filter(employee_column.in_(allowed))


def _ensure_row_scope(db: Session, user: User, employee: Employee | None, project_name: str | None) -> None:
    """Block a PM from committing ingestion rows for employees outside their projects."""
    if employee is not None:
        ensure_employee_access(db, user, employee.id)
    if project_name and user.role == "project_manager":
        from app.models.organization import Project

        project = db.query(Project).filter(Project.name == project_name).first()
        if project:
            ensure_project_access(db, user, project.id)


def _notify_roles(
    db: Session,
    roles: tuple[str, ...],
    *,
    category: str,
    title: str,
    message: str,
    link_view: str,
    employee_id: int | None = None,
) -> None:
    targets = db.query(User).filter(User.role.in_(roles), User.is_active.is_(True)).all()
    for u in targets:
        db.add(
            Notification(
                user_id=u.id,
                employee_id=employee_id,
                category=category,
                title=title[:200],
                message=message,
                link_view=link_view,
            )
        )


def _find_duplicate_batch(db: Session, batch_type: str, report_date: date, file_hash: str) -> UploadBatch | None:
    return (
        db.query(UploadBatch)
        .filter(
            UploadBatch.batch_type == batch_type,
            UploadBatch.report_date == report_date,
            UploadBatch.file_hash == file_hash,
        )
        .first()
    )


def _check_duplicate_batch(db: Session, batch_type: str, report_date: date, file_hash: str) -> None:
    dup = _find_duplicate_batch(db, batch_type, report_date, file_hash)
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate import prevented: identical {batch_type} payload already processed in batch #{dup.id} for {report_date.isoformat()}.",
        )


def _batch_employee_ids(db: Session, batch: UploadBatch) -> set[int]:
    ids: set[int] = set()
    if batch.batch_type == "scrum_pdf":
        rows = db.query(ScrumEntry.employee_id).filter(ScrumEntry.batch_id == batch.id).all()
    elif batch.batch_type == "hrms_excel":
        rows = db.query(HrmsAttendanceRecord.employee_id).filter(HrmsAttendanceRecord.batch_id == batch.id).all()
    else:
        rows = db.query(EodSubmission.employee_id).filter(EodSubmission.batch_id == batch.id).all()
    for (employee_id,) in rows:
        if employee_id:
            ids.add(employee_id)
    return ids


def _batch_lock_state(db: Session, batch: UploadBatch) -> tuple[bool, str | None]:
    """Return (is_locked, reason). Batches become immutable once any review/sign-off references them."""
    employee_ids = _batch_employee_ids(db, batch)
    period_month = batch.report_date.strftime("%Y-%m")

    if employee_ids:
        approved_hr = (
            db.query(HrEvaluation.id)
            .filter(
                HrEvaluation.employee_id.in_(employee_ids),
                HrEvaluation.period_month == period_month,
                HrEvaluation.approval_status == "approved",
            )
            .first()
        )
        if approved_hr:
            return True, f"HR evaluation for {period_month} is already signed off."

        approved_pmo = (
            db.query(PmoEvaluation.id)
            .filter(
                PmoEvaluation.employee_id.in_(employee_ids),
                PmoEvaluation.period_month == period_month,
                PmoEvaluation.approval_status == "approved",
            )
            .first()
        )
        if approved_pmo:
            return True, f"PMO evaluation for {period_month} is already signed off."

        approved_daily = (
            db.query(DailyPerformanceRecord.id)
            .filter(
                DailyPerformanceRecord.employee_id.in_(employee_ids),
                DailyPerformanceRecord.record_date == batch.report_date,
                or_(
                    DailyPerformanceRecord.hr_approval_status == "approved",
                    DailyPerformanceRecord.pmo_approval_status == "approved",
                ),
            )
            .first()
        )
        if approved_daily:
            return True, f"Daily review for {batch.report_date.isoformat()} is already approved."

        finalized_monthly = (
            db.query(MonthlyEvaluation.id)
            .filter(
                MonthlyEvaluation.employee_id.in_(employee_ids),
                MonthlyEvaluation.period_month == period_month,
                or_(
                    MonthlyEvaluation.management_approval_status == "approved",
                    MonthlyEvaluation.status == "finalized",
                ),
            )
            .first()
        )
        if finalized_monthly:
            return True, f"Monthly evaluation for {period_month} is finalized."

    if batch.batch_type == "bulk_eod":
        verified = (
            db.query(EodSubmission.id)
            .filter(EodSubmission.batch_id == batch.id, EodSubmission.review_status == "verified")
            .first()
        )
        if verified:
            return True, "One or more EOD records from this batch are already verified."

    return False, None


def _row_overwrite_lock(db: Session, employee_id: int, record_date: date) -> str | None:
    """Reason why an existing row for this employee/date must not be overwritten."""
    approved_daily = (
        db.query(DailyPerformanceRecord.id)
        .filter(
            DailyPerformanceRecord.employee_id == employee_id,
            DailyPerformanceRecord.record_date == record_date,
            or_(
                DailyPerformanceRecord.hr_approval_status == "approved",
                DailyPerformanceRecord.pmo_approval_status == "approved",
            ),
        )
        .first()
    )
    if approved_daily:
        return f"Daily review for {record_date.isoformat()} is already approved."
    finalized_monthly = (
        db.query(MonthlyEvaluation.id)
        .filter(
            MonthlyEvaluation.employee_id == employee_id,
            MonthlyEvaluation.period_month == record_date.strftime("%Y-%m"),
            or_(
                MonthlyEvaluation.management_approval_status == "approved",
                MonthlyEvaluation.status == "finalized",
            ),
        )
        .first()
    )
    if finalized_monthly:
        return f"Monthly evaluation for {record_date.strftime('%Y-%m')} is finalized."
    return None


def _batch_to_out(db: Session, batch: UploadBatch) -> UploadBatchOut:
    locked, reason = _batch_lock_state(db, batch)
    out = UploadBatchOut.model_validate(batch)
    return out.model_copy(update={"is_locked": locked, "lock_reason": reason, "deletable": not locked})


def _save_uploaded_file(raw_bytes: bytes, prefix: str, ext: str) -> tuple[str, str]:
    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB limit.",
        )
    digest = hashlib.sha256(raw_bytes).hexdigest()
    filename = f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}{ext}"
    dest = Path(settings.UPLOAD_DIR) / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw_bytes)
    return str(dest), digest


def _save_alias_if_requested(emp: Employee | None, raw_label: str | None) -> None:
    if not emp or not raw_label:
        return
    clean = raw_label.strip()
    existing = [str(a).strip() for a in (emp.aliases or [])]
    if clean and clean.lower() != emp.full_name.lower() and all(a.lower() != clean.lower() for a in existing):
        emp.aliases = [*existing, clean]


def _parse_time_str(val: str | None) -> time | None:
    if not val:
        return None
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(val.strip(), fmt).time()
        except ValueError:
            continue
    return None


@router.get("/hrms-template")
def download_hrms_template(current_user: User = Depends(require_roles("super_admin", "hr"))):
    data = generate_hrms_template_xlsx()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="fryday_hrms_attendance_template.xlsx"'},
    )


# ==================== SCRUM PDF / EXCEL PREVIEW & COMMIT ====================


@router.post("/scrum/preview")
async def preview_scrum_upload(
    request: Request,
    report_date: date = Form(...),
    period_type: str = Form("daily"),
    column_mapping: str | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    raw_bytes = await read_upload_limited(file)
    try:
        safe_name, ext = validate_uploaded_file(raw_bytes, file.filename, (".pdf", ".xlsx", ".xls", ".csv"))
    except HTTPException as exc:
        log_audit(db, action="UPLOAD_VALIDATION_FAILED", entity_type="scrum_upload", user=current_user, details={"filename": file.filename, "reason": exc.detail}, request=request)
        db.commit()
        raise
    fname = safe_name.lower()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    dup_batch = _find_duplicate_batch(db, "scrum_pdf", report_date, digest)

    headers: list[str] = []
    applied_map: dict[str, str] = {}
    errors: list[dict] = []

    if ext == ".pdf":
        try:
            parsed_items = parse_scrum_pdf(raw_bytes)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse Scrum PDF: {exc}") from exc
    else:
        col_map_dict = json.loads(column_mapping) if column_mapping else None
        try:
            parsed_items, headers, applied_map, errors = parse_scrum_spreadsheet(raw_bytes, filename=fname, column_mapping=col_map_dict)
        except Exception as exc:  # noqa: BLE001 - e.g. legacy .xls that openpyxl cannot read
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse spreadsheet: {exc}") from exc

    matcher = EmployeeMatcher(db)
    preview_rows: list[dict] = []
    for idx, item in enumerate(parsed_items, start=1):
        emp, match_status, conf, candidates = matcher.match_detailed(
            code=item.raw_employee_code, name=item.raw_employee_name
        )
        is_dup_rec = False
        if emp:
            is_dup_rec = (
                db.query(ScrumEntry)
                .filter(ScrumEntry.employee_id == emp.id, ScrumEntry.entry_date == report_date)
                .first()
                is not None
            )
        preview_rows.append({
            "row_index": idx,
            "include": not is_dup_rec,
            "employee_id": emp.id if emp else None,
            "matched_employee_name": emp.full_name if emp else None,
            "matched_employee_code": emp.employee_code if emp else None,
            "raw_employee_name": item.raw_employee_name,
            "raw_employee_code": item.raw_employee_code,
            "project_name": item.project_name,
            "assigned_tasks": item.assigned_tasks,
            "completed_tasks": item.completed_tasks,
            "pending_tasks": item.pending_tasks,
            "delivery_date": item.delivery_date.isoformat() if item.delivery_date else None,
            "task_status": item.task_status,
            "blockers": item.blockers,
            "has_blocker": item.has_blocker,
            "attendance_flag": item.attendance_flag,
            "extraction_confidence": item.extraction_confidence,
            "extraction_method": item.extraction_method,
            "needs_review": item.needs_review or match_status != "matched",
            "raw_text": item.raw_text,
            "match_status": match_status,
            "match_confidence": conf,
            "candidates": candidates,
            "is_duplicate_record": is_dup_rec,
        })

    min_conf = min((r["extraction_confidence"] for r in preview_rows), default=0.0)
    return {
        "original_filename": file.filename,
        "report_date": report_date.isoformat(),
        "period_type": period_type,
        "file_hash": digest,
        "is_duplicate_batch": dup_batch is not None,
        "existing_batch_id": dup_batch.id if dup_batch else None,
        "available_headers": headers,
        "column_mapping": applied_map,
        "extraction_method": preview_rows[0]["extraction_method"] if preview_rows else "none",
        "min_confidence": min_conf,
        "needs_review": any(r["needs_review"] for r in preview_rows),
        "rows": preview_rows,
        "errors": errors,
    }


@router.post("/scrum/commit", response_model=UploadBatchOut)
def commit_scrum_upload(
    payload: ScrumCommitRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    if not payload.overwrite_existing:
        _check_duplicate_batch(db, "scrum_pdf", payload.report_date, payload.file_hash)

    batch = UploadBatch(
        batch_type="scrum_pdf",
        report_date=payload.report_date,
        original_filename=payload.original_filename,
        file_hash=payload.file_hash,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    blocker_count = 0
    saved_count = 0
    included_count = 0
    preserved_count = 0
    row_errors: list[dict] = []

    for idx, row in enumerate(payload.rows, start=1):
        if not row.include:
            continue
        included_count += 1
        try:
            with db.begin_nested():
                emp = db.get(Employee, row.employee_id) if row.employee_id else None
                _ensure_row_scope(db, current_user, emp, row.project_name)
                match_status = row.match_status
                if emp and row.save_alias:
                    _save_alias_if_requested(emp, row.raw_employee_name)
                if emp and match_status != "matched":
                    match_status = "manual_matched"

                if emp:
                    existing = db.query(ScrumEntry).filter(
                        ScrumEntry.employee_id == emp.id,
                        ScrumEntry.entry_date == payload.report_date,
                    ).first()
                    if existing and not payload.overwrite_existing:
                        preserved_count += 1
                        row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": "Historical Scrum record exists (overwrite not confirmed)."})
                        continue
                    if existing and payload.overwrite_existing:
                        lock_reason = _row_overwrite_lock(db, emp.id, payload.report_date)
                        if lock_reason:
                            preserved_count += 1
                            row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": lock_reason})
                            continue
                        existing.batch_id = batch.id
                        existing.period_type = payload.period_type
                        existing.project_name = row.project_name
                        existing.assigned_tasks = row.assigned_tasks
                        existing.yesterday_work = row.completed_tasks
                        existing.today_plan = row.assigned_tasks or row.pending_tasks
                        existing.completed_tasks = row.completed_tasks
                        existing.pending_tasks = row.pending_tasks
                        existing.delivery_date = row.delivery_date
                        existing.task_status = row.task_status
                        existing.blockers = row.blockers
                        existing.has_blocker = row.has_blocker
                        existing.attendance_flag = row.attendance_flag
                        existing.extraction_confidence = row.extraction_confidence
                        existing.extraction_method = row.extraction_method
                        existing.needs_review = row.needs_review
                        existing.raw_text = row.raw_text or existing.raw_text
                        matched_count += 1
                        saved_count += 1
                        continue
                    matched_count += 1

                entry = ScrumEntry(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    entry_date=payload.report_date,
                    period_type=payload.period_type,
                    raw_employee_name=row.raw_employee_name,
                    raw_employee_code=row.raw_employee_code,
                    project_name=row.project_name,
                    assigned_tasks=row.assigned_tasks,
                    yesterday_work=row.completed_tasks,
                    today_plan=row.assigned_tasks or row.pending_tasks,
                    completed_tasks=row.completed_tasks,
                    pending_tasks=row.pending_tasks,
                    delivery_date=row.delivery_date,
                    task_status=row.task_status,
                    blockers=row.blockers,
                    has_blocker=row.has_blocker,
                    attendance_flag=row.attendance_flag,
                    extraction_confidence=row.extraction_confidence,
                    extraction_method=row.extraction_method,
                    needs_review=row.needs_review,
                    raw_text=row.raw_text or row.raw_employee_name,
                    match_status=match_status if emp else "unmatched",
                    match_confidence=1.0 if emp else row.match_confidence,
                )
                db.add(entry)
                db.flush()
                saved_count += 1
                if row.has_blocker and row.blockers:
                    blocker_count += 1
                    db.add(
                        Blocker(
                            employee_id=emp.id if emp else None,
                            source_type="scrum",
                            source_record_id=entry.id,
                            reported_date=payload.report_date,
                            title=f"Scrum Blocker – {emp.full_name if emp else row.raw_employee_name}",
                            description=row.blockers,
                            severity="medium",
                            owner_id=current_user.id,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": str(exc)})

    if included_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Select at least one Scrum row before committing this upload.",
        )
    if saved_count == 0 and preserved_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No Scrum rows were saved. Check the selected rows and duplicate/overwrite settings.",
        )

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"blockers_detected": blocker_count, "period_type": payload.period_type, "overwrite_existing": payload.overwrite_existing, "preserved_existing": preserved_count}

    if blocker_count > 0:
        _notify_roles(
            db,
            ("super_admin", "project_manager"),
            category="blocker",
            title=f"{blocker_count} Scrum blocker(s) reported ({payload.report_date.isoformat()})",
            message=f"Committed from {payload.original_filename}.",
            link_view="pmo_dashboard",
        )
    if unmatched > 0:
        _notify_roles(
            db,
            ("super_admin", "project_manager"),
            category="unmatched",
            title=f"{unmatched} unmatched Scrum entry(s) need mapping",
            message=f"Batch #{batch.id} has unmatched records.",
            link_view="scrum_upload",
        )

    log_audit(
        db,
        action="COMMIT_SCRUM_UPLOAD",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"filename": payload.original_filename, "total": saved_count, "matched": matched_count, "overwrite": payload.overwrite_existing},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    scrum_rows = db.query(ScrumEntry).filter(ScrumEntry.batch_id == batch.id).all()
    record_for_employee_rows(db, scrum_rows, "scrum_submitted", "scrum_entry", "entry_date")
    return batch


@router.post("/scrum-pdf", response_model=UploadBatchOut)
async def upload_scrum_pdf(
    request: Request,
    report_date: date = Form(...),
    period_type: str = Form("daily"),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    raw_bytes = await read_upload_limited(file)
    try:
        safe_name, _ = validate_uploaded_file(raw_bytes, file.filename, (".pdf",))
    except HTTPException as exc:
        log_audit(db, action="UPLOAD_VALIDATION_FAILED", entity_type="scrum_pdf", user=current_user, details={"filename": file.filename, "reason": exc.detail}, request=request)
        db.commit()
        raise
    stored_path, digest = _save_uploaded_file(raw_bytes, "scrum", ".pdf")
    _check_duplicate_batch(db, "scrum_pdf", report_date, digest)

    try:
        parsed_items = parse_scrum_pdf(raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to read PDF with PyMuPDF: {exc}") from exc

    if not parsed_items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No Scrum entries could be parsed from the PDF.",
        )

    matcher = EmployeeMatcher(db)
    batch = UploadBatch(
        batch_type="scrum_pdf",
        report_date=report_date,
        original_filename=file.filename,
        stored_path=stored_path,
        file_hash=digest,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    blocker_count = 0
    saved_count = 0
    row_errors: list[dict] = []
    for idx, item in enumerate(parsed_items, start=1):
        try:
            with db.begin_nested():
                emp, match_status, conf = matcher.match(code=item.raw_employee_code, name=item.raw_employee_name)
                _ensure_row_scope(db, current_user, emp, item.project_name)
                if emp:
                    dup_entry = db.query(ScrumEntry).filter(
                        ScrumEntry.employee_id == emp.id,
                        ScrumEntry.entry_date == report_date,
                    ).first()
                    if dup_entry:
                        row_errors.append({"row": idx, "employee": item.raw_employee_name, "error": "Duplicate Scrum entry for employee on this date skipped."})
                        continue
                    matched_count += 1
                if item.has_blocker:
                    blocker_count += 1
                entry = ScrumEntry(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    entry_date=report_date,
                    period_type=period_type,
                    raw_employee_name=item.raw_employee_name,
                    raw_employee_code=item.raw_employee_code,
                    project_name=item.project_name,
                    assigned_tasks=item.assigned_tasks,
                    yesterday_work=item.yesterday_work,
                    today_plan=item.today_plan,
                    completed_tasks=item.completed_tasks,
                    pending_tasks=item.pending_tasks,
                    delivery_date=item.delivery_date,
                    task_status=item.task_status,
                    blockers=item.blockers,
                    has_blocker=item.has_blocker,
                    attendance_flag=item.attendance_flag,
                    extraction_confidence=item.extraction_confidence,
                    extraction_method=item.extraction_method,
                    needs_review=item.needs_review,
                    raw_text=item.raw_text,
                    match_status=match_status,
                    match_confidence=conf,
                )
                db.add(entry)
                db.flush()
                saved_count += 1
                if item.has_blocker and item.blockers:
                    db.add(
                        Blocker(
                            employee_id=emp.id if emp else None,
                            source_type="scrum",
                            source_record_id=entry.id,
                            reported_date=report_date,
                            title=f"Scrum Blocker – {emp.full_name if emp else item.raw_employee_name}",
                            description=item.blockers,
                            severity="medium",
                            owner_id=current_user.id,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": idx, "employee": item.raw_employee_name, "error": str(exc)})

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"blockers_detected": blocker_count, "skipped_or_invalid": len(row_errors)}

    log_audit(
        db,
        action="UPLOAD_SCRUM_PDF",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"filename": file.filename, "report_date": report_date.isoformat(), "total": saved_count, "matched": matched_count, "unmatched": unmatched},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    scrum_rows = db.query(ScrumEntry).filter(ScrumEntry.batch_id == batch.id).all()
    record_for_employee_rows(db, scrum_rows, "scrum_submitted", "scrum_entry", "entry_date")
    return batch


# ==================== HRMS EXCEL PREVIEW, COLUMN MAPPING & COMMIT ====================


@router.post("/hrms/preview")
async def preview_hrms_excel(
    request: Request,
    report_date: date = Form(...),
    column_mapping: str | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    raw_bytes = await read_upload_limited(file)
    try:
        safe_name, _ = validate_uploaded_file(raw_bytes, file.filename, (".xlsx", ".xls", ".csv"))
    except HTTPException as exc:
        log_audit(db, action="UPLOAD_VALIDATION_FAILED", entity_type="hrms_upload", user=current_user, details={"filename": file.filename, "reason": exc.detail}, request=request)
        db.commit()
        raise
    fname = safe_name.lower()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    dup_batch = _find_duplicate_batch(db, "hrms_excel", report_date, digest)

    settings_map = get_settings_map(db)
    std_checkin = str(settings_map.get("standard_checkin_time", "09:30"))
    grace_mins = get_int_setting(settings_map, "late_grace_minutes", 15)
    col_map_dict = json.loads(column_mapping) if column_mapping else None

    try:
        parsed_rows, headers, applied_map, errors = parse_hrms_excel_detailed(
            raw_bytes,
            default_date=report_date,
            standard_checkin_str=std_checkin,
            late_grace_minutes=grace_mins,
            column_mapping=col_map_dict,
            filename=fname,
        )
    except Exception as exc:  # noqa: BLE001 - e.g. legacy .xls that openpyxl cannot read
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse Excel workbook: {exc}") from exc

    matcher = EmployeeMatcher(db)
    seen_emp_dates: set[tuple[int, date]] = set()
    preview_rows: list[dict] = []
    for r in parsed_rows:
        emp, match_status, conf, candidates = matcher.match_detailed(
            code=r.raw_employee_code, email=r.raw_email, name=r.raw_employee_name
        )
        is_dup_rec = False
        if emp:
            key = (emp.id, r.attendance_date)
            if key in seen_emp_dates:
                is_dup_rec = True
            else:
                seen_emp_dates.add(key)
                is_dup_rec = (
                    db.query(HrmsAttendanceRecord)
                    .filter(
                        HrmsAttendanceRecord.employee_id == emp.id,
                        HrmsAttendanceRecord.attendance_date == r.attendance_date,
                    )
                    .first()
                    is not None
                )
        preview_rows.append({
            "row_number": r.row_number,
            "include": not is_dup_rec,
            "employee_id": emp.id if emp else None,
            "matched_employee_name": emp.full_name if emp else None,
            "matched_employee_code": emp.employee_code if emp else None,
            "attendance_date": r.attendance_date.isoformat(),
            "raw_employee_code": r.raw_employee_code,
            "raw_employee_name": r.raw_employee_name,
            "raw_email": r.raw_email,
            "status": r.status,
            "check_in": r.check_in.strftime("%H:%M") if r.check_in else None,
            "check_out": r.check_out.strftime("%H:%M") if r.check_out else None,
            "work_hours": r.work_hours,
            "late_minutes": r.late_minutes,
            "is_late": r.is_late,
            "leave_type": r.leave_type,
            "leave_status": r.leave_status,
            "leave_balance": r.leave_balance,
            "remarks": r.remarks,
            "match_status": match_status,
            "match_confidence": conf,
            "candidates": candidates,
            "is_duplicate_record": is_dup_rec,
        })

    return {
        "original_filename": file.filename,
        "report_date": report_date.isoformat(),
        "file_hash": digest,
        "is_duplicate_batch": dup_batch is not None,
        "existing_batch_id": dup_batch.id if dup_batch else None,
        "available_headers": headers,
        "column_mapping": applied_map,
        "rows": preview_rows,
        "errors": errors,
    }


@router.post("/hrms/commit", response_model=UploadBatchOut)
def commit_hrms_upload(
    payload: HrmsCommitRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    if not payload.overwrite_existing:
        _check_duplicate_batch(db, "hrms_excel", payload.report_date, payload.file_hash)

    batch = UploadBatch(
        batch_type="hrms_excel",
        report_date=payload.report_date,
        original_filename=payload.original_filename,
        file_hash=payload.file_hash,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    late_count = 0
    absent_count = 0
    saved_count = 0
    included_count = 0
    preserved_count = 0
    row_errors: list[dict] = []

    for idx, row in enumerate(payload.rows, start=1):
        if not row.include:
            continue
        included_count += 1
        try:
            with db.begin_nested():
                emp = db.get(Employee, row.employee_id) if row.employee_id else None
                _ensure_row_scope(db, current_user, emp, getattr(row, "project_name", None))
                match_status = row.match_status
                if emp and row.save_alias:
                    _save_alias_if_requested(emp, row.raw_employee_name)
                if emp and match_status != "matched":
                    match_status = "manual_matched"

                c_in = _parse_time_str(row.check_in)
                c_out = _parse_time_str(row.check_out)

                if emp:
                    existing = db.query(HrmsAttendanceRecord).filter(
                        HrmsAttendanceRecord.employee_id == emp.id,
                        HrmsAttendanceRecord.attendance_date == row.attendance_date,
                    ).first()
                    if existing and not payload.overwrite_existing:
                        preserved_count += 1
                        row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": f"Existing attendance for {row.attendance_date.isoformat()} preserved (overwrite not confirmed)."})
                        continue
                    if existing and payload.overwrite_existing:
                        lock_reason = _row_overwrite_lock(db, emp.id, row.attendance_date)
                        if lock_reason:
                            preserved_count += 1
                            row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": lock_reason})
                            continue
                        existing.batch_id = batch.id
                        existing.status = row.status
                        existing.check_in = c_in
                        existing.check_out = c_out
                        existing.work_hours = row.work_hours
                        existing.late_minutes = row.late_minutes
                        existing.is_late = row.is_late
                        existing.leave_type = row.leave_type
                        existing.leave_status = row.leave_status
                        existing.leave_balance = row.leave_balance
                        existing.remarks = row.remarks
                        matched_count += 1
                        saved_count += 1
                        if row.is_late:
                            late_count += 1
                        if row.status == "absent":
                            absent_count += 1
                        continue
                    matched_count += 1

                if row.is_late:
                    late_count += 1
                if row.status == "absent":
                    absent_count += 1

                rec = HrmsAttendanceRecord(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    attendance_date=row.attendance_date,
                    raw_employee_code=row.raw_employee_code,
                    raw_employee_name=row.raw_employee_name,
                    raw_email=row.raw_email,
                    status=row.status,
                    check_in=c_in,
                    check_out=c_out,
                    work_hours=row.work_hours,
                    late_minutes=row.late_minutes,
                    is_late=row.is_late,
                    leave_type=row.leave_type,
                    leave_status=row.leave_status,
                    leave_balance=row.leave_balance,
                    remarks=row.remarks,
                    match_status=match_status if emp else "unmatched",
                    match_confidence=1.0 if emp else row.match_confidence,
                )
                db.add(rec)
                db.flush()
                saved_count += 1

                if emp and row.status == "on_leave":
                    db.add(
                        LeaveRecord(
                            employee_id=emp.id,
                            hrms_record_id=rec.id,
                            leave_type=row.leave_type or "HRMS Leave",
                            start_date=row.attendance_date,
                            end_date=row.attendance_date,
                            days_count=1.0,
                            status=row.leave_status or "approved",
                            reason=row.remarks,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": idx, "employee": row.raw_employee_name, "error": str(exc)})

    if included_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Select at least one HRMS row before committing this upload.",
        )
    if saved_count == 0 and preserved_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No HRMS rows were saved. Check the selected rows and duplicate/overwrite settings.",
        )

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"late_count": late_count, "absent_count": absent_count, "overwrite_existing": payload.overwrite_existing, "preserved_existing": preserved_count}

    log_audit(
        db,
        action="COMMIT_HRMS_EXCEL",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"filename": payload.original_filename, "total": saved_count, "matched": matched_count, "overwrite": payload.overwrite_existing},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    record_event(db, current_user, "hrms_uploaded", "upload_batch", batch.id)
    return batch


@router.post("/hrms-excel", response_model=UploadBatchOut)
async def upload_hrms_excel(
    request: Request,
    report_date: date = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    raw_bytes = await read_upload_limited(file)
    try:
        safe_name, ext = validate_uploaded_file(raw_bytes, file.filename, (".xlsx", ".xls"))
    except HTTPException as exc:
        log_audit(db, action="UPLOAD_VALIDATION_FAILED", entity_type="hrms_excel", user=current_user, details={"filename": file.filename, "reason": exc.detail}, request=request)
        db.commit()
        raise
    stored_path, digest = _save_uploaded_file(raw_bytes, "hrms", ext)
    _check_duplicate_batch(db, "hrms_excel", report_date, digest)

    settings_map = get_settings_map(db)
    std_checkin = str(settings_map.get("standard_checkin_time", "09:30"))
    grace_mins = get_int_setting(settings_map, "late_grace_minutes", 15)

    try:
        parsed_rows, _, _, errors = parse_hrms_excel_detailed(
            raw_bytes,
            default_date=report_date,
            standard_checkin_str=std_checkin,
            late_grace_minutes=grace_mins,
            filename=file.filename or "",
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse Excel workbook: {exc}") from exc

    if not parsed_rows:
        msg = errors[0]["error"] if errors else "No attendance rows found in Excel file."
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)

    matcher = EmployeeMatcher(db)
    batch = UploadBatch(
        batch_type="hrms_excel",
        report_date=report_date,
        original_filename=file.filename,
        stored_path=stored_path,
        file_hash=digest,
        error_details=errors,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    late_count = 0
    absent_count = 0
    saved_count = 0
    row_errors = list(errors)
    for row in parsed_rows:
        try:
            with db.begin_nested():
                emp, match_status, conf = matcher.match(
                    code=row.raw_employee_code,
                    email=row.raw_email,
                    name=row.raw_employee_name,
                )
                if emp:
                    dup_att = db.query(HrmsAttendanceRecord).filter(
                        HrmsAttendanceRecord.employee_id == emp.id,
                        HrmsAttendanceRecord.attendance_date == row.attendance_date,
                    ).first()
                    if dup_att:
                        row_errors.append({"row": row.row_number, "employee": row.raw_employee_name, "error": f"Duplicate attendance record for {row.attendance_date.isoformat()} skipped."})
                        continue
                    matched_count += 1
                if row.is_late:
                    late_count += 1
                if row.status == "absent":
                    absent_count += 1

                rec = HrmsAttendanceRecord(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    attendance_date=row.attendance_date,
                    raw_employee_code=row.raw_employee_code,
                    raw_employee_name=row.raw_employee_name,
                    raw_email=row.raw_email,
                    status=row.status,
                    check_in=row.check_in,
                    check_out=row.check_out,
                    work_hours=row.work_hours,
                    late_minutes=row.late_minutes,
                    is_late=row.is_late,
                    leave_type=row.leave_type,
                    leave_status=row.leave_status,
                    leave_balance=row.leave_balance,
                    remarks=row.remarks,
                    match_status=match_status,
                    match_confidence=conf,
                )
                db.add(rec)
                db.flush()
                saved_count += 1

                if emp and row.status == "on_leave":
                    db.add(
                        LeaveRecord(
                            employee_id=emp.id,
                            hrms_record_id=rec.id,
                            leave_type=row.leave_type or "HRMS Leave",
                            start_date=row.attendance_date,
                            end_date=row.attendance_date,
                            days_count=1.0,
                            status=row.leave_status or "approved",
                            reason=row.remarks,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": row.row_number, "employee": row.raw_employee_name, "error": str(exc)})

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"late_count": late_count, "absent_count": absent_count, "skipped_or_invalid": len(row_errors)}

    log_audit(
        db,
        action="UPLOAD_HRMS_EXCEL",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"filename": file.filename, "report_date": report_date.isoformat(), "total": saved_count, "matched": matched_count, "unmatched": unmatched},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    record_event(db, current_user, "hrms_uploaded", "upload_batch", batch.id)
    return batch


# ==================== BULK EOD (TEXT / TXT / CSV) PREVIEW & COMMIT ====================


@router.post("/eod-bulk/preview")
async def preview_bulk_eod(
    request: Request,
    eod_date: date = Form(...),
    raw_text: str | None = Form(None),
    file: UploadFile | None = File(None),
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    filename = f"bulk_eod_{eod_date.isoformat()}.txt"
    if file is not None and file.filename:
        raw_bytes = await read_upload_limited(file)
        try:
            safe_name, ext = validate_uploaded_file(raw_bytes, file.filename, (".txt", ".csv"))
        except HTTPException as exc:
            log_audit(db, action="UPLOAD_VALIDATION_FAILED", entity_type="bulk_eod", user=current_user, details={"filename": file.filename, "reason": exc.detail}, request=request)
            db.commit()
            raise
        filename = safe_name
        digest = hashlib.sha256(raw_bytes).hexdigest()
        if ext == ".csv":
            parsed_items = parse_bulk_eod_csv(raw_bytes)
        else:
            parsed_items = parse_bulk_eod_text(raw_bytes.decode("utf-8", errors="replace"))
    elif raw_text and raw_text.strip():
        clean_txt = raw_text.strip()
        digest = hashlib.sha256(clean_txt.encode("utf-8")).hexdigest()
        parsed_items = parse_bulk_eod_text(clean_txt)
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide EOD text or upload a .txt / .csv file.")

    if not parsed_items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not separate employee updates. Use 'Employee: Name', '--- Name ---', '@Name', or CSV format.",
        )

    dup_batch = _find_duplicate_batch(db, "bulk_eod", eod_date, digest)
    matcher = EmployeeMatcher(db)
    preview_rows: list[dict] = []

    for idx, item in enumerate(parsed_items, start=1):
        emp, match_status, conf, candidates = matcher.match_detailed(code=item.raw_code, name=item.raw_author)
        is_dup_rec = False
        if emp:
            is_dup_rec = (
                db.query(EodSubmission)
                .filter(EodSubmission.employee_id == emp.id, EodSubmission.eod_date == eod_date)
                .first()
                is not None
            )
        preview_rows.append({
            "row_index": idx,
            "include": True,
            "employee_id": emp.id if emp else None,
            "matched_employee_name": emp.full_name if emp else None,
            "matched_employee_code": emp.employee_code if emp else None,
            "raw_author": item.raw_author,
            "project_name": item.project_name,
            "completed_tasks": item.completed_tasks,
            "pending_tasks": item.pending_tasks,
            "next_day_commitments": item.next_day_commitments,
            "blockers": item.blockers,
            "hours_logged": item.hours_logged,
            "missing_information": item.missing_information,
            "raw_text": item.raw_text,
            "match_status": match_status,
            "match_confidence": conf,
            "candidates": candidates,
            "is_duplicate_record": is_dup_rec,
        })

    return {
        "eod_date": eod_date.isoformat(),
        "original_filename": filename,
        "file_hash": digest,
        "is_duplicate_batch": dup_batch is not None,
        "existing_batch_id": dup_batch.id if dup_batch else None,
        "rows": preview_rows,
    }


@router.post("/eod-bulk/commit", response_model=UploadBatchOut)
def commit_bulk_eod(
    payload: EodCommitRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    if not payload.overwrite_existing:
        _check_duplicate_batch(db, "bulk_eod", payload.eod_date, payload.file_hash)

    batch = UploadBatch(
        batch_type="bulk_eod",
        report_date=payload.eod_date,
        original_filename=payload.original_filename,
        file_hash=payload.file_hash,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    blocker_count = 0
    saved_count = 0
    included_count = 0
    preserved_count = 0
    row_errors: list[dict] = []

    for idx, row in enumerate(payload.rows, start=1):
        if not row.include:
            continue
        included_count += 1
        try:
            with db.begin_nested():
                emp = db.get(Employee, row.employee_id) if row.employee_id else None
                _ensure_row_scope(db, current_user, emp, row.project_name)
                match_status = row.match_status
                if emp and row.save_alias:
                    _save_alias_if_requested(emp, row.raw_author)
                if emp and match_status != "matched":
                    match_status = "manual_matched"

                missing = []
                if not (row.project_name and row.project_name.strip()):
                    missing.append("project")
                if not (row.completed_tasks and row.completed_tasks.strip()):
                    missing.append("completed_tasks")
                if not (row.pending_tasks and row.pending_tasks.strip()):
                    missing.append("pending_tasks")
                if not (row.next_day_commitments and row.next_day_commitments.strip()):
                    missing.append("next_day_commitments")

                if emp:
                    existing = db.query(EodSubmission).filter(
                        EodSubmission.employee_id == emp.id,
                        EodSubmission.eod_date == payload.eod_date,
                    ).first()
                    if existing and not payload.overwrite_existing:
                        preserved_count += 1
                        row_errors.append({"row": idx, "employee": row.raw_author, "error": "Existing EOD preserved (overwrite not confirmed)."})
                        continue
                    if existing and payload.overwrite_existing:
                        lock_reason = _row_overwrite_lock(db, emp.id, payload.eod_date)
                        if lock_reason:
                            preserved_count += 1
                            row_errors.append({"row": idx, "employee": row.raw_author, "error": lock_reason})
                            continue
                        existing.batch_id = batch.id
                        existing.project_name = row.project_name
                        existing.completed_tasks = row.completed_tasks
                        existing.pending_tasks = row.pending_tasks
                        existing.planned_next = row.next_day_commitments
                        existing.next_day_commitments = row.next_day_commitments
                        existing.blockers = row.blockers
                        existing.hours_logged = row.hours_logged
                        existing.missing_information = missing
                        existing.raw_text = row.raw_text or existing.raw_text
                        # Replaced content must be reviewed again.
                        existing.review_status = "pending"
                        existing.reviewed_by = None
                        existing.reviewed_at = None
                        existing.reviewer_notes = None
                        matched_count += 1
                        saved_count += 1
                        continue
                    matched_count += 1

                if row.blockers:
                    blocker_count += 1

                eod = EodSubmission(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    eod_date=payload.eod_date,
                    raw_author=row.raw_author,
                    project_name=row.project_name,
                    completed_tasks=row.completed_tasks,
                    pending_tasks=row.pending_tasks,
                    planned_next=row.next_day_commitments,
                    next_day_commitments=row.next_day_commitments,
                    blockers=row.blockers,
                    hours_logged=row.hours_logged,
                    missing_information=missing,
                    raw_text=row.raw_text or f"Employee: {row.raw_author}",
                    review_status="pending",
                    match_status=match_status if emp else "unmatched",
                    match_confidence=1.0 if emp else row.match_confidence,
                )
                db.add(eod)
                db.flush()
                saved_count += 1
                if row.blockers:
                    db.add(
                        Blocker(
                            employee_id=emp.id if emp else None,
                            source_type="eod",
                            source_record_id=eod.id,
                            reported_date=payload.eod_date,
                            title=f"EOD Blocker – {emp.full_name if emp else row.raw_author}",
                            description=row.blockers,
                            severity="medium",
                            owner_id=current_user.id,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": idx, "employee": row.raw_author, "error": str(exc)})

    if included_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Select at least one EOD row before committing this upload.",
        )
    if saved_count == 0 and preserved_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No EOD rows were saved. Check the selected rows and duplicate/overwrite settings.",
        )

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"blockers_reported": blocker_count, "overwrite_existing": payload.overwrite_existing, "preserved_existing": preserved_count}

    if blocker_count > 0:
        _notify_roles(
            db,
            ("super_admin", "project_manager"),
            category="blocker",
            title=f"{blocker_count} EOD blocker(s) reported ({payload.eod_date.isoformat()})",
            message="Review active blockers reported in Bulk EOD submission.",
            link_view="pmo_dashboard",
        )

    log_audit(
        db,
        action="COMMIT_BULK_EOD",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"eod_date": payload.eod_date.isoformat(), "total": saved_count, "matched": matched_count, "overwrite": payload.overwrite_existing},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    eod_rows = db.query(EodSubmission).filter(EodSubmission.batch_id == batch.id).all()
    record_eod_events(db, eod_rows)
    return batch


@router.post("/eod-bulk", response_model=UploadBatchOut)
def submit_bulk_eod(
    payload: BulkEodSubmitRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    text_hash = hashlib.sha256(payload.raw_text.strip().encode("utf-8")).hexdigest()
    _check_duplicate_batch(db, "bulk_eod", payload.eod_date, text_hash)

    parsed_items = parse_bulk_eod_text(payload.raw_text)
    if not parsed_items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not split EOD text into employee blocks.",
        )

    matcher = EmployeeMatcher(db)
    batch = UploadBatch(
        batch_type="bulk_eod",
        report_date=payload.eod_date,
        original_filename=f"bulk_eod_{payload.eod_date.isoformat()}.txt",
        file_hash=text_hash,
        uploaded_by=current_user.id,
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    blocker_count = 0
    saved_count = 0
    row_errors: list[dict] = []
    for idx, item in enumerate(parsed_items, start=1):
        try:
            with db.begin_nested():
                emp, match_status, conf = matcher.match(code=item.raw_code, name=item.raw_author)
                _ensure_row_scope(db, current_user, emp, item.project_name)
                if emp:
                    dup_eod = db.query(EodSubmission).filter(
                        EodSubmission.employee_id == emp.id,
                        EodSubmission.eod_date == payload.eod_date,
                    ).first()
                    if dup_eod:
                        row_errors.append({"row": idx, "employee": item.raw_author, "error": "Duplicate EOD submission for employee on this date skipped."})
                        continue
                    matched_count += 1
                if item.blockers:
                    blocker_count += 1
                eod = EodSubmission(
                    batch_id=batch.id,
                    employee_id=emp.id if emp else None,
                    eod_date=payload.eod_date,
                    raw_author=item.raw_author,
                    project_name=item.project_name,
                    completed_tasks=item.completed_tasks,
                    pending_tasks=item.pending_tasks,
                    planned_next=item.planned_next,
                    next_day_commitments=item.next_day_commitments,
                    blockers=item.blockers,
                    hours_logged=item.hours_logged,
                    missing_information=item.missing_information,
                    raw_text=item.raw_text,
                    review_status="pending",
                    match_status=match_status,
                    match_confidence=conf,
                )
                db.add(eod)
                db.flush()
                saved_count += 1
                if item.blockers:
                    db.add(
                        Blocker(
                            employee_id=emp.id if emp else None,
                            source_type="eod",
                            source_record_id=eod.id,
                            reported_date=payload.eod_date,
                            title=f"EOD Blocker – {emp.full_name if emp else item.raw_author}",
                            description=item.blockers,
                            severity="medium",
                            owner_id=current_user.id,
                        )
                    )
        except Exception as exc:
            row_errors.append({"row": idx, "employee": item.raw_author, "error": str(exc)})

    unmatched = saved_count - matched_count
    batch.total_records = saved_count
    batch.matched_records = matched_count
    batch.unmatched_records = unmatched
    batch.error_details = row_errors
    batch.status = "skipped" if saved_count == 0 else ("processed" if unmatched == 0 else "partial")
    batch.summary_stats = {"blockers_reported": blocker_count, "skipped_or_invalid": len(row_errors)}

    if blocker_count > 0:
        _notify_roles(
            db,
            ("super_admin", "project_manager"),
            category="blocker",
            title=f"{blocker_count} EOD blocker(s) reported ({payload.eod_date.isoformat()})",
            message="Review active blockers reported in Bulk EOD submission.",
            link_view="pmo_dashboard",
        )

    log_audit(
        db,
        action="SUBMIT_BULK_EOD",
        entity_type="upload_batch",
        entity_id=batch.id,
        user=current_user,
        details={"eod_date": payload.eod_date.isoformat(), "total": saved_count, "matched": matched_count, "unmatched": unmatched},
        request=request,
    )
    db.commit()
    db.refresh(batch)
    eod_rows = db.query(EodSubmission).filter(EodSubmission.batch_id == batch.id).all()
    record_eod_events(db, eod_rows)
    return batch


@router.post("/eod-single", response_model=EodSubmissionOut, status_code=status.HTTP_201_CREATED)
def submit_single_eod(
    payload: SingleEodSubmitRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager", "employee")),
    db: Session = Depends(get_db),
):
    if payload.employee_id:
        emp = db.get(Employee, payload.employee_id)
    else:
        emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target employee not found.")
    ensure_employee_access(db, current_user, emp.id)

    next_c = payload.next_day_commitments or payload.planned_next
    raw_text = f"Completed: {payload.completed_tasks}\nPending: {payload.pending_tasks or '-'}\nNext: {next_c or '-'}\nBlockers: {payload.blockers or 'None'}"
    values: dict = dict(
        raw_author=emp.full_name,
        project_name=payload.project_name,
        completed_tasks=payload.completed_tasks.strip(),
        pending_tasks=payload.pending_tasks.strip() if payload.pending_tasks else None,
        planned_next=next_c.strip() if next_c else None,
        next_day_commitments=next_c.strip() if next_c else None,
        blockers=payload.blockers.strip() if payload.blockers else None,
        hours_logged=payload.hours_logged,
        missing_information=[],
        raw_text=raw_text,
        review_status="pending",
        match_status="matched",
        match_confidence=1.0,
    )
    # One manual EOD per employee per day: update today's entry instead of
    # creating duplicates (bulk-imported rows keep their own batch rows).
    existing = (
        db.query(EodSubmission)
        .filter(
            EodSubmission.employee_id == emp.id,
            EodSubmission.eod_date == payload.eod_date,
            EodSubmission.batch_id.is_(None),
        )
        .first()
    )
    if existing:
        eod = existing
        for key, value in values.items():
            setattr(eod, key, value)
        action = "UPDATE_SINGLE_EOD"
    else:
        eod = EodSubmission(employee_id=emp.id, eod_date=payload.eod_date, **values)
        db.add(eod)
        action = "SUBMIT_SINGLE_EOD"
    db.flush()
    log_audit(
        db,
        action=action,
        entity_type="eod_submission",
        entity_id=eod.id,
        user=current_user,
        details={"employee_id": emp.id, "eod_date": payload.eod_date.isoformat()},
        request=request,
    )
    db.commit()
    db.refresh(eod)
    record_eod_events(db, [eod])
    return EodSubmissionOut(
        id=eod.id,
        batch_id=eod.batch_id,
        employee_id=eod.employee_id,
        employee_name=emp.full_name,
        employee_code=emp.employee_code,
        eod_date=eod.eod_date,
        raw_author=eod.raw_author,
        project_name=eod.project_name,
        completed_tasks=eod.completed_tasks,
        pending_tasks=eod.pending_tasks,
        planned_next=eod.planned_next,
        next_day_commitments=eod.next_day_commitments,
        blockers=eod.blockers,
        hours_logged=eod.hours_logged,
        missing_information=eod.missing_information or [],
        raw_text=eod.raw_text,
        review_status=eod.review_status,
        reviewed_by=eod.reviewed_by,
        reviewed_at=eod.reviewed_at,
        reviewer_notes=eod.reviewer_notes,
        match_status=eod.match_status,
        match_confidence=eod.match_confidence,
        created_at=eod.created_at,
    )


@router.patch("/eod/{eod_id}/review", response_model=EodSubmissionOut)
def review_eod_submission(
    eod_id: int,
    payload: EodReviewRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    eod = db.get(EodSubmission, eod_id)
    if not eod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="EOD submission not found.")
    if eod.employee_id:
        ensure_employee_access(db, current_user, eod.employee_id)

    eod.review_status = payload.review_status
    eod.reviewed_by = current_user.id
    eod.reviewed_at = datetime.now(timezone.utc)
    eod.reviewer_notes = payload.reviewer_notes

    log_audit(
        db,
        action="REVIEW_EOD",
        entity_type="eod_submission",
        entity_id=eod.id,
        user=current_user,
        details={"review_status": payload.review_status},
        request=request,
    )
    db.commit()
    db.refresh(eod)
    emp = db.get(Employee, eod.employee_id) if eod.employee_id else None
    return EodSubmissionOut(
        id=eod.id,
        batch_id=eod.batch_id,
        employee_id=eod.employee_id,
        employee_name=emp.full_name if emp else None,
        employee_code=emp.employee_code if emp else None,
        eod_date=eod.eod_date,
        raw_author=eod.raw_author,
        project_name=eod.project_name,
        completed_tasks=eod.completed_tasks,
        pending_tasks=eod.pending_tasks,
        planned_next=eod.planned_next,
        next_day_commitments=eod.next_day_commitments,
        blockers=eod.blockers,
        hours_logged=eod.hours_logged,
        missing_information=eod.missing_information or [],
        raw_text=eod.raw_text,
        review_status=eod.review_status,
        reviewed_by=eod.reviewed_by,
        reviewed_at=eod.reviewed_at,
        reviewer_notes=eod.reviewer_notes,
        match_status=eod.match_status,
        match_confidence=eod.match_confidence,
        created_at=eod.created_at,
    )


@router.get("/batches", response_model=list[UploadBatchOut])
def list_upload_batches(
    batch_type: str | None = None,
    report_date: date | None = None,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    q = db.query(UploadBatch)
    if current_user.role == "project_manager":
        q = q.filter(UploadBatch.uploaded_by == current_user.id)
    if batch_type:
        q = q.filter(UploadBatch.batch_type == batch_type)
    if report_date:
        q = q.filter(UploadBatch.report_date == report_date)
    rows = q.order_by(UploadBatch.created_at.desc()).limit(100).all()
    return [_batch_to_out(db, batch) for batch in rows]


@router.delete("/batches/{batch_id}")
def delete_upload_batch(
    batch_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    """Delete a mistaken upload batch while it is still unsigned (never after sign-off)."""
    batch = db.get(UploadBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload batch not found.")
    if current_user.role == "project_manager" and batch.uploaded_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Managers can delete only their own upload batches.")

    locked, reason = _batch_lock_state(db, batch)
    if locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This upload cannot be deleted because it is signed off. {reason}",
        )

    scrum_ids = [row.id for row in db.query(ScrumEntry.id).filter(ScrumEntry.batch_id == batch.id).all()]
    eod_ids = [row.id for row in db.query(EodSubmission.id).filter(EodSubmission.batch_id == batch.id).all()]
    if scrum_ids:
        db.query(Blocker).filter(Blocker.source_type == "scrum", Blocker.source_record_id.in_(scrum_ids)).delete(synchronize_session=False)
    if eod_ids:
        db.query(Blocker).filter(Blocker.source_type == "eod", Blocker.source_record_id.in_(eod_ids)).delete(synchronize_session=False)
    db.query(ScrumEntry).filter(ScrumEntry.batch_id == batch.id).delete(synchronize_session=False)
    db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.batch_id == batch.id).delete(synchronize_session=False)
    db.query(EodSubmission).filter(EodSubmission.batch_id == batch.id).delete(synchronize_session=False)

    stored_path = batch.stored_path
    if stored_path:
        try:
            upload_root = Path(get_settings().UPLOAD_DIR).resolve()
            candidate = Path(stored_path).resolve()
            if upload_root in candidate.parents:
                candidate.unlink(missing_ok=True)
        except OSError:
            pass

    summary = {
        "batch_id": batch.id,
        "batch_type": batch.batch_type,
        "report_date": batch.report_date.isoformat(),
        "records": batch.total_records,
    }
    db.delete(batch)
    log_audit(
        db,
        action="DELETE_UPLOAD_BATCH",
        entity_type="upload_batch",
        entity_id=batch_id,
        user=current_user,
        details=summary,
        request=request,
    )
    db.commit()
    return {"deleted": True, **summary}


@router.get("/scrum", response_model=list[ScrumEntryOut])
def list_scrum_entries(
    entry_date: date | None = None,
    batch_id: int | None = None,
    match_status: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _scope_employee_query(db.query(ScrumEntry), ScrumEntry.employee_id, db, current_user)
    if employee_id:
        q = q.filter(ScrumEntry.employee_id == employee_id)
    if entry_date:
        q = q.filter(ScrumEntry.entry_date == entry_date)
    if batch_id:
        q = q.filter(ScrumEntry.batch_id == batch_id)
    if match_status:
        q = q.filter(ScrumEntry.match_status == match_status)

    emps = _emp_lookup(db)
    rows = q.order_by(ScrumEntry.entry_date.desc(), ScrumEntry.id.desc()).limit(250).all()
    return [
        ScrumEntryOut(
            id=r.id,
            batch_id=r.batch_id,
            employee_id=r.employee_id,
            employee_name=emps[r.employee_id].full_name if r.employee_id in emps else None,
            employee_code=emps[r.employee_id].employee_code if r.employee_id in emps else None,
            entry_date=r.entry_date,
            period_type=r.period_type,
            raw_employee_name=r.raw_employee_name,
            raw_employee_code=r.raw_employee_code,
            project_name=r.project_name,
            assigned_tasks=r.assigned_tasks,
            yesterday_work=r.yesterday_work,
            today_plan=r.today_plan,
            completed_tasks=r.completed_tasks,
            pending_tasks=r.pending_tasks,
            delivery_date=r.delivery_date,
            task_status=r.task_status,
            blockers=r.blockers,
            has_blocker=r.has_blocker,
            attendance_flag=r.attendance_flag,
            extraction_confidence=r.extraction_confidence,
            extraction_method=r.extraction_method,
            needs_review=r.needs_review,
            raw_text=r.raw_text,
            match_status=r.match_status,
            match_confidence=r.match_confidence,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/hrms", response_model=list[HrmsAttendanceOut])
def list_hrms_records(
    attendance_date: date | None = None,
    batch_id: int | None = None,
    match_status: str | None = None,
    status_filter: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _scope_employee_query(db.query(HrmsAttendanceRecord), HrmsAttendanceRecord.employee_id, db, current_user)
    if employee_id:
        q = q.filter(HrmsAttendanceRecord.employee_id == employee_id)
    if attendance_date:
        q = q.filter(HrmsAttendanceRecord.attendance_date == attendance_date)
    if batch_id:
        q = q.filter(HrmsAttendanceRecord.batch_id == batch_id)
    if match_status:
        q = q.filter(HrmsAttendanceRecord.match_status == match_status)
    if status_filter:
        q = q.filter(HrmsAttendanceRecord.status == status_filter)

    emps = _emp_lookup(db)
    rows = q.order_by(HrmsAttendanceRecord.attendance_date.desc(), HrmsAttendanceRecord.id.desc()).limit(300).all()
    return [
        HrmsAttendanceOut(
            id=r.id,
            batch_id=r.batch_id,
            employee_id=r.employee_id,
            employee_name=emps[r.employee_id].full_name if r.employee_id in emps else None,
            employee_code=emps[r.employee_id].employee_code if r.employee_id in emps else None,
            attendance_date=r.attendance_date,
            raw_employee_code=r.raw_employee_code,
            raw_employee_name=r.raw_employee_name,
            raw_email=r.raw_email,
            status=r.status,
            check_in=r.check_in,
            check_out=r.check_out,
            work_hours=r.work_hours,
            late_minutes=r.late_minutes,
            is_late=r.is_late,
            leave_type=r.leave_type,
            leave_status=r.leave_status,
            leave_balance=r.leave_balance,
            remarks=r.remarks,
            match_status=r.match_status,
            match_confidence=r.match_confidence,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/eod", response_model=list[EodSubmissionOut])
def list_eod_submissions(
    eod_date: date | None = None,
    batch_id: int | None = None,
    match_status: str | None = None,
    review_status: str | None = None,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _scope_employee_query(db.query(EodSubmission), EodSubmission.employee_id, db, current_user)
    if employee_id:
        q = q.filter(EodSubmission.employee_id == employee_id)
    if eod_date:
        q = q.filter(EodSubmission.eod_date == eod_date)
    if batch_id:
        q = q.filter(EodSubmission.batch_id == batch_id)
    if match_status:
        q = q.filter(EodSubmission.match_status == match_status)
    if review_status:
        q = q.filter(EodSubmission.review_status == review_status)

    emps = _emp_lookup(db)
    rows = q.order_by(EodSubmission.eod_date.desc(), EodSubmission.id.desc()).limit(250).all()
    return [
        EodSubmissionOut(
            id=r.id,
            batch_id=r.batch_id,
            employee_id=r.employee_id,
            employee_name=emps[r.employee_id].full_name if r.employee_id in emps else None,
            employee_code=emps[r.employee_id].employee_code if r.employee_id in emps else None,
            eod_date=r.eod_date,
            raw_author=r.raw_author,
            project_name=r.project_name,
            completed_tasks=r.completed_tasks,
            pending_tasks=r.pending_tasks,
            planned_next=r.planned_next,
            next_day_commitments=r.next_day_commitments,
            blockers=r.blockers,
            hours_logged=r.hours_logged,
            missing_information=r.missing_information or [],
            raw_text=r.raw_text,
            review_status=r.review_status,
            reviewed_by=r.reviewed_by,
            reviewed_at=r.reviewed_at,
            reviewer_notes=r.reviewer_notes,
            match_status=r.match_status,
            match_confidence=r.match_confidence,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/unmatched")
def list_unmatched_records(
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    items: list[dict] = []
    scrum_q = _scope_employee_query(
        db.query(ScrumEntry).filter(ScrumEntry.match_status.in_(["unmatched", "ambiguous"])),
        ScrumEntry.employee_id,
        db,
        current_user,
    )
    for s in scrum_q.order_by(ScrumEntry.id.desc()).all():
        items.append({
            "record_type": "scrum",
            "record_id": s.id,
            "date": s.entry_date.isoformat(),
            "raw_identifier": s.raw_employee_name,
            "raw_code": s.raw_employee_code,
            "snippet": (s.today_plan or s.yesterday_work or s.raw_text)[:120],
            "best_confidence": s.match_confidence,
            "match_status": s.match_status,
        })
    hrms_q = _scope_employee_query(
        db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.match_status.in_(["unmatched", "ambiguous"])),
        HrmsAttendanceRecord.employee_id,
        db,
        current_user,
    )
    for h in hrms_q.order_by(HrmsAttendanceRecord.id.desc()).all():
        items.append({
            "record_type": "hrms",
            "record_id": h.id,
            "date": h.attendance_date.isoformat(),
            "raw_identifier": h.raw_employee_name,
            "raw_code": h.raw_employee_code,
            "snippet": f"Status: {h.status} | In: {h.check_in or '-'}",
            "best_confidence": h.match_confidence,
            "match_status": h.match_status,
        })
    eod_q = _scope_employee_query(
        db.query(EodSubmission).filter(EodSubmission.match_status.in_(["unmatched", "ambiguous"])),
        EodSubmission.employee_id,
        db,
        current_user,
    )
    for e in eod_q.order_by(EodSubmission.id.desc()).all():
        items.append({
            "record_type": "eod",
            "record_id": e.id,
            "date": e.eod_date.isoformat(),
            "raw_identifier": e.raw_author,
            "raw_code": None,
            "snippet": (e.completed_tasks or e.raw_text)[:120],
            "best_confidence": e.match_confidence,
            "match_status": e.match_status,
        })
    return items


@router.post("/resolve-unmatched")
def resolve_unmatched(
    payload: ResolveUnmatchedRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, payload.employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    ensure_employee_access(db, current_user, emp.id)

    rec = resolve_unmatched_record(
        db,
        record_type=payload.record_type,
        record_id=payload.record_id,
        employee=emp,
        save_alias=payload.save_alias,
    )
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unmatched record not found.")

    log_audit(
        db,
        action="RESOLVE_UNMATCHED_RECORD",
        entity_type=payload.record_type,
        entity_id=payload.record_id,
        user=current_user,
        details={"employee_id": emp.id, "employee_code": emp.employee_code, "save_alias": payload.save_alias},
        request=request,
    )
    db.commit()
    return {"message": "Record matched to employee successfully.", "employee_id": emp.id}
