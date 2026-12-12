"""Traceable Daily & Monthly Performance Scoring Engine."""

from calendar import monthrange
from datetime import date, datetime, timezone
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.evaluation import (
    DailyPerformanceRecord,
    HrEvaluation,
    MonthlyEvaluation,
    PmoEvaluation,
)
from app.models.operations import PerformanceEvidence
from app.models.task import Task
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry
from app.services.settings_service import get_float_setting, get_settings_map

WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

HR_PARAMETERS_META: list[dict] = [
    {
        "key": "authority",
        "label": "Authority",
        "guideline": "Evaluate policy implementation, decision ownership and fair handling of responsibilities.",
        "evidence_source": "Reviewer documented observations & policy records (manual review required)",
    },
    {
        "key": "punctuality",
        "label": "Punctuality",
        "guideline": "Use verified attendance records and HRMS data.",
        "evidence_source": "Verified HRMS Attendance records",
    },
    {
        "key": "responsiveness",
        "label": "Responsiveness",
        "guideline": "Measure documented response time to employee and management requests.",
        "evidence_source": "Documented request & response logs (manual review required)",
    },
    {
        "key": "leave_management",
        "label": "Leave Management",
        "guideline": "Measure leave record accuracy, timely approvals and coordination.",
        "evidence_source": "Leave Records & HRMS Leave sync",
    },
    {
        "key": "people_conflict_management",
        "label": "People Conflict Management",
        "guideline": "Measure documented complaint handling, follow-up and resolution.",
        "evidence_source": "Documented complaint & resolution notes (manual review required)",
    },
    {
        "key": "workplace_behaviour",
        "label": "Workplace Behaviour",
        "guideline": "Use documented professional conduct, communication and fairness observations.",
        "evidence_source": "Documented conduct observations (manual review required)",
    },
]
HR_PARAM_LABELS: dict[str, str] = {p["key"]: p["label"] for p in HR_PARAMETERS_META}


def compute_hr_6param_score(param_scores: dict[str, float]) -> tuple[float, float, dict, dict]:
    """Compute 1-5 rating average and 0-100 equivalent score from the 6 reviewer-entered HR parameters."""
    vals = [float(param_scores[k]) for k in HR_PARAM_LABELS if k in param_scores]
    avg_5 = round(sum(vals) / len(vals), 2) if vals else 0.0
    overall_100 = round((avg_5 / 5.0) * 100.0, 2)
    mapped_legacy = {
        "attendance_score": round((float(param_scores.get("authority", avg_5)) / 5.0) * 100.0, 2),
        "punctuality_score": round((float(param_scores.get("punctuality", avg_5)) / 5.0) * 100.0, 2),
        "leave_compliance_score": round((float(param_scores.get("leave_management", avg_5)) / 5.0) * 100.0, 2),
        "conduct_engagement_score": round(
            (
                (
                    float(param_scores.get("responsiveness", avg_5))
                    + float(param_scores.get("people_conflict_management", avg_5))
                    + float(param_scores.get("workplace_behaviour", avg_5))
                )
                / 3.0
                / 5.0
            )
            * 100.0,
            2,
        ),
    }
    breakdown = {
        "scale": "1-5",
        "formula": "mean(authority, punctuality, responsiveness, leave_management, people_conflict_management, workplace_behaviour) / 5 * 100",
        "overall_rating_5": avg_5,
        "overall_hr_score": overall_100,
        "parameters_1_to_5": param_scores,
    }
    return overall_100, avg_5, mapped_legacy, breakdown


