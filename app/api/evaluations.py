"""HR Evaluations, PMO Evaluations, Daily Pulse Monitoring, and Monthly Evaluation endpoints."""

from calendar import monthrange
from datetime import date, datetime, timezone
from typing import cast
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.scoping import ensure_employee_access, scoped_employee_ids
from app.core.security import get_current_user, require_roles
from app.models.employee import Employee
from app.models.evaluation import (
    DailyPerformanceRecord,
    HrEvaluation,
    HrParameterEvaluation,
    MonthlyEvaluation,
    PmoEvaluation,
    PmoParameterEvaluation,
)
from app.models.operations import Blocker, DeliveryRecord, LeaveRecord
from app.models.organization import EmployeeProjectAssignment, Project
from app.models.task import Task
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry, UploadBatch
from app.models.user import User
from app.services.challenge_service import record_event
from app.schemas.evaluation import (
    ApprovalDecisionRequest,
    DailyComputeRequest,
    DailyReviewRequest,
    HrEvaluationCreate,
    HrEvaluationOut,
    HrEvaluationUpdate,
    HrParameterOut,
    MonthlyGenerateRequest,
    PmoEvaluationCreate,
    PmoEvaluationOut,
    PmoEvaluationUpdate,
    PmoParameterOut,
)
from app.services.scoring_service import (
    HR_PARAM_LABELS,
    HR_PARAMETERS_META,
    PMO_PARAM_LABELS,
    PMO_PARAMETERS_META,
    compute_daily_performance,
    compute_hr_6param_score,
    compute_hr_evaluation_score,
    compute_pmo_8param_score,
    compute_pmo_evaluation_score,
    generate_monthly_evaluations,
    recalculate_monthly_composite,
)

router = APIRouter(tags=["Evaluations & Performance Monitoring"])


def _users_map(db: Session) -> dict[int, User]:
    return {u.id: u for u in db.query(User).all()}


def _emps_map(db: Session) -> dict[int, Employee]:
    return {e.id: e for e in db.query(Employee).all()}