PMO_PARAMETERS_META: list[dict] = [
    {
        "key": "daily_scrum_management",
        "label": "Daily Scrum Management",
        "guideline": "Check whether daily scrum activities and follow-ups are managed.",
        "default_expected": "100% Scrum updates logged with timely follow-ups.",
    },
    {
        "key": "scrum_eod_submission",
        "label": "Scrum EOD Submission",
        "guideline": "Measure submission completeness and punctuality.",
        "default_expected": "Complete, verified EOD submissions on all working days.",
    },
    {
        "key": "adhoc_management",
        "label": "Adhoc Management",
        "guideline": "Measure handling of unexpected work and urgent requirements.",
        "default_expected": "Adhocs/hurdles documented and triaged without derailing sprint commitments.",
    },
    {
        "key": "task_switching_management",
        "label": "Task Switching Management",
        "guideline": "Measure priority changes, reassignment and communication.",
        "default_expected": "Smooth priority handoffs with clear status updates.",
    },
    {
        "key": "resource_allocation",
        "label": "Resource Allocation",
        "guideline": "Measure workload distribution and resource utilization.",
        "default_expected": "Balanced project allocation (80-100%) without overload or idle gaps.",
    },
    {
        "key": "delivery_time_response",
        "label": "Delivery Time Response",
        "guideline": "Measure commitment tracking, delay communication and escalation.",
        "default_expected": ">=90% on-time delivery with proactive delay escalation.",
    },
    {
        "key": "quality_of_work",
        "label": "Quality of Work",
        "guideline": "Measure defects, rework and accepted deliverables.",
        "default_expected": "First-pass deliverable acceptance with minimal rework.",
    },
    {
        "key": "overall_work_performance",
        "label": "Overall Work Performance",
        "guideline": "Measure ownership, task completion and execution.",
        "default_expected": "Consistent ownership and end-to-end execution of assigned work.",
    },
]
PMO_PARAM_LABELS: dict[str, str] = {p["key"]: p["label"] for p in PMO_PARAMETERS_META}


def compute_pmo_8param_score(param_scores: dict[str, float]) -> tuple[float, float, dict, dict]:
    """Compute 1-5 rating average and 0-100 equivalent score from the 8 reviewer-entered PMO parameters."""
    vals = [float(param_scores[k]) for k in PMO_PARAM_LABELS if k in param_scores]
    avg_5 = round(sum(vals) / len(vals), 2) if vals else 0.0
    overall_100 = round((avg_5 / 5.0) * 100.0, 2)
    mapped_legacy = {
        "delivery_timeliness_score": round(
            ((float(param_scores.get("delivery_time_response", avg_5)) + float(param_scores.get("overall_work_performance", avg_5))) / 2.0 / 5.0) * 100.0,
            2,
        ),
        "quality_ownership_score": round(
            ((float(param_scores.get("quality_of_work", avg_5)) + float(param_scores.get("resource_allocation", avg_5))) / 2.0 / 5.0) * 100.0,
            2,
        ),
        "scrum_eod_discipline_score": round(
            ((float(param_scores.get("daily_scrum_management", avg_5)) + float(param_scores.get("scrum_eod_submission", avg_5))) / 2.0 / 5.0) * 100.0,
            2,
        ),
        "blocker_management_score": round(
            ((float(param_scores.get("adhoc_management", avg_5)) + float(param_scores.get("task_switching_management", avg_5))) / 2.0 / 5.0) * 100.0,
            2,
        ),
    }
    breakdown = {
        "scale": "1-5",
        "formula": "mean(8 PMO parameters) / 5 * 100",
        "overall_rating_5": avg_5,
        "overall_pmo_score": overall_100,
        "parameters_1_to_5": param_scores,
    }
    return overall_100, avg_5, mapped_legacy, breakdown


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, val)), 2)


def _performance_band(score: float) -> str:
    if score >= 90:
        return "outstanding"
    if score >= 80:
        return "exceeds_expectations"
    if score >= 65:
        return "meets_expectations"
    return "needs_improvement"


def _is_working_day(target_date: date, settings_map: dict[str, str]) -> bool:
    raw = settings_map.get("working_days", "mon,tue,wed,thu,fri")
    allowed = {x.strip().lower() for x in raw.split(",") if x.strip()}
    return WEEKDAY_NAMES[target_date.weekday()] in allowed


def compute_hr_evaluation_score(
    attendance_score: float,
    punctuality_score: float,
    leave_compliance_score: float,
    conduct_engagement_score: float,
) -> tuple[float, dict]:
    """Compute weighted HR evaluation score with breakdown."""
    overall = round(
        attendance_score * 0.35
        + punctuality_score * 0.25
        + leave_compliance_score * 0.20
        + conduct_engagement_score * 0.20,
        2,
    )
    breakdown = {
        "formula": "0.35*attendance + 0.25*punctuality + 0.20*leave_compliance + 0.20*conduct",
        "components": {
            "attendance_score": attendance_score,
            "punctuality_score": punctuality_score,
            "leave_compliance_score": leave_compliance_score,
            "conduct_engagement_score": conduct_engagement_score,
        },
        "overall_hr_score": overall,
    }
    return overall, breakdown


def compute_pmo_evaluation_score(
    delivery_timeliness_score: float,
    quality_ownership_score: float,
    scrum_eod_discipline_score: float,
    blocker_management_score: float,
) -> tuple[float, dict]:
    """Compute weighted PMO evaluation score with breakdown."""
    overall = round(
        delivery_timeliness_score * 0.35
        + quality_ownership_score * 0.25
        + scrum_eod_discipline_score * 0.25
        + blocker_management_score * 0.15,
        2,
    )
    breakdown = {
        "formula": "0.35*delivery + 0.25*quality + 0.25*scrum_eod + 0.15*blocker_mgmt",
        "components": {
            "delivery_timeliness_score": delivery_timeliness_score,
            "quality_ownership_score": quality_ownership_score,
            "scrum_eod_discipline_score": scrum_eod_discipline_score,
            "blocker_management_score": blocker_management_score,
        },
        "overall_pmo_score": overall,
    }
    return overall, breakdown