def _hr_to_out(ev: HrEvaluation, emps: dict[int, Employee], users: dict[int, User]) -> HrEvaluationOut:
    emp = emps.get(ev.employee_id)
    rev = users.get(ev.reviewer_id) if ev.reviewer_id else None
    app_u = users.get(ev.approved_by) if ev.approved_by else None
    param_outs = [
        HrParameterOut(
            id=p.id,
            parameter_key=p.parameter_key,
            parameter_label=p.parameter_label,
            score=p.score,
            evidence=p.evidence,
            remarks=p.remarks,
            improvement_requirement=p.improvement_requirement,
            reviewer_id=p.reviewer_id,
            reviewer_name=users[p.reviewer_id].full_name if p.reviewer_id in users else None,
            review_date=p.review_date,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in (ev.parameters or [])
    ]
    rating_5 = (
        round(sum(p.score for p in param_outs) / len(param_outs), 2)
        if param_outs
        else round((ev.overall_hr_score / 100.0) * 5.0, 2)
    )
    return HrEvaluationOut(
        id=ev.id,
        employee_id=ev.employee_id,
        employee_name=emp.full_name if emp else None,
        employee_code=emp.employee_code if emp else None,
        department=emp.department if emp else None,
        period_type=ev.period_type,
        evaluation_date=ev.evaluation_date,
        period_month=ev.period_month,
        attendance_score=ev.attendance_score,
        punctuality_score=ev.punctuality_score,
        leave_compliance_score=ev.leave_compliance_score,
        conduct_engagement_score=ev.conduct_engagement_score,
        overall_hr_score=ev.overall_hr_score,
        overall_rating_5=rating_5,
        parameters=param_outs,
        evidence_refs=ev.evidence_refs or [],
        score_breakdown=ev.score_breakdown or {},
        hr_remarks=ev.hr_remarks,
        reviewer_id=ev.reviewer_id,
        reviewer_name=rev.full_name if rev else None,
        approval_status=ev.approval_status,
        approved_by=ev.approved_by,
        approver_name=app_u.full_name if app_u else None,
        approved_at=ev.approved_at,
        rejection_reason=ev.rejection_reason,
        created_at=ev.created_at,
        updated_at=ev.updated_at,
    )


def _pmo_to_out(ev: PmoEvaluation, emps: dict[int, Employee], users: dict[int, User]) -> PmoEvaluationOut:
    emp = emps.get(ev.employee_id)
    rev = users.get(ev.reviewer_id) if ev.reviewer_id else None
    app_u = users.get(ev.approved_by) if ev.approved_by else None
    param_outs = [
        PmoParameterOut(
            id=p.id,
            parameter_key=p.parameter_key,
            parameter_label=p.parameter_label,
            score=p.score,
            monthly_evidence=p.monthly_evidence,
            expected_result=p.expected_result,
            actual_result=p.actual_result,
            reviewer_remarks=p.reviewer_remarks,
            improvement_areas=p.improvement_areas,
            reviewer_id=p.reviewer_id,
            reviewer_name=users[p.reviewer_id].full_name if p.reviewer_id in users else None,
            review_date=p.review_date,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in (ev.parameters or [])
    ]
    rating_5 = (
        round(sum(p.score for p in param_outs) / len(param_outs), 2)
        if param_outs
        else round((ev.overall_pmo_score / 100.0) * 5.0, 2)
    )
    return PmoEvaluationOut(
        id=ev.id,
        employee_id=ev.employee_id,
        employee_name=emp.full_name if emp else None,
        employee_code=emp.employee_code if emp else None,
        department=emp.department if emp else None,
        period_type=ev.period_type,
        evaluation_date=ev.evaluation_date,
        period_month=ev.period_month,
        delivery_timeliness_score=ev.delivery_timeliness_score,
        quality_ownership_score=ev.quality_ownership_score,
        scrum_eod_discipline_score=ev.scrum_eod_discipline_score,
        blocker_management_score=ev.blocker_management_score,
        overall_pmo_score=ev.overall_pmo_score,
        overall_rating_5=rating_5,
        parameters=param_outs,
        evidence_refs=ev.evidence_refs or [],
        score_breakdown=ev.score_breakdown or {},
        pmo_remarks=ev.pmo_remarks,
        reviewer_id=ev.reviewer_id,
        reviewer_name=rev.full_name if rev else None,
        approval_status=ev.approval_status,
        approved_by=ev.approved_by,
        approver_name=app_u.full_name if app_u else None,
        approved_at=ev.approved_at,
        rejection_reason=ev.rejection_reason,
        created_at=ev.created_at,
        updated_at=ev.updated_at,
    )


# ==================== HR EVALUATIONS (STRICT HR SEPARATION) ====================


@router.get("/hr-evaluations/parameters-meta")
def get_hr_parameters_meta(current_user: User = Depends(get_current_user)):
    return HR_PARAMETERS_META


@router.get("/hr-evaluations/evidence-preview")
def preview_hr_factual_evidence(
    employee_id: int,
    period_month: str,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    """Return verified HRMS attendance & Leave Record facts for Punctuality and Leave Management (no AI auto-judgment)."""
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    try:
        year, month = map(int, period_month.split("-"))
        start_d = date(year, month, 1)
        end_d = date(year, month, monthrange(year, month)[1])
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="period_month must be YYYY-MM") from exc

    hrms_rows = (
        db.query(HrmsAttendanceRecord)
        .filter(
            HrmsAttendanceRecord.employee_id == employee_id,
            and_(HrmsAttendanceRecord.attendance_date >= start_d, HrmsAttendanceRecord.attendance_date <= end_d),
        )
        .order_by(HrmsAttendanceRecord.attendance_date.asc())
        .all()
    )
    leave_rows = (
        db.query(LeaveRecord)
        .filter(
            LeaveRecord.employee_id == employee_id,
            and_(LeaveRecord.start_date <= end_d, LeaveRecord.end_date >= start_d),
        )
        .order_by(LeaveRecord.start_date.asc())
        .all()
    )

    present_days = sum(1 for r in hrms_rows if r.status in ("present", "wfh", "half_day"))
    late_days = sum(1 for r in hrms_rows if r.is_late)
    total_late_mins = sum(r.late_minutes for r in hrms_rows if r.is_late)
    absent_days = sum(1 for r in hrms_rows if r.status == "absent")

    punctuality_fact = (
        f"HRMS verified ({period_month}): {len(hrms_rows)} log(s), {present_days} present/WFH, "
        f"{late_days} late ({total_late_mins} total mins), {absent_days} absent."
    )
    leave_fact = (
        f"Leave Records ({period_month}): {len(leave_rows)} record(s) — "
        + (", ".join(f"{leave_row.leave_type} ({leave_row.start_date.isoformat()} [{leave_row.status}])" for leave_row in leave_rows[:5]) or "none recorded.")
    )

    return {
        "employee_id": employee_id,
        "period_month": period_month,
        "punctuality": {
            "total_records": len(hrms_rows),
            "present_days": present_days,
            "late_days": late_days,
            "total_late_minutes": total_late_mins,
            "absent_days": absent_days,
            "hrms_record_ids": [r.id for r in hrms_rows],
            "summary": punctuality_fact,
        },
        "leave_management": {
            "leave_count": len(leave_rows),
            "approved_count": sum(1 for leave_row in leave_rows if leave_row.status == "approved"),
            "pending_count": sum(1 for leave_row in leave_rows if leave_row.status == "pending"),
            "leave_record_ids": [leave_row.id for leave_row in leave_rows],
            "summary": leave_fact,
        },
    }


@router.get("/hr-evaluations", response_model=list[HrEvaluationOut])
def list_hr_evaluations(
    period_month: str | None = None,
    employee_id: int | None = None,
    approval_status: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(HrEvaluation)
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        q = q.filter(HrEvaluation.employee_id.in_(allowed)) if allowed else q.filter(HrEvaluation.employee_id == -1)
    if employee_id:
        q = q.filter(HrEvaluation.employee_id == employee_id)
    if period_month:
        q = q.filter(HrEvaluation.period_month == period_month)
    if approval_status:
        q = q.filter(HrEvaluation.approval_status == approval_status)

    emps = _emps_map(db)
    users = _users_map(db)
    return [_hr_to_out(e, emps, users) for e in q.order_by(HrEvaluation.evaluation_date.desc(), HrEvaluation.id.desc()).all()]


@router.post("/hr-evaluations", response_model=HrEvaluationOut, status_code=status.HTTP_201_CREATED)
def create_hr_evaluation(
    payload: HrEvaluationCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, payload.employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    if payload.parameters:
        keys = [p.parameter_key for p in payload.parameters]
        if set(keys) != set(HR_PARAM_LABELS.keys()) or len(keys) != len(HR_PARAM_LABELS):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="All 6 HR parameters are required: authority, punctuality, responsiveness, leave_management, people_conflict_management, workplace_behaviour.",
            )
        param_scores: dict[str, float] = {}
        for p_in in payload.parameters:
            param_scores[p_in.parameter_key] = p_in.score
        overall, rating_5, mapped, breakdown = compute_hr_6param_score(param_scores)
        att_s = mapped["attendance_score"]
        pun_s = mapped["punctuality_score"]
        lv_s = mapped["leave_compliance_score"]
        con_s = mapped["conduct_engagement_score"]
    else:
        if None in (
            payload.attendance_score,
            payload.punctuality_score,
            payload.leave_compliance_score,
            payload.conduct_engagement_score,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Provide either the 6 HR parameters (1-5) or all 4 numeric HR scores.",
            )
        att_s = cast(float, payload.attendance_score)
        pun_s = cast(float, payload.punctuality_score)
        lv_s = cast(float, payload.leave_compliance_score)
        con_s = cast(float, payload.conduct_engagement_score)
        overall, breakdown = compute_hr_evaluation_score(att_s, pun_s, lv_s, con_s)

    ev = HrEvaluation(
        employee_id=emp.id,
        period_type=payload.period_type,
        evaluation_date=payload.evaluation_date,
        period_month=payload.period_month,
        attendance_score=att_s,
        punctuality_score=pun_s,
        leave_compliance_score=lv_s,
        conduct_engagement_score=con_s,
        overall_hr_score=overall,
        evidence_refs=payload.evidence_refs,
        score_breakdown=breakdown,
        hr_remarks=payload.hr_remarks,
        reviewer_id=current_user.id,
        approval_status="submitted" if payload.submit_for_approval else "draft",
    )
    db.add(ev)
    db.flush()

    if payload.parameters:
        for p in payload.parameters:
            db.add(
                HrParameterEvaluation(
                    hr_evaluation_id=ev.id,
                    employee_id=emp.id,
                    period_month=payload.period_month,
                    parameter_key=p.parameter_key,
                    parameter_label=HR_PARAM_LABELS[p.parameter_key],
                    score=p.score,
                    evidence=p.evidence.strip(),
                    remarks=p.remarks.strip() if p.remarks else None,
                    improvement_requirement=p.improvement_requirement.strip() if p.improvement_requirement else None,
                    reviewer_id=current_user.id,
                    review_date=p.review_date or payload.evaluation_date,
                )
            )
        db.flush()

    log_audit(
        db,
        action="CREATE_HR_EVALUATION",
        entity_type="hr_evaluation",
        entity_id=ev.id,
        user=current_user,
        details={"employee_id": emp.id, "overall_hr_score": overall, "param_count": len(payload.parameters or [])},
        request=request,
    )
    db.commit()
    db.refresh(ev)
    return _hr_to_out(ev, {emp.id: emp}, _users_map(db))


@router.patch("/hr-evaluations/{eval_id}", response_model=HrEvaluationOut)
def update_hr_evaluation(
    eval_id: int,
    payload: HrEvaluationUpdate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    ev = db.get(HrEvaluation, eval_id)
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="HR evaluation not found.")
    if ev.approval_status == "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approved evaluations are locked for audit traceability.")

    data = payload.model_dump(exclude_unset=True)
    data.pop("parameters", None)
    for k, v in data.items():
        setattr(ev, k, v)

    if payload.parameters:
        existing_map = {p.parameter_key: p for p in ev.parameters}
        for p_in in payload.parameters:
            if p_in.parameter_key in existing_map:
                row = existing_map[p_in.parameter_key]
                row.score = p_in.score
                row.evidence = p_in.evidence.strip()
                row.remarks = p_in.remarks.strip() if p_in.remarks else None
                row.improvement_requirement = p_in.improvement_requirement.strip() if p_in.improvement_requirement else None
                row.reviewer_id = current_user.id
                row.review_date = p_in.review_date or ev.evaluation_date
            else:
                db.add(
                    HrParameterEvaluation(
                        hr_evaluation_id=ev.id,
                        employee_id=ev.employee_id,
                        period_month=ev.period_month,
                        parameter_key=p_in.parameter_key,
                        parameter_label=HR_PARAM_LABELS[p_in.parameter_key],
                        score=p_in.score,
                        evidence=p_in.evidence.strip(),
                        remarks=p_in.remarks.strip() if p_in.remarks else None,
                        improvement_requirement=p_in.improvement_requirement.strip() if p_in.improvement_requirement else None,
                        reviewer_id=current_user.id,
                        review_date=p_in.review_date or ev.evaluation_date,
                    )
                )
        db.flush()
        db.refresh(ev)
        param_scores = {p.parameter_key: p.score for p in ev.parameters}
        overall, _, mapped, breakdown = compute_hr_6param_score(param_scores)
        ev.attendance_score = mapped["attendance_score"]
        ev.punctuality_score = mapped["punctuality_score"]
        ev.leave_compliance_score = mapped["leave_compliance_score"]
        ev.conduct_engagement_score = mapped["conduct_engagement_score"]
        ev.overall_hr_score = overall
        ev.score_breakdown = breakdown
    else:
        overall, breakdown = compute_hr_evaluation_score(
            ev.attendance_score, ev.punctuality_score, ev.leave_compliance_score, ev.conduct_engagement_score
        )
        ev.overall_hr_score = overall
        ev.score_breakdown = breakdown

    ev.reviewer_id = current_user.id

    log_audit(db, action="UPDATE_HR_EVALUATION", entity_type="hr_evaluation", entity_id=ev.id, user=current_user, details={"overall_hr_score": ev.overall_hr_score}, request=request)
    db.commit()
    db.refresh(ev)
    return _hr_to_out(ev, _emps_map(db), _users_map(db))


@router.post("/hr-evaluations/{eval_id}/decision", response_model=HrEvaluationOut)
def decide_hr_evaluation(
    eval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    ev = db.get(HrEvaluation, eval_id)
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="HR evaluation not found.")
    if ev.approval_status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This HR evaluation is already approved and locked. Reopen is not permitted.",
        )
    if payload.decision == "rejected" and not (payload.remarks or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason is required so the reviewer can act on it.",
        )
    if payload.decision == "flagged" and not (payload.remarks or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Flagging an evaluation requires a remark.",
        )
    if payload.decision == "approved":
        if ev.reviewer_id == current_user.id:
            log_audit(
                db,
                action="SELF_APPROVAL_WARNING",
                entity_type="hr_evaluation",
                entity_id=ev.id,
                user=current_user,
                details={"note": "Approver is the same user who prepared the evaluation."},
                request=request,
            )
        ev.approval_status = "approved"
        ev.approved_by = current_user.id
        ev.approved_at = datetime.now(timezone.utc)
        ev.rejection_reason = None
        if payload.remarks:
            ev.hr_remarks = payload.remarks
    else:
        ev.approval_status = "rejected"
        ev.approved_by = None
        ev.approved_at = None
        ev.rejection_reason = payload.remarks

    log_audit(
        db,
        action="DECIDE_HR_EVALUATION",
        entity_type="hr_evaluation",
        entity_id=ev.id,
        user=current_user,
        details={"decision": ev.approval_status},
        request=request,
    )
    db.commit()
    db.refresh(ev)
    if ev.approval_status == "approved":
        record_event(db, current_user, "hr_evaluation_submitted", "hr_evaluation", ev.id)
    return _hr_to_out(ev, _emps_map(db), _users_map(db))


# ==================== PMO EVALUATIONS (STRICT PMO SEPARATION) ====================


@router.get("/pmo-evaluations/parameters-meta")
def get_pmo_parameters_meta(current_user: User = Depends(get_current_user)):
    return PMO_PARAMETERS_META


@router.get("/pmo-evaluations/evidence-preview")
def preview_pmo_factual_evidence(
    employee_id: int,
    period_month: str,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Return verified Scrum, EOD, Task, Delivery, Resource Allocation & Blocker facts for PMO review."""
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    ensure_employee_access(db, current_user, emp.id)
    try:
        year, month = map(int, period_month.split("-"))
        start_d = date(year, month, 1)
        end_d = date(year, month, monthrange(year, month)[1])
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="period_month must be YYYY-MM") from exc

    scrum_rows = (
        db.query(ScrumEntry)
        .filter(
            ScrumEntry.employee_id == employee_id,
            and_(ScrumEntry.entry_date >= start_d, ScrumEntry.entry_date <= end_d),
        )
        .all()
    )
    eod_rows = (
        db.query(EodSubmission)
        .filter(
            EodSubmission.employee_id == employee_id,
            and_(EodSubmission.eod_date >= start_d, EodSubmission.eod_date <= end_d),
        )
        .all()
    )
    tasks = db.query(Task).filter(Task.employee_id == employee_id).all()
    deliveries = (
        db.query(DeliveryRecord)
        .filter(
            DeliveryRecord.employee_id == employee_id,
            and_(DeliveryRecord.delivery_date >= start_d, DeliveryRecord.delivery_date <= end_d),
        )
        .all()
    )
    blockers = (
        db.query(Blocker)
        .filter(
            Blocker.employee_id == employee_id,
            and_(Blocker.reported_date >= start_d, Blocker.reported_date <= end_d),
        )
        .all()
    )
    assignments = (
        db.query(EmployeeProjectAssignment)
        .filter(EmployeeProjectAssignment.employee_id == employee_id, EmployeeProjectAssignment.is_active.is_(True))
        .all()
    )

    completed_tasks = sum(1 for t in tasks if t.status == "completed")
    on_time_del = sum(1 for d in deliveries if d.status in ("on_time", "early"))
    rework_del = sum(1 for d in deliveries if d.status == "rework")
    delayed_del = sum(1 for d in deliveries if d.status == "delayed")
    alloc_total = round(sum(a.allocation_pct for a in assignments), 1)

    return {
        "employee_id": employee_id,
        "period_month": period_month,
        "daily_scrum_management": {
            "scrum_entries": len(scrum_rows),
            "adhoc_flags": sum(1 for s in scrum_rows if s.has_blocker),
            "summary": f"Scrum entries ({period_month}): {len(scrum_rows)} logged, {sum(1 for s in scrum_rows if s.has_blocker)} with adhocs/hurdles.",
        },
        "scrum_eod_submission": {
            "eod_count": len(eod_rows),
            "verified_count": sum(1 for e in eod_rows if e.review_status == "verified"),
            "flagged_count": sum(1 for e in eod_rows if e.review_status == "flagged"),
            "summary": f"EODs ({period_month}): {len(eod_rows)} submitted ({sum(1 for e in eod_rows if e.review_status == 'verified')} verified, {sum(1 for e in eod_rows if e.review_status == 'flagged')} flagged).",
        },
        "adhoc_and_blockers": {
            "blocker_count": len(blockers),
            "resolved_count": sum(1 for b in blockers if b.status == "resolved"),
            "summary": f"Adhocs/Blockers ({period_month}): {len(blockers)} reported, {sum(1 for b in blockers if b.status == 'resolved')} resolved.",
        },
        "resource_allocation": {
            "active_projects": len(assignments),
            "total_allocation_pct": alloc_total,
            "summary": f"Active project assignments: {len(assignments)} project(s), {alloc_total}% total allocation.",
        },
        "delivery_and_quality": {
            "tasks_total": len(tasks),
            "tasks_completed": completed_tasks,
            "deliveries_on_time": on_time_del,
            "deliveries_delayed": delayed_del,
            "deliveries_rework": rework_del,
            "summary": f"Tasks: {completed_tasks}/{len(tasks)} completed | Deliveries ({period_month}): {on_time_del} on-time, {delayed_del} delayed, {rework_del} rework.",
        },
    }


@router.get("/pmo-evaluations", response_model=list[PmoEvaluationOut])
def list_pmo_evaluations(
    period_month: str | None = None,
    employee_id: int | None = None,
    approval_status: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(PmoEvaluation)
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        q = q.filter(PmoEvaluation.employee_id.in_(allowed)) if allowed else q.filter(PmoEvaluation.employee_id == -1)
    if employee_id:
        q = q.filter(PmoEvaluation.employee_id == employee_id)
    if period_month:
        q = q.filter(PmoEvaluation.period_month == period_month)
    if approval_status:
        q = q.filter(PmoEvaluation.approval_status == approval_status)

    emps = _emps_map(db)
    users = _users_map(db)
    return [_pmo_to_out(e, emps, users) for e in q.order_by(PmoEvaluation.evaluation_date.desc(), PmoEvaluation.id.desc()).all()]


@router.post("/pmo-evaluations", response_model=PmoEvaluationOut, status_code=status.HTTP_201_CREATED)
def create_pmo_evaluation(
    payload: PmoEvaluationCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    emp = db.get(Employee, payload.employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    ensure_employee_access(db, current_user, emp.id)

    if payload.parameters:
        keys = [p.parameter_key for p in payload.parameters]
        if set(keys) != set(PMO_PARAM_LABELS.keys()) or len(keys) != len(PMO_PARAM_LABELS):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="All 8 PMO parameters are required: daily_scrum_management, scrum_eod_submission, adhoc_management, task_switching_management, resource_allocation, delivery_time_response, quality_of_work, overall_work_performance.",
            )
        param_scores: dict[str, float] = {}
        for p_in in payload.parameters:
            param_scores[p_in.parameter_key] = p_in.score
        overall, _, mapped, breakdown = compute_pmo_8param_score(param_scores)
        del_s = mapped["delivery_timeliness_score"]
        qual_s = mapped["quality_ownership_score"]
        scr_s = mapped["scrum_eod_discipline_score"]
        blk_s = mapped["blocker_management_score"]
    else:
        if None in (
            payload.delivery_timeliness_score,
            payload.quality_ownership_score,
            payload.scrum_eod_discipline_score,
            payload.blocker_management_score,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Provide either the 8 PMO parameters (1-5) or all 4 numeric PMO scores.",
            )
        del_s = cast(float, payload.delivery_timeliness_score)
        qual_s = cast(float, payload.quality_ownership_score)
        scr_s = cast(float, payload.scrum_eod_discipline_score)
        blk_s = cast(float, payload.blocker_management_score)
        overall, breakdown = compute_pmo_evaluation_score(del_s, qual_s, scr_s, blk_s)

    ev = PmoEvaluation(
        employee_id=emp.id,
        period_type=payload.period_type,
        evaluation_date=payload.evaluation_date,
        period_month=payload.period_month,
        delivery_timeliness_score=del_s,
        quality_ownership_score=qual_s,
        scrum_eod_discipline_score=scr_s,
        blocker_management_score=blk_s,
        overall_pmo_score=overall,
        evidence_refs=payload.evidence_refs,
        score_breakdown=breakdown,
        pmo_remarks=payload.pmo_remarks,
        reviewer_id=current_user.id,
        approval_status="submitted" if payload.submit_for_approval else "draft",
    )
    db.add(ev)
    db.flush()

    if payload.parameters:
        for p in payload.parameters:
            db.add(
                PmoParameterEvaluation(
                    pmo_evaluation_id=ev.id,
                    employee_id=emp.id,
                    period_month=payload.period_month,
                    parameter_key=p.parameter_key,
                    parameter_label=PMO_PARAM_LABELS[p.parameter_key],
                    score=p.score,
                    monthly_evidence=p.monthly_evidence.strip(),
                    expected_result=p.expected_result.strip(),
                    actual_result=p.actual_result.strip(),
                    reviewer_remarks=p.reviewer_remarks.strip() if p.reviewer_remarks else None,
                    improvement_areas=p.improvement_areas.strip() if p.improvement_areas else None,
                    reviewer_id=current_user.id,
                    review_date=p.review_date or payload.evaluation_date,
                )
            )
        db.flush()

    log_audit(
        db,
        action="CREATE_PMO_EVALUATION",
        entity_type="pmo_evaluation",
        entity_id=ev.id,
        user=current_user,
        details={"employee_id": emp.id, "overall_pmo_score": overall, "param_count": len(payload.parameters or [])},
        request=request,
    )
    db.commit()
    db.refresh(ev)
    return _pmo_to_out(ev, {emp.id: emp}, _users_map(db))


@router.patch("/pmo-evaluations/{eval_id}", response_model=PmoEvaluationOut)
def update_pmo_evaluation(
    eval_id: int,
    payload: PmoEvaluationUpdate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    ev = db.get(PmoEvaluation, eval_id)
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PMO evaluation not found.")
    ensure_employee_access(db, current_user, ev.employee_id)
    if ev.approval_status == "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approved evaluations are locked for audit traceability.")

    data = payload.model_dump(exclude_unset=True)
    data.pop("parameters", None)
    for k, v in data.items():
        setattr(ev, k, v)

    if payload.parameters:
        existing_map = {p.parameter_key: p for p in ev.parameters}
        for p_in in payload.parameters:
            if p_in.parameter_key in existing_map:
                row = existing_map[p_in.parameter_key]
                row.score = p_in.score
                row.monthly_evidence = p_in.monthly_evidence.strip()
                row.expected_result = p_in.expected_result.strip()
                row.actual_result = p_in.actual_result.strip()
                row.reviewer_remarks = p_in.reviewer_remarks.strip() if p_in.reviewer_remarks else None
                row.improvement_areas = p_in.improvement_areas.strip() if p_in.improvement_areas else None
                row.reviewer_id = current_user.id
                row.review_date = p_in.review_date or ev.evaluation_date
            else:
                db.add(
                    PmoParameterEvaluation(
                        pmo_evaluation_id=ev.id,
                        employee_id=ev.employee_id,
                        period_month=ev.period_month,
                        parameter_key=p_in.parameter_key,
                        parameter_label=PMO_PARAM_LABELS[p_in.parameter_key],
                        score=p_in.score,
                        monthly_evidence=p_in.monthly_evidence.strip(),
                        expected_result=p_in.expected_result.strip(),
                        actual_result=p_in.actual_result.strip(),
                        reviewer_remarks=p_in.reviewer_remarks.strip() if p_in.reviewer_remarks else None,
                        improvement_areas=p_in.improvement_areas.strip() if p_in.improvement_areas else None,
                        reviewer_id=current_user.id,
                        review_date=p_in.review_date or ev.evaluation_date,
                    )
                )
        db.flush()
        db.refresh(ev)
        param_scores = {p.parameter_key: p.score for p in ev.parameters}
        overall, _, mapped, breakdown = compute_pmo_8param_score(param_scores)
        ev.delivery_timeliness_score = mapped["delivery_timeliness_score"]
        ev.quality_ownership_score = mapped["quality_ownership_score"]
        ev.scrum_eod_discipline_score = mapped["scrum_eod_discipline_score"]
        ev.blocker_management_score = mapped["blocker_management_score"]
        ev.overall_pmo_score = overall
        ev.score_breakdown = breakdown
    else:
        overall, breakdown = compute_pmo_evaluation_score(
            ev.delivery_timeliness_score,
            ev.quality_ownership_score,
            ev.scrum_eod_discipline_score,
            ev.blocker_management_score,
        )
        ev.overall_pmo_score = overall
        ev.score_breakdown = breakdown

    ev.reviewer_id = current_user.id

    log_audit(db, action="UPDATE_PMO_EVALUATION", entity_type="pmo_evaluation", entity_id=ev.id, user=current_user, details={"overall_pmo_score": ev.overall_pmo_score}, request=request)
    db.commit()
    db.refresh(ev)
    return _pmo_to_out(ev, _emps_map(db), _users_map(db))


@router.post("/pmo-evaluations/{eval_id}/decision", response_model=PmoEvaluationOut)
def decide_pmo_evaluation(
    eval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    ev = db.get(PmoEvaluation, eval_id)
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PMO evaluation not found.")
    ensure_employee_access(db, current_user, ev.employee_id)
    if ev.approval_status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This PMO evaluation is already approved and locked. Reopen is not permitted.",
        )
    if payload.decision == "rejected" and not (payload.remarks or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason is required so the reviewer can act on it.",
        )
    if payload.decision == "flagged" and not (payload.remarks or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Flagging an evaluation requires a remark.",
        )
    if payload.decision == "approved":
        if ev.reviewer_id == current_user.id:
            log_audit(
                db,
                action="SELF_APPROVAL_WARNING",
                entity_type="pmo_evaluation",
                entity_id=ev.id,
                user=current_user,
                details={"note": "Approver is the same user who prepared the evaluation."},
                request=request,
            )
        ev.approval_status = "approved"
        ev.approved_by = current_user.id
        ev.approved_at = datetime.now(timezone.utc)
        ev.rejection_reason = None
        if payload.remarks:
            ev.pmo_remarks = payload.remarks
    else:
        ev.approval_status = "rejected"
        ev.approved_by = None
        ev.approved_at = None
        ev.rejection_reason = payload.remarks

    log_audit(
        db,
        action="DECIDE_PMO_EVALUATION",
        entity_type="pmo_evaluation",
        entity_id=ev.id,
        user=current_user,
        details={"decision": ev.approval_status},
        request=request,
    )
    db.commit()
    db.refresh(ev)
    if ev.approval_status == "approved":
        record_event(db, current_user, "pmo_evaluation_submitted", "pmo_evaluation", ev.id)
    return _pmo_to_out(ev, _emps_map(db), _users_map(db))


# ==================== DAILY PERFORMANCE MONITORING ====================


@router.post("/daily/compute")
def run_daily_compute(
    payload: DailyComputeRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    employee_ids = payload.employee_ids
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        employee_ids = [eid for eid in employee_ids if eid in allowed] if employee_ids else (list(allowed) or [-1])
    records = compute_daily_performance(db, payload.record_date, employee_ids)
    log_audit(
        db,
        action="COMPUTE_DAILY_PERFORMANCE",
        entity_type="daily_performance",
        user=current_user,
        details={"record_date": payload.record_date.isoformat(), "records_computed": len(records)},
        request=request,
    )
    db.commit()
    return {"record_date": payload.record_date.isoformat(), "computed_count": len(records)}


@router.get("/daily")
def list_daily_records(
    record_date: date | None = None,
    department: str | None = None,
    exceptions_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    use_date = record_date or date.today()
    q = db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == use_date)
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        q = q.filter(DailyPerformanceRecord.employee_id.in_(allowed)) if allowed else q.filter(
            DailyPerformanceRecord.employee_id == -1
        )

    emps = _emps_map(db)
    users = _users_map(db)
    rows = q.all()

    out = []
    for r in rows:
        emp = emps.get(r.employee_id)
        if not emp:
            continue
        if department and emp.department != department:
            continue
        if exceptions_only and not r.discrepancies:
            continue
        out.append({
            "id": r.id,
            "employee_id": r.employee_id,
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "department": emp.department,
            "team_name": emp.team_name,
            "record_date": r.record_date.isoformat(),
            "attendance_status": r.attendance_status,
            "scrum_submitted": bool(r.scrum_submitted),
            "eod_submitted": bool(r.eod_submitted),
            "has_blocker": bool(r.has_blocker),
            "hr_daily_score": r.hr_daily_score,
            "pmo_daily_score": r.pmo_daily_score,
            "composite_daily_score": r.composite_daily_score,
            "discrepancies": r.discrepancies or [],
            "task_summary": r.task_summary or {},
            "score_breakdown": r.score_breakdown or {},
            "hr_approval_status": r.hr_approval_status,
            "hr_reviewer_name": users[r.hr_reviewer_id].full_name if r.hr_reviewer_id in users else None,
            "hr_comment": r.hr_comment,
            "pmo_approval_status": r.pmo_approval_status,
            "pmo_reviewer_name": users[r.pmo_reviewer_id].full_name if r.pmo_reviewer_id in users else None,
            "pmo_comment": r.pmo_comment,
        })

    # Exception-first ordering so management immediately sees items needing attention in 10-15 min
    def _cockpit_sort_key(x: dict) -> tuple[int, float]:
        discrepancies: list = x.get("discrepancies") or []
        return (-len(discrepancies), float(x.get("composite_daily_score") or 0.0))

    out.sort(key=_cockpit_sort_key)
    return out


@router.get("/daily/cockpit")
def get_daily_cockpit(
    record_date: date | None = None,
    project_name: str | None = None,
    employee_id: int | None = None,
    department: str | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    """Comprehensive Prompt 8 Daily Management Cockpit with 9 exception categories & summary counts."""
    use_date = record_date or date.today()
    pm_scope = scoped_employee_ids(db, current_user)
    emp_query = db.query(Employee).filter(Employee.status != "inactive")
    if pm_scope is not None:
        emp_query = emp_query.filter(Employee.id.in_(pm_scope)) if pm_scope else emp_query.filter(Employee.id == -1)
    all_emps = emp_query.all()
    emps = {e.id: e for e in all_emps}
    users = _users_map(db)

    # Filter employee set
    scoped_emp_ids = set(emps.keys())
    if department:
        scoped_emp_ids = {eid for eid in scoped_emp_ids if emps[eid].department == department}
    if employee_id:
        scoped_emp_ids = scoped_emp_ids & {employee_id}

    all_tasks = db.query(Task).all()
    scrum_day = db.query(ScrumEntry).filter(ScrumEntry.entry_date == use_date).all()
    eod_day = db.query(EodSubmission).filter(EodSubmission.eod_date == use_date).all()
    hrms_day = db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.attendance_date == use_date).all()
    assignments = db.query(EmployeeProjectAssignment).filter(EmployeeProjectAssignment.is_active.is_(True)).all()
    projects_tbl = {p.id: p.name for p in db.query(Project).all()}

    if project_name:
        p_norm = project_name.strip().lower()
        proj_emp_ids: set[int] = set()
        for t in all_tasks:
            if t.project_name and p_norm in t.project_name.lower():
                proj_emp_ids.add(t.employee_id)
        for s in scrum_day:
            if s.employee_id and s.project_name and p_norm in s.project_name.lower():
                proj_emp_ids.add(s.employee_id)
        for e in eod_day:
            if e.employee_id and e.project_name and p_norm in e.project_name.lower():
                proj_emp_ids.add(e.employee_id)
        for a in assignments:
            pname = projects_tbl.get(a.project_id, "")
            if pname and p_norm in pname.lower():
                proj_emp_ids.add(a.employee_id)
        scoped_emp_ids = scoped_emp_ids & proj_emp_ids

    daily_rows = db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == use_date).all()
    daily_by_emp = {r.employee_id: r for r in daily_rows if r.employee_id in scoped_emp_ids}

    scrum_by_emp = {s.employee_id: s for s in scrum_day if s.employee_id in scoped_emp_ids}
    eod_by_emp = {e.employee_id: e for e in eod_day if e.employee_id in scoped_emp_ids}
    hrms_by_emp = {h.employee_id: h for h in hrms_day if h.employee_id in scoped_emp_ids}

    # 1. Missing EOD
    missing_eod = []
    for eid in sorted(scoped_emp_ids):
        h = hrms_by_emp.get(eid)
        if h and h.status in ("on_leave", "holiday", "weekend", "absent"):
            continue
        if eid not in eod_by_emp:
            missing_eod.append({
                "employee_id": eid,
                "employee_code": emps[eid].employee_code,
                "employee_name": emps[eid].full_name,
                "department": emps[eid].department,
                "attendance_status": h.status if h else "unknown",
            })

    # 2. Late EOD submissions
    late_eod = []
    for e in eod_day:
        if e.employee_id not in scoped_emp_ids:
            continue
        submitted_date = e.created_at.date() if e.created_at else use_date
        if submitted_date > e.eod_date or e.review_status == "flagged":
            emp = emps.get(e.employee_id)
            late_eod.append({
                "eod_id": e.id,
                "employee_id": e.employee_id,
                "employee_name": emp.full_name if emp else e.raw_author,
                "eod_date": e.eod_date.isoformat(),
                "submitted_at": e.created_at.isoformat() if e.created_at else None,
                "review_status": e.review_status,
            })

    # 3. Tasks delayed
    tasks_delayed = []
    for t in all_tasks:
        if t.employee_id not in scoped_emp_ids:
            continue
        if project_name and project_name.strip().lower() not in (t.project_name or "").lower():
            continue
        if t.due_date and t.due_date < use_date and t.status not in ("completed", "cancelled"):
            emp = emps.get(t.employee_id)
            tasks_delayed.append({
                "task_id": t.id,
                "task_code": t.task_code,
                "title": t.title,
                "project_name": t.project_name,
                "employee_name": emp.full_name if emp else "Unknown",
                "due_date": t.due_date.isoformat(),
                "days_overdue": (use_date - t.due_date).days,
                "priority": t.priority,
            })

    # 4. New blockers & 8. Unresolved escalations
    all_blockers = db.query(Blocker).order_by(Blocker.reported_date.desc()).all()
    new_blockers = []
    unresolved_escalations = []
    for b in all_blockers:
        if pm_scope is not None and not b.employee_id:
            continue
        if b.employee_id and b.employee_id not in scoped_emp_ids:
            continue
        emp = emps.get(b.employee_id) if b.employee_id else None
        item = {
            "blocker_id": b.id,
            "employee_id": b.employee_id,
            "employee_name": emp.full_name if emp else "Unmatched",
            "title": b.title,
            "description": b.description,
            "severity": b.severity,
            "status": b.status,
            "source_type": b.source_type,
            "reported_date": b.reported_date.isoformat(),
        }
        if b.reported_date == use_date:
            new_blockers.append(item)
        if b.status in ("open", "escalated") and (b.status == "escalated" or b.severity in ("high", "critical") or b.reported_date < use_date):
            unresolved_escalations.append(item)

    # 5. Unassigned tasks (unlinked project or critical backlog + unmatched Scrum/EOD)
    unassigned_tasks = []
    for t in all_tasks:
        if t.employee_id in scoped_emp_ids and t.project_id is None and t.status == "backlog":
            unassigned_tasks.append({
                "type": "task_unlinked_project",
                "task_code": t.task_code,
                "title": t.title,
                "employee_name": emps[t.employee_id].full_name if t.employee_id in emps else "-",
            })
    if pm_scope is None:
        for s in scrum_day:
            if s.employee_id is None:
                unassigned_tasks.append({"type": "unmatched_scrum", "title": s.raw_employee_name, "employee_name": "Unmatched"})
        for e in eod_day:
            if e.employee_id is None:
                unassigned_tasks.append({"type": "unmatched_eod", "title": e.raw_author, "employee_name": "Unmatched"})

    # 6. Resource allocation issues (only evaluated when project assignments exist or >100% / 0%)
    alloc_by_emp: dict[int, float] = {}
    for a in assignments:
        alloc_by_emp[a.employee_id] = alloc_by_emp.get(a.employee_id, 0.0) + a.allocation_pct
    resource_allocation_issues = []
    if assignments:
        for eid in sorted(scoped_emp_ids):
            tot = round(alloc_by_emp.get(eid, 0.0), 1)
            if tot > 100.0 or tot == 0.0:
                resource_allocation_issues.append({
                    "employee_id": eid,
                    "employee_name": emps[eid].full_name,
                    "department": emps[eid].department,
                    "total_allocation_pct": tot,
                    "issue": "overallocated" if tot > 100.0 else "unallocated",
                })

    # 7. HRMS attendance discrepancies
    hrms_discrepancies = []
    for eid in sorted(scoped_emp_ids):
        h = hrms_by_emp.get(eid)
        if not h:
            hrms_discrepancies.append({
                "employee_id": eid,
                "employee_name": emps[eid].full_name,
                "issue": "MISSING_HRMS",
                "detail": "No HRMS attendance record uploaded for date",
            })
        elif h.is_late or h.status == "absent" or (h.status in ("absent", "on_leave") and (eid in eod_by_emp or eid in scrum_by_emp)):
            issue = "EOD_OR_SCRUM_WHILE_ABSENT" if (h.status in ("absent", "on_leave") and (eid in eod_by_emp or eid in scrum_by_emp)) else ("LATE_CHECKIN" if h.is_late else "ABSENT")
            hrms_discrepancies.append({
                "employee_id": eid,
                "employee_name": emps[eid].full_name,
                "issue": issue,
                "detail": f"Status={h.status}, In={h.check_in.strftime('%H:%M') if h.check_in else '-'}, Late={h.late_minutes}m",
            })

    # 9. Scrum vs EOD mismatches
    scrum_vs_eod_mismatches = []
    for eid in sorted(scoped_emp_ids):
        scrum_rec: ScrumEntry | None = scrum_by_emp.get(eid)
        eod_rec: EodSubmission | None = eod_by_emp.get(eid)
        hrms_rec: HrmsAttendanceRecord | None = hrms_by_emp.get(eid)
        mismatch_reasons = []
        if scrum_rec and not eod_rec and scrum_rec.attendance_flag != "on_leave":
            mismatch_reasons.append("Scrum submitted without EOD")
        elif eod_rec and not scrum_rec:
            mismatch_reasons.append("EOD submitted without Scrum")
        if scrum_rec and hrms_rec and scrum_rec.attendance_flag == "on_leave" and hrms_rec.status in ("present", "wfh"):
            mismatch_reasons.append("Scrum marked On Leave vs HRMS Present")
        if mismatch_reasons:
            scrum_vs_eod_mismatches.append({
                "employee_id": eid,
                "employee_name": emps[eid].full_name,
                "reasons": mismatch_reasons,
            })

    # Batches & Data Import Errors for date
    batches_day = db.query(UploadBatch).filter(UploadBatch.report_date == use_date).all()
    data_import_errors = sum(len(b.error_details or []) + (b.unmatched_records or 0) for b in batches_day)
    total_records_processed = len(daily_rows) + len(scrum_day) + len(hrms_day) + len(eod_day)

    # Filtered daily records list
    records_out = []
    for r in daily_by_emp.values():
        emp = emps[r.employee_id]
        if status_filter == "exceptions_only" and not r.discrepancies:
            continue
        if status_filter == "pending" and r.hr_approval_status != "pending" and r.pmo_approval_status != "pending":
            continue
        if status_filter == "approved" and not (r.hr_approval_status == "approved" and r.pmo_approval_status == "approved"):
            continue
        if status_filter == "flagged" and r.hr_approval_status != "flagged" and r.pmo_approval_status != "flagged":
            continue
        records_out.append({
            "id": r.id,
            "employee_id": r.employee_id,
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "department": emp.department,
            "team_name": emp.team_name,
            "record_date": r.record_date.isoformat(),
            "attendance_status": r.attendance_status,
            "scrum_submitted": bool(r.scrum_submitted),
            "eod_submitted": bool(r.eod_submitted),
            "has_blocker": bool(r.has_blocker),
            "hr_daily_score": r.hr_daily_score,
            "pmo_daily_score": r.pmo_daily_score,
            "composite_daily_score": r.composite_daily_score,
            "discrepancies": r.discrepancies or [],
            "task_summary": r.task_summary or {},
            "hr_approval_status": r.hr_approval_status,
            "hr_reviewer_name": users[r.hr_reviewer_id].full_name if r.hr_reviewer_id in users else None,
            "hr_comment": r.hr_comment,
            "pmo_approval_status": r.pmo_approval_status,
            "pmo_reviewer_name": users[r.pmo_reviewer_id].full_name if r.pmo_reviewer_id in users else None,
            "pmo_comment": r.pmo_comment,
        })
    def _records_sort_key(x: dict) -> tuple[int, float]:
        discrepancies: list = x.get("discrepancies") or []
        return (-len(discrepancies), float(x.get("composite_daily_score") or 0.0))

    records_out.sort(key=_records_sort_key)

    records_requiring_review = sum(
        1 for r in daily_by_emp.values()
        if r.discrepancies or r.hr_approval_status != "approved" or r.pmo_approval_status != "approved"
    )
    critical_delivery_issues = len(tasks_delayed) + sum(1 for b in new_blockers + unresolved_escalations if b["severity"] in ("high", "critical"))
    pending_actions = (
        sum(1 for r in daily_by_emp.values() if r.hr_approval_status == "pending" or r.pmo_approval_status == "pending")
        + len(unassigned_tasks)
        + len(unresolved_escalations)
    )

    project_options = sorted({
        *(p for p in projects_tbl.values() if p),
        *(t.project_name for t in all_tasks if t.project_name),
        *(s.project_name for s in scrum_day if s.project_name),
        *(e.project_name for e in eod_day if e.project_name),
    })

    return {
        "record_date": use_date.isoformat(),
        "summary": {
            "total_records_processed": total_records_processed,
            "records_requiring_review": records_requiring_review,
            "critical_delivery_issues": critical_delivery_issues,
            "pending_actions": pending_actions,
            "data_import_errors": data_import_errors,
        },
        "exceptions": {
            "missing_eod": missing_eod,
            "late_eod_submissions": late_eod,
            "tasks_delayed": tasks_delayed,
            "new_blockers": new_blockers,
            "unassigned_tasks": unassigned_tasks,
            "resource_allocation_issues": resource_allocation_issues,
            "hrms_attendance_discrepancies": hrms_discrepancies,
            "unresolved_escalations": unresolved_escalations,
            "scrum_vs_eod_mismatches": scrum_vs_eod_mismatches,
        },
        "records": records_out,
        "filter_options": {
            "projects": project_options,
            "departments": sorted({e.department for e in all_emps if e.department}),
            "employees": [{"id": e.id, "employee_code": e.employee_code, "full_name": e.full_name} for e in all_emps],
        },
    }


@router.get("/daily/{record_id}/evidence")
def get_daily_evidence(
    record_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.get(DailyPerformanceRecord, record_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Daily record not found.")

    emp = db.get(Employee, rec.employee_id)
    ensure_employee_access(db, current_user, rec.employee_id)

    hrms = db.get(HrmsAttendanceRecord, rec.hrms_record_id) if rec.hrms_record_id else None
    scrum = db.get(ScrumEntry, rec.scrum_entry_id) if rec.scrum_entry_id else None
    eod = db.get(EodSubmission, rec.eod_submission_id) if rec.eod_submission_id else None
    tasks = db.query(Task).filter(Task.employee_id == rec.employee_id).all()

    return {
        "record": {
            "id": rec.id,
            "record_date": rec.record_date.isoformat(),
            "employee_name": emp.full_name if emp else None,
            "employee_code": emp.employee_code if emp else None,
            "hr_daily_score": rec.hr_daily_score,
            "pmo_daily_score": rec.pmo_daily_score,
            "composite_daily_score": rec.composite_daily_score,
            "discrepancies": rec.discrepancies,
            "score_breakdown": rec.score_breakdown,
            "hr_approval_status": rec.hr_approval_status,
            "hr_comment": rec.hr_comment,
            "pmo_approval_status": rec.pmo_approval_status,
            "pmo_comment": rec.pmo_comment,
        },
        "hrms": {
            "id": hrms.id,
            "status": hrms.status,
            "check_in": hrms.check_in.strftime("%H:%M") if hrms and hrms.check_in else None,
            "check_out": hrms.check_out.strftime("%H:%M") if hrms and hrms.check_out else None,
            "work_hours": hrms.work_hours,
            "late_minutes": hrms.late_minutes,
            "leave_type": hrms.leave_type,
            "remarks": hrms.remarks,
        } if hrms else None,
        "scrum": {
            "id": scrum.id,
            "yesterday_work": scrum.yesterday_work,
            "today_plan": scrum.today_plan,
            "blockers": scrum.blockers,
            "has_blocker": scrum.has_blocker,
        } if scrum else None,
        "eod": {
            "id": eod.id,
            "completed_tasks": eod.completed_tasks,
            "planned_next": eod.planned_next,
            "blockers": eod.blockers,
            "hours_logged": eod.hours_logged,
            "review_status": eod.review_status,
        } if eod else None,
        "tasks": [
            {
                "id": t.id,
                "task_code": t.task_code,
                "title": t.title,
                "status": t.status,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "priority": t.priority,
            }
            for t in tasks[:12]
        ],
    }


@router.post("/daily/{record_id}/hr-review")
def review_daily_hr(
    record_id: int,
    payload: DailyReviewRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    rec = db.get(DailyPerformanceRecord, record_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Daily record not found.")

    rec.hr_approval_status = payload.status
    rec.hr_reviewer_id = current_user.id
    rec.hr_reviewed_at = datetime.now(timezone.utc)
    rec.hr_comment = payload.comment

    log_audit(
        db,
        action="DAILY_HR_REVIEW",
        entity_type="daily_performance",
        entity_id=rec.id,
        user=current_user,
        details={"status": payload.status, "comment": payload.comment},
        request=request,
    )
    db.commit()
    record_event(db, current_user, "daily_reviewed", "daily_record", rec.id)
    return {"message": "HR daily review saved.", "hr_approval_status": rec.hr_approval_status}


@router.post("/daily/{record_id}/pmo-review")
def review_daily_pmo(
    record_id: int,
    payload: DailyReviewRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    rec = db.get(DailyPerformanceRecord, record_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Daily record not found.")
    ensure_employee_access(db, current_user, rec.employee_id)

    rec.pmo_approval_status = payload.status
    rec.pmo_reviewer_id = current_user.id
    rec.pmo_reviewed_at = datetime.now(timezone.utc)
    rec.pmo_comment = payload.comment

    log_audit(
        db,
        action="DAILY_PMO_REVIEW",
        entity_type="daily_performance",
        entity_id=rec.id,
        user=current_user,
        details={"status": payload.status, "comment": payload.comment},
        request=request,
    )
    db.commit()
    record_event(db, current_user, "daily_reviewed", "daily_record", rec.id)
    return {"message": "PMO daily review saved.", "pmo_approval_status": rec.pmo_approval_status}


@router.post("/daily/bulk-approve")
def bulk_approve_clean_daily(
    record_date: date,
    domain: str,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    if domain not in ("hr", "pmo"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="domain must be 'hr' or 'pmo'.")
    if domain == "hr" and current_user.role not in ("super_admin", "hr"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only HR or Super Admin can bulk-approve HR daily records.")
    if domain == "pmo" and current_user.role not in ("super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a Project Manager or Super Admin can bulk-approve PMO daily records.")

    rows = db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == record_date).all()
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        rows = [r for r in rows if r.employee_id in allowed]
    now = datetime.now(timezone.utc)
    approved_count = 0
    for r in rows:
        if r.discrepancies:
            continue
        if domain == "hr" and r.hr_approval_status == "pending":
            r.hr_approval_status = "approved"
            r.hr_reviewer_id = current_user.id
            r.hr_reviewed_at = now
            approved_count += 1
        elif domain == "pmo" and r.pmo_approval_status == "pending":
            r.pmo_approval_status = "approved"
            r.pmo_reviewer_id = current_user.id
            r.pmo_reviewed_at = now
            approved_count += 1

    log_audit(
        db,
        action=f"BULK_APPROVE_DAILY_{domain.upper()}",
        entity_type="daily_performance",
        user=current_user,
        details={"record_date": record_date.isoformat(), "approved_count": approved_count},
        request=request,
    )
    db.commit()
    if approved_count:
        record_event(db, current_user, "daily_reviewed", "daily_bulk", 0)
    return {"approved_count": approved_count, "domain": domain, "record_date": record_date.isoformat()}


# ==================== MONTHLY PERFORMANCE EVALUATION ====================


@router.post("/monthly/generate")
def run_monthly_generation(
    payload: MonthlyGenerateRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    employee_ids = payload.employee_ids
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        employee_ids = [eid for eid in employee_ids if eid in allowed] if employee_ids else (list(allowed) or [-1])
    rows = generate_monthly_evaluations(db, payload.period_month, employee_ids)
    log_audit(
        db,
        action="GENERATE_MONTHLY_EVALUATIONS",
        entity_type="monthly_evaluation",
        user=current_user,
        details={"period_month": payload.period_month, "count": len(rows)},
        request=request,
    )
    db.commit()
    return {"period_month": payload.period_month, "generated_count": len(rows)}


@router.get("/monthly")
def list_monthly_evaluations(
    period_month: str | None = None,
    department: str | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(MonthlyEvaluation)
    allowed = scoped_employee_ids(db, current_user)
    if allowed is not None:
        q = q.filter(MonthlyEvaluation.employee_id.in_(allowed)) if allowed else q.filter(MonthlyEvaluation.employee_id == -1)
    if period_month:
        q = q.filter(MonthlyEvaluation.period_month == period_month)
    if status_filter:
        q = q.filter(MonthlyEvaluation.status == status_filter)

    emps = _emps_map(db)
    users = _users_map(db)
    out = []
    for m in q.order_by(MonthlyEvaluation.period_month.desc(), MonthlyEvaluation.overall_score.desc()).all():
        emp = emps.get(m.employee_id)
        if not emp:
            continue
        if department and emp.department != department:
            continue
        out.append({
            "id": m.id,
            "employee_id": m.employee_id,
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "department": emp.department,
            "period_month": m.period_month,
            "working_days_count": m.working_days_count,
            "present_days_count": m.present_days_count,
            "late_days_count": m.late_days_count,
            "absent_days_count": m.absent_days_count,
            "leave_days_count": m.leave_days_count,
            "scrum_compliance_pct": m.scrum_compliance_pct,
            "eod_compliance_pct": m.eod_compliance_pct,
            "tasks_assigned_count": m.tasks_assigned_count,
            "tasks_completed_count": m.tasks_completed_count,
            "tasks_on_time_pct": m.tasks_on_time_pct,
            "hr_computed_score": m.hr_computed_score,
            "hr_final_score": m.hr_final_score,
            "hr_approval_status": m.hr_approval_status,
            "hr_reviewer_name": users[m.hr_reviewer_id].full_name if m.hr_reviewer_id in users else None,
            "hr_approved_at": m.hr_approved_at.isoformat() if m.hr_approved_at else None,
            "hr_remarks": m.hr_remarks,
            "pmo_computed_score": m.pmo_computed_score,
            "pmo_final_score": m.pmo_final_score,
            "pmo_approval_status": m.pmo_approval_status,
            "pmo_reviewer_name": users[m.pmo_reviewer_id].full_name if m.pmo_reviewer_id in users else None,
            "pmo_approved_at": m.pmo_approved_at.isoformat() if m.pmo_approved_at else None,
            "pmo_remarks": m.pmo_remarks,
            "management_approval_status": m.management_approval_status,
            "management_reviewer_name": users[m.management_reviewer_id].full_name if m.management_reviewer_id in users else None,
            "management_approved_at": m.management_approved_at.isoformat() if m.management_approved_at else None,
            "management_remarks": m.management_remarks,
            "overall_score": m.overall_score,
            "performance_band": m.performance_band,
            "status": m.status,
            "evidence_snapshot": m.evidence_snapshot or {},
        })
    return out


@router.post("/monthly/{monthly_id}/hr-approve")
def approve_monthly_hr(
    monthly_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "hr")),
    db: Session = Depends(get_db),
):
    me = db.get(MonthlyEvaluation, monthly_id)
    if not me:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monthly evaluation not found.")
    if me.hr_approval_status in ("approved", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"HR decision already recorded as '{me.hr_approval_status}'. Regenerate the monthly cycle to reopen.",
        )
    if payload.decision == "rejected" and not (payload.remarks or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="HR rejection requires remarks.")

    if payload.override_score is not None:
        me.hr_final_score = round(payload.override_score, 2)
    me.hr_remarks = payload.remarks
    me.hr_reviewer_id = current_user.id
    me.hr_approval_status = "approved" if payload.decision == "approved" else "rejected"
    me.hr_approved_at = datetime.now(timezone.utc) if payload.decision == "approved" else None
    recalculate_monthly_composite(db, me)

    log_audit(
        db,
        action="MONTHLY_HR_DECISION",
        entity_type="monthly_evaluation",
        entity_id=me.id,
        user=current_user,
        details={"decision": me.hr_approval_status, "hr_final_score": me.hr_final_score, "status": me.status},
        request=request,
    )
    db.commit()
    if payload.decision == "approved":
        record_event(db, current_user, "monthly_gate_approved", "monthly_hr", me.id)
    return {"message": "HR monthly decision recorded.", "status": me.status, "overall_score": me.overall_score}


@router.post("/monthly/{monthly_id}/pmo-approve")
def approve_monthly_pmo(
    monthly_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    me = db.get(MonthlyEvaluation, monthly_id)
    if not me:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monthly evaluation not found.")
    ensure_employee_access(db, current_user, me.employee_id)
    if me.pmo_approval_status in ("approved", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"PMO decision already recorded as '{me.pmo_approval_status}'. Regenerate the monthly cycle to reopen.",
        )
    if payload.decision == "rejected" and not (payload.remarks or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="PMO rejection requires remarks.")
    if me.hr_approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="PMO sign-off is blocked until HR approval is complete. HR must review this monthly evaluation first.",
        )

    if payload.override_score is not None:
        me.pmo_final_score = round(payload.override_score, 2)
    me.pmo_remarks = payload.remarks
    me.pmo_reviewer_id = current_user.id
    me.pmo_approval_status = "approved" if payload.decision == "approved" else "rejected"
    me.pmo_approved_at = datetime.now(timezone.utc) if payload.decision == "approved" else None
    recalculate_monthly_composite(db, me)

    log_audit(
        db,
        action="MONTHLY_PMO_DECISION",
        entity_type="monthly_evaluation",
        entity_id=me.id,
        user=current_user,
        details={"decision": me.pmo_approval_status, "pmo_final_score": me.pmo_final_score, "status": me.status},
        request=request,
    )
    db.commit()
    if payload.decision == "approved":
        record_event(db, current_user, "monthly_gate_approved", "monthly_pmo", me.id)
    return {"message": "PMO monthly decision recorded.", "status": me.status, "overall_score": me.overall_score}


@router.post("/monthly/{monthly_id}/management-approve")
def approve_monthly_management(
    monthly_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    me = db.get(MonthlyEvaluation, monthly_id)
    if not me:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monthly evaluation not found.")
    if me.management_approval_status in ("approved", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Management decision already recorded as '{me.management_approval_status}'.",
        )
    if me.hr_approval_status != "approved" or me.pmo_approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Management sign-off is blocked until both HR and PMO approvals are complete.",
        )
    if payload.decision == "rejected" and not (payload.remarks or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Management rejection requires remarks.")

    me.management_remarks = payload.remarks
    me.management_reviewer_id = current_user.id
    me.management_approval_status = "approved" if payload.decision == "approved" else "rejected"
    me.management_approved_at = datetime.now(timezone.utc) if payload.decision == "approved" else None
    if payload.decision != "approved":
        me.status = "needs_revision"
    else:
        recalculate_monthly_composite(db, me)
        me.status = "finalized"

    log_audit(
        db,
        action="MONTHLY_MANAGEMENT_DECISION",
        entity_type="monthly_evaluation",
        entity_id=me.id,
        user=current_user,
        details={"decision": me.management_approval_status, "status": me.status, "remarks": payload.remarks},
        request=request,
    )
    db.commit()
    if payload.decision == "approved":
        record_event(db, current_user, "monthly_gate_approved", "monthly_management", me.id)
    return {
        "message": "Management monthly decision recorded.",
        "management_approval_status": me.management_approval_status,
        "status": me.status,
        "overall_score": me.overall_score,
    }