def compute_daily_performance(
    db: Session,
    target_date: date,
    employee_ids: list[int] | None = None,
) -> list[DailyPerformanceRecord]:
    """Synthesize daily performance records for active employees from HRMS, Scrum, EOD, and Task evidence."""
    raw_settings = get_settings_map(db)
    settings: dict[str, str] = {k: (v if isinstance(v, str) else str(v)) for k, v in raw_settings.items()}
    hr_weight = get_float_setting(raw_settings, "hr_weight_pct", 40.0)
    pmo_weight = get_float_setting(raw_settings, "pmo_weight_pct", 60.0)
    total_w = hr_weight + pmo_weight if (hr_weight + pmo_weight) > 0 else 100.0

    hr_att_w = get_float_setting(raw_settings, "hr_attendance_weight", 50.0)
    hr_pun_w = get_float_setting(raw_settings, "hr_punctuality_weight", 30.0)
    hr_cmp_w = get_float_setting(raw_settings, "hr_compliance_weight", 20.0)
    hr_sub_sum = (hr_att_w + hr_pun_w + hr_cmp_w) or 100.0

    pmo_scrum_w = get_float_setting(raw_settings, "pmo_scrum_weight", 25.0)
    pmo_eod_w = get_float_setting(raw_settings, "pmo_eod_weight", 35.0)
    pmo_del_w = get_float_setting(raw_settings, "pmo_delivery_weight", 40.0)
    pmo_sub_sum = (pmo_scrum_w + pmo_eod_w + pmo_del_w) or 100.0
    blocker_penalty = get_float_setting(raw_settings, "blocker_penalty_points", 5.0)

    is_workday = _is_working_day(target_date, settings)

    emp_q = db.query(Employee).filter(Employee.status != "inactive")
    if employee_ids:
        emp_q = emp_q.filter(Employee.id.in_(employee_ids))
    employees = emp_q.order_by(Employee.employee_code).all()

    results: list[DailyPerformanceRecord] = []

    for emp in employees:
        hrms = (
            db.query(HrmsAttendanceRecord)
            .filter(
                HrmsAttendanceRecord.employee_id == emp.id,
                HrmsAttendanceRecord.attendance_date == target_date,
            )
            .order_by(HrmsAttendanceRecord.id.desc())
            .first()
        )
        scrum = (
            db.query(ScrumEntry)
            .filter(
                ScrumEntry.employee_id == emp.id,
                ScrumEntry.entry_date == target_date,
            )
            .order_by(ScrumEntry.id.desc())
            .first()
        )
        eod = (
            db.query(EodSubmission)
            .filter(
                EodSubmission.employee_id == emp.id,
                EodSubmission.eod_date == target_date,
            )
            .order_by(EodSubmission.id.desc())
            .first()
        )

        emp_tasks = db.query(Task).filter(Task.employee_id == emp.id).all()
        active_tasks = [t for t in emp_tasks if t.status in ("backlog", "in_progress", "in_review", "blocked")]
        overdue_tasks = [
            t for t in active_tasks if t.due_date is not None and t.due_date < target_date
        ]
        blocked_tasks = [t for t in emp_tasks if t.status == "blocked"]
        completed_today = [
            t
            for t in emp_tasks
            if t.status == "completed" and t.completed_at is not None and t.completed_at.date() == target_date
        ]

        discrepancies: list[str] = []
        att_status = hrms.status if hrms else ("missing" if is_workday else "weekend")

        # --- HR Daily Score Calculation ---
        if att_status in ("present", "wfh"):
            hr_att_sub = 100.0
            hr_pun_sub = max(0.0, 100.0 - (hrms.late_minutes * 1.0)) if (hrms and hrms.is_late) else 100.0
            hr_cmp_sub = 100.0
            if hrms and hrms.is_late:
                discrepancies.append("LATE_CHECKIN")
        elif att_status == "half_day":
            hr_att_sub = 65.0
            hr_pun_sub = max(0.0, 100.0 - (hrms.late_minutes * 1.0)) if (hrms and hrms.is_late) else 90.0
            hr_cmp_sub = 90.0
        elif att_status == "on_leave":
            has_leave_type = bool(hrms and hrms.leave_type)
            hr_att_sub = 90.0 if has_leave_type else 70.0
            hr_pun_sub = 100.0
            hr_cmp_sub = 100.0 if has_leave_type else 70.0
        elif att_status in ("holiday", "weekend"):
            hr_att_sub = 100.0
            hr_pun_sub = 100.0
            hr_cmp_sub = 100.0
        elif att_status == "absent":
            hr_att_sub = 0.0
            hr_pun_sub = 0.0
            hr_cmp_sub = 30.0
            discrepancies.append("UNREPORTED_ABSENCE")
        else:  # missing HRMS
            hr_att_sub = 50.0
            hr_pun_sub = 50.0
            hr_cmp_sub = 50.0
            if is_workday:
                discrepancies.append("MISSING_HRMS")

        if att_status in ("absent", "on_leave") and (eod is not None or scrum is not None):
            discrepancies.append("EOD_OR_SCRUM_WHILE_ABSENT")
            hr_cmp_sub = max(0.0, hr_cmp_sub - 20.0)

        hr_daily_score = _clamp(
            (hr_att_sub * hr_att_w + hr_pun_sub * hr_pun_w + hr_cmp_sub * hr_cmp_w) / hr_sub_sum
        )

        # --- PMO Daily Score Calculation ---
        working_presence = att_status in ("present", "wfh", "half_day", "missing") and is_workday
        scrum_submitted = scrum is not None
        eod_submitted = eod is not None
        has_blocker = bool((scrum and scrum.has_blocker) or (eod and eod.blockers) or blocked_tasks)

        if working_presence:
            pmo_scrum_sub = 100.0 if scrum_submitted else 0.0
            if not scrum_submitted:
                discrepancies.append("MISSING_SCRUM")

            if eod_submitted:
                if eod is not None and eod.review_status == "flagged":
                    pmo_eod_sub = 60.0
                else:
                    pmo_eod_sub = 100.0
            else:
                pmo_eod_sub = 0.0
                discrepancies.append("MISSING_EOD")
        else:
            # Non-working / leave / holiday / absent: do not penalize PMO submission metrics separately
            pmo_scrum_sub = 100.0 if att_status in ("on_leave", "holiday", "weekend") else 40.0
            pmo_eod_sub = 100.0 if att_status in ("on_leave", "holiday", "weekend") else 40.0

        pmo_del_sub = 100.0 - min(50.0, len(overdue_tasks) * 15.0)
        if completed_today and all(t.is_on_time is not False for t in completed_today):
            pmo_del_sub = min(100.0, pmo_del_sub + 5.0)

        if overdue_tasks:
            discrepancies.append("OVERDUE_TASKS")
        if has_blocker:
            discrepancies.append("ACTIVE_BLOCKER")

        raw_pmo_score = (
            pmo_scrum_sub * pmo_scrum_w + pmo_eod_sub * pmo_eod_w + pmo_del_sub * pmo_del_w
        ) / pmo_sub_sum
        if has_blocker and blocked_tasks:
            raw_pmo_score -= blocker_penalty

        pmo_daily_score = _clamp(raw_pmo_score)

        composite = _clamp((hr_daily_score * hr_weight + pmo_daily_score * pmo_weight) / total_w)

        task_summary = {
            "active_count": len(active_tasks),
            "overdue_count": len(overdue_tasks),
            "blocked_count": len(blocked_tasks),
            "completed_today_count": len(completed_today),
            "overdue_task_ids": [t.id for t in overdue_tasks],
        }
        score_breakdown = {
            "weights": {"hr_weight_pct": hr_weight, "pmo_weight_pct": pmo_weight},
            "hr": {
                "attendance_sub": hr_att_sub,
                "punctuality_sub": hr_pun_sub,
                "compliance_sub": hr_cmp_sub,
                "late_minutes": hrms.late_minutes if hrms else 0,
                "hrms_record_id": hrms.id if hrms else None,
            },
            "pmo": {
                "scrum_sub": pmo_scrum_sub,
                "eod_sub": pmo_eod_sub,
                "delivery_sub": pmo_del_sub,
                "blocker_penalty_applied": blocker_penalty if (has_blocker and blocked_tasks) else 0.0,
                "scrum_entry_id": scrum.id if scrum else None,
                "eod_submission_id": eod.id if eod else None,
            },
        }

        existing = (
            db.query(DailyPerformanceRecord)
            .filter(
                DailyPerformanceRecord.employee_id == emp.id,
                DailyPerformanceRecord.record_date == target_date,
            )
            .first()
        )
        if existing and (
            existing.hr_approval_status == "approved" or existing.pmo_approval_status == "approved"
        ):
            # Signed-off records are immutable: never silently rescore values
            # under an approval. Reviewers must explicitly reopen the record.
            results.append(existing)
            continue
        if existing:
            rec = existing
        else:
            rec = DailyPerformanceRecord(employee_id=emp.id, record_date=target_date)
            db.add(rec)

        rec.hrms_record_id = hrms.id if hrms else None
        rec.scrum_entry_id = scrum.id if scrum else None
        rec.eod_submission_id = eod.id if eod else None
        rec.attendance_status = att_status
        rec.scrum_submitted = scrum_submitted
        rec.eod_submitted = eod_submitted
        rec.has_blocker = has_blocker
        rec.hr_daily_score = hr_daily_score
        rec.pmo_daily_score = pmo_daily_score
        rec.composite_daily_score = composite
        rec.discrepancies = discrepancies
        rec.score_breakdown = score_breakdown
        rec.task_summary = task_summary
        db.flush()

        # Refresh traceable PerformanceEvidence rows for this employee + date
        db.query(PerformanceEvidence).filter(
            PerformanceEvidence.employee_id == emp.id,
            PerformanceEvidence.evidence_date == target_date,
        ).delete(synchronize_session=False)
        period_m = target_date.strftime("%Y-%m")
        if hrms:
            db.add(
                PerformanceEvidence(
                    employee_id=emp.id,
                    domain="hr",
                    evidence_date=target_date,
                    period_month=period_m,
                    source_table="hrms_attendance_records",
                    source_id=hrms.id,
                    summary=f"HRMS attendance: {hrms.status} (late {hrms.late_minutes}m)",
                    score_impact=hr_daily_score,
                    daily_record_id=rec.id,
                )
            )
        if scrum:
            db.add(
                PerformanceEvidence(
                    employee_id=emp.id,
                    domain="pmo",
                    evidence_date=target_date,
                    period_month=period_m,
                    source_table="scrum_entries",
                    source_id=scrum.id,
                    summary=f"Daily Scrum submitted (blocker={scrum.has_blocker})",
                    score_impact=pmo_daily_score,
                    daily_record_id=rec.id,
                )
            )
        if eod:
            db.add(
                PerformanceEvidence(
                    employee_id=emp.id,
                    domain="pmo",
                    evidence_date=target_date,
                    period_month=period_m,
                    source_table="eod_submissions",
                    source_id=eod.id,
                    summary=f"EOD submitted ({eod.review_status}, hours={eod.hours_logged})",
                    score_impact=pmo_daily_score,
                    daily_record_id=rec.id,
                )
            )
        results.append(rec)

    db.commit()
    for r in results:
        db.refresh(r)
    return results


def _month_bounds(period_month: str) -> tuple[date, date]:
    year, month = map(int, period_month.split("-"))
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def generate_monthly_evaluations(
    db: Session,
    period_month: str,
    employee_ids: list[int] | None = None,
) -> list[MonthlyEvaluation]:
    """Generate or refresh traceable Monthly Evaluations from daily records, HRMS, Scrum, EOD, and Tasks."""
    settings_map = get_settings_map(db)
    hr_weight = get_float_setting(settings_map, "hr_weight_pct", 40.0)
    pmo_weight = get_float_setting(settings_map, "pmo_weight_pct", 60.0)
    total_w = hr_weight + pmo_weight if (hr_weight + pmo_weight) > 0 else 100.0

    start_date, end_date = _month_bounds(period_month)

    emp_q = db.query(Employee).filter(Employee.status != "inactive")
    if employee_ids:
        emp_q = emp_q.filter(Employee.id.in_(employee_ids))
    employees = emp_q.order_by(Employee.employee_code).all()

    results: list[MonthlyEvaluation] = []

    for emp in employees:
        daily_rows = (
            db.query(DailyPerformanceRecord)
            .filter(
                DailyPerformanceRecord.employee_id == emp.id,
                and_(
                    DailyPerformanceRecord.record_date >= start_date,
                    DailyPerformanceRecord.record_date <= end_date,
                ),
            )
            .order_by(DailyPerformanceRecord.record_date)
            .all()
        )
        hrms_rows = (
            db.query(HrmsAttendanceRecord)
            .filter(
                HrmsAttendanceRecord.employee_id == emp.id,
                and_(
                    HrmsAttendanceRecord.attendance_date >= start_date,
                    HrmsAttendanceRecord.attendance_date <= end_date,
                ),
            )
            .all()
        )
        scrum_rows = (
            db.query(ScrumEntry)
            .filter(
                ScrumEntry.employee_id == emp.id,
                and_(
                    ScrumEntry.entry_date >= start_date,
                    ScrumEntry.entry_date <= end_date,
                ),
            )
            .all()
        )
        eod_rows = (
            db.query(EodSubmission)
            .filter(
                EodSubmission.employee_id == emp.id,
                and_(
                    EodSubmission.eod_date >= start_date,
                    EodSubmission.eod_date <= end_date,
                ),
            )
            .all()
        )
        emp_tasks = db.query(Task).filter(Task.employee_id == emp.id).all()
        month_tasks = [
            t
            for t in emp_tasks
            if (t.due_date and start_date <= t.due_date <= end_date)
            or (t.completed_at and start_date <= t.completed_at.date() <= end_date)
            or t.status in ("in_progress", "in_review", "blocked")
        ]

        working_days_count = sum(
            1 for r in hrms_rows if r.status not in ("holiday", "weekend")
        ) or sum(1 for d in daily_rows if d.attendance_status not in ("holiday", "weekend"))
        present_days_count = sum(1 for r in hrms_rows if r.status in ("present", "wfh", "half_day"))
        late_days_count = sum(1 for r in hrms_rows if r.is_late)
        absent_days_count = sum(1 for r in hrms_rows if r.status == "absent")
        leave_days_count = sum(1 for r in hrms_rows if r.status == "on_leave")

        denom_presence = max(1, present_days_count or working_days_count)
        scrum_pct = _clamp((len({s.entry_date for s in scrum_rows}) / denom_presence) * 100.0) if (scrum_rows or working_days_count) else 0.0
        eod_pct = _clamp((len({e.eod_date for e in eod_rows}) / denom_presence) * 100.0) if (eod_rows or working_days_count) else 0.0

        tasks_assigned = len(month_tasks)
        completed_tasks = [t for t in month_tasks if t.status == "completed"]
        tasks_completed = len(completed_tasks)
        on_time_tasks = [t for t in completed_tasks if t.is_on_time is not False]
        tasks_on_time_pct = _clamp((len(on_time_tasks) / tasks_completed) * 100.0) if tasks_completed else (100.0 if tasks_assigned == 0 else 50.0)

        # Latest approved standalone HR & PMO evaluations for this month
        approved_hr = (
            db.query(HrEvaluation)
            .filter(
                HrEvaluation.employee_id == emp.id,
                HrEvaluation.period_month == period_month,
                HrEvaluation.approval_status == "approved",
            )
            .order_by(HrEvaluation.id.desc())
            .first()
        )
        approved_pmo = (
            db.query(PmoEvaluation)
            .filter(
                PmoEvaluation.employee_id == emp.id,
                PmoEvaluation.period_month == period_month,
                PmoEvaluation.approval_status == "approved",
            )
            .order_by(PmoEvaluation.id.desc())
            .first()
        )

        if daily_rows:
            hr_computed = round(sum(d.hr_daily_score for d in daily_rows) / len(daily_rows), 2)
            pmo_computed = round(sum(d.pmo_daily_score for d in daily_rows) / len(daily_rows), 2)
        else:
            att_rate = (present_days_count / max(1, working_days_count)) * 100.0 if working_days_count else 0.0
            punct_rate = max(0.0, 100.0 - late_days_count * 10.0) if present_days_count else 0.0
            hr_computed = _clamp(att_rate * 0.65 + punct_rate * 0.35) if hrms_rows else 0.0
            pmo_computed = _clamp(scrum_pct * 0.25 + eod_pct * 0.35 + tasks_on_time_pct * 0.40) if (scrum_rows or eod_rows or month_tasks) else 0.0

        if approved_hr:
            hr_computed = approved_hr.overall_hr_score
        if approved_pmo:
            pmo_computed = approved_pmo.overall_pmo_score

        existing = (
            db.query(MonthlyEvaluation)
            .filter(
                MonthlyEvaluation.employee_id == emp.id,
                MonthlyEvaluation.period_month == period_month,
            )
            .first()
        )
        if existing and existing.management_approval_status == "approved":
            # Management sign-off is terminal; regeneration must never mutate it.
            results.append(existing)
            continue
        if existing:
            me = existing
            # Regeneration explicitly reopens rejected gates (the API tells users
            # to regenerate before retrying a rejected approval).
            if me.hr_approval_status == "rejected":
                me.hr_approval_status = "pending"
                me.hr_reviewer_id = None
                me.hr_approved_at = None
                me.hr_remarks = None
            if me.pmo_approval_status == "rejected":
                me.pmo_approval_status = "pending"
                me.pmo_reviewer_id = None
                me.pmo_approved_at = None
                me.pmo_remarks = None
            if me.management_approval_status == "rejected":
                me.management_approval_status = "pending"
                me.management_reviewer_id = None
                me.management_approved_at = None
                me.management_remarks = None
        else:
            me = MonthlyEvaluation(employee_id=emp.id, period_month=period_month)
            db.add(me)

        me.working_days_count = working_days_count
        me.present_days_count = present_days_count
        me.late_days_count = late_days_count
        me.absent_days_count = absent_days_count
        me.leave_days_count = leave_days_count
        me.scrum_compliance_pct = scrum_pct
        me.eod_compliance_pct = eod_pct
        me.tasks_assigned_count = tasks_assigned
        me.tasks_completed_count = tasks_completed
        me.tasks_on_time_pct = tasks_on_time_pct

        me.hr_computed_score = hr_computed
        if me.hr_approval_status != "approved":
            me.hr_final_score = hr_computed
        if approved_hr:
            me.hr_evaluation_id = approved_hr.id

        me.pmo_computed_score = pmo_computed
        if me.pmo_approval_status != "approved":
            me.pmo_final_score = pmo_computed
        if approved_pmo:
            me.pmo_evaluation_id = approved_pmo.id

        me.overall_score = _clamp((me.hr_final_score * hr_weight + me.pmo_final_score * pmo_weight) / total_w)
        me.performance_band = _performance_band(me.overall_score)

        # Status calculation (management decision wins over the earlier gates)
        if me.management_approval_status == "rejected":
            me.status = "needs_revision"
        elif me.management_approval_status == "approved":
            me.status = "finalized"
        elif me.hr_approval_status == "approved" and me.pmo_approval_status == "approved":
            me.status = "finalized"
        elif me.hr_approval_status == "approved":
            me.status = "hr_approved"
        elif me.pmo_approval_status == "approved":
            me.status = "pmo_approved"
        else:
            me.status = "draft"

        me.evidence_snapshot = {
            "weights": {"hr_weight_pct": hr_weight, "pmo_weight_pct": pmo_weight},
            "daily_record_ids": [d.id for d in daily_rows],
            "hrms_record_ids": [h.id for h in hrms_rows],
            "scrum_entry_ids": [s.id for s in scrum_rows],
            "eod_submission_ids": [e.id for e in eod_rows],
            "task_ids": [t.id for t in month_tasks],
            "approved_hr_eval_id": approved_hr.id if approved_hr else None,
            "approved_pmo_eval_id": approved_pmo.id if approved_pmo else None,
        }
        results.append(me)

    db.commit()
    for r in results:
        db.refresh(r)
    return results


def recalculate_monthly_composite(db: Session, me: MonthlyEvaluation) -> None:
    """Recompute composite score and status after HR or PMO approval/override."""
    settings_map = get_settings_map(db)
    hr_weight = get_float_setting(settings_map, "hr_weight_pct", 40.0)
    pmo_weight = get_float_setting(settings_map, "pmo_weight_pct", 60.0)
    total_w = hr_weight + pmo_weight if (hr_weight + pmo_weight) > 0 else 100.0

    me.overall_score = _clamp((me.hr_final_score * hr_weight + me.pmo_final_score * pmo_weight) / total_w)
    me.performance_band = _performance_band(me.overall_score)

    if me.hr_approval_status == "approved" and me.pmo_approval_status == "approved":
        me.status = "finalized"
    elif me.hr_approval_status == "approved":
        me.status = "hr_approved"
    elif me.pmo_approval_status == "approved":
        me.status = "pmo_approved"
    else:
        me.status = "draft"
    me.updated_at = datetime.now(timezone.utc)
