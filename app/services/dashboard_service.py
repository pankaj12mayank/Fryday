"""Aggregation services for Overview, HR Dashboard, PMO Dashboard, and Employee 360 Dashboard."""

from collections import defaultdict
from datetime import date, timedelta
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.evaluation import (
    DailyPerformanceRecord,
    HrEvaluation,
    MonthlyEvaluation,
    PmoEvaluation,
)
from app.models.task import Task
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry, UploadBatch
from app.models.system import AuditLog


def _scope_query(query, column, employee_ids: set[int] | None):
    """Apply a PM employee scope to a query; ``None`` means unrestricted."""
    if employee_ids is None:
        return query
    if not employee_ids:
        return query.filter(column == -1)
    return query.filter(column.in_(employee_ids))


def get_overview_dashboard(db: Session, target_date: date, employee_ids: set[int] | None = None) -> dict:
    all_employees = _scope_query(db.query(Employee), Employee.id, employee_ids).all()
    active_employees = [e for e in all_employees if e.status != "inactive"]
    total_employees = len(all_employees)
    total_active = len(active_employees)
    month_str = target_date.strftime("%Y-%m")
    emp_map = {e.id: e for e in all_employees}

    daily_rows = _scope_query(
        db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == target_date),
        DailyPerformanceRecord.employee_id,
        employee_ids,
    ).all()
    hrms_today = _scope_query(
        db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.attendance_date == target_date),
        HrmsAttendanceRecord.employee_id,
        employee_ids,
    ).all()
    scrum_today_rows = _scope_query(
        db.query(ScrumEntry).filter(ScrumEntry.entry_date == target_date),
        ScrumEntry.employee_id,
        employee_ids,
    ).all()
    eod_today_rows = _scope_query(
        db.query(EodSubmission).filter(EodSubmission.eod_date == target_date),
        EodSubmission.employee_id,
        employee_ids,
    ).all()
    all_tasks = _scope_query(db.query(Task), Task.employee_id, employee_ids).all()

    unmatched_scrum = _scope_query(
        db.query(ScrumEntry).filter(ScrumEntry.match_status == "unmatched"), ScrumEntry.employee_id, employee_ids
    ).count()
    unmatched_hrms = _scope_query(
        db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.match_status == "unmatched"),
        HrmsAttendanceRecord.employee_id,
        employee_ids,
    ).count()
    unmatched_eod = _scope_query(
        db.query(EodSubmission).filter(EodSubmission.match_status == "unmatched"), EodSubmission.employee_id, employee_ids
    ).count()

    present_today = sum(1 for d in daily_rows if d.attendance_status in ("present", "wfh", "half_day"))
    scrum_today = len(scrum_today_rows)
    eod_today = len(eod_today_rows)
    eod_emp_ids = {e.employee_id for e in eod_today_rows if e.employee_id}
    if daily_rows:
        missing_eod_today = sum(1 for d in daily_rows if not d.eod_submitted and d.attendance_status not in ("on_leave", "holiday", "weekend"))
    else:
        missing_eod_today = max(0, total_active - len(eod_emp_ids))

    late_today = sum(1 for h in hrms_today if h.is_late)
    delayed_tasks = [t for t in all_tasks if t.due_date and t.due_date < target_date and t.status not in ("completed", "cancelled")]
    blocked_tasks = [t for t in all_tasks if t.status == "blocked"]
    open_blockers = (
        sum(1 for s in scrum_today_rows if s.has_blocker)
        + sum(1 for e in eod_today_rows if e.blockers)
        + len(blocked_tasks)
    )

    exceptions_today = sum(1 for d in daily_rows if d.discrepancies)
    pending_hr_daily = sum(1 for d in daily_rows if d.hr_approval_status == "pending")
    pending_pmo_daily = sum(1 for d in daily_rows if d.pmo_approval_status == "pending")

    avg_hr = round(sum(d.hr_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else 0.0
    avg_pmo = round(sum(d.pmo_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else 0.0
    avg_comp = round(sum(d.composite_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else 0.0

    # Monthly HR & PMO Overviews
    monthly_rows = _scope_query(
        db.query(MonthlyEvaluation).filter(MonthlyEvaluation.period_month == month_str),
        MonthlyEvaluation.employee_id,
        employee_ids,
    ).all()
    hr_monthly_overview = {
        "period_month": month_str,
        "evaluated_count": len(monthly_rows),
        "avg_score": round(sum(m.hr_final_score for m in monthly_rows) / len(monthly_rows), 1) if monthly_rows else avg_hr,
        "approved_count": sum(1 for m in monthly_rows if m.hr_approval_status == "approved"),
        "pending_count": sum(1 for m in monthly_rows if m.hr_approval_status != "approved"),
    }
    pmo_monthly_overview = {
        "period_month": month_str,
        "evaluated_count": len(monthly_rows),
        "avg_score": round(sum(m.pmo_final_score for m in monthly_rows) / len(monthly_rows), 1) if monthly_rows else avg_pmo,
        "approved_count": sum(1 for m in monthly_rows if m.pmo_approval_status == "approved"),
        "pending_count": sum(1 for m in monthly_rows if m.pmo_approval_status != "approved"),
    }

    # Employees requiring attention (from daily discrepancies, late, missing EOD, blockers, overdue tasks)
    delayed_by_emp: dict[int, int] = defaultdict(int)
    for t in delayed_tasks:
        delayed_by_emp[t.employee_id] += 1

    attention_list = []
    if daily_rows:
        for d in daily_rows:
            reasons = list(d.discrepancies or [])
            if delayed_by_emp.get(d.employee_id, 0) > 0 and "OVERDUE_TASKS" not in reasons:
                reasons.append("OVERDUE_TASKS")
            if reasons or d.composite_daily_score < 70:
                emp = emp_map.get(d.employee_id)
                if emp:
                    attention_list.append({
                        "employee_id": emp.id,
                        "employee_code": emp.employee_code,
                        "employee_name": emp.full_name,
                        "department": emp.department,
                        "team_name": emp.team_name,
                        "hr_score": d.hr_daily_score,
                        "pmo_score": d.pmo_daily_score,
                        "composite_score": d.composite_daily_score,
                        "reasons": reasons or ["LOW_SCORE"],
                    })
        attention_list.sort(key=lambda x: (-len(x["reasons"]), x["composite_score"]))
    else:
        for emp in active_employees:
            reasons = []
            if emp.id not in eod_emp_ids:
                reasons.append("MISSING_EOD")
            if delayed_by_emp.get(emp.id, 0) > 0:
                reasons.append("OVERDUE_TASKS")
            if reasons:
                attention_list.append({
                    "employee_id": emp.id,
                    "employee_code": emp.employee_code,
                    "employee_name": emp.full_name,
                    "department": emp.department,
                    "team_name": emp.team_name,
                    "hr_score": None,
                    "pmo_score": None,
                    "composite_score": None,
                    "reasons": reasons,
                })

    # 14-day trend
    start_14 = target_date - timedelta(days=13)
    trend_rows = _scope_query(
        db.query(DailyPerformanceRecord).filter(
            and_(DailyPerformanceRecord.record_date >= start_14, DailyPerformanceRecord.record_date <= target_date)
        ),
        DailyPerformanceRecord.employee_id,
        employee_ids,
    ).all()
    by_day: dict[date, list[DailyPerformanceRecord]] = defaultdict(list)
    for r in trend_rows:
        by_day[r.record_date].append(r)

    trend = []
    for i in range(14):
        d = start_14 + timedelta(days=i)
        rows = by_day.get(d, [])
        trend.append(
            {
                "date": d.isoformat(),
                "hr_avg": round(sum(x.hr_daily_score for x in rows) / len(rows), 1) if rows else None,
                "pmo_avg": round(sum(x.pmo_daily_score for x in rows) / len(rows), 1) if rows else None,
                "composite_avg": round(sum(x.composite_daily_score for x in rows) / len(rows), 1) if rows else None,
            }
        )

    # Department breakdown
    dept_buckets: dict[str, list[DailyPerformanceRecord]] = defaultdict(list)
    for r in daily_rows:
        emp = emp_map.get(r.employee_id)
        if emp:
            dept_buckets[emp.department].append(r)

    departments = [
        {
            "department": dept,
            "headcount": sum(1 for e in active_employees if e.department == dept),
            "hr_avg": round(sum(x.hr_daily_score for x in rows) / len(rows), 1),
            "pmo_avg": round(sum(x.pmo_daily_score for x in rows) / len(rows), 1),
        }
        for dept, rows in sorted(dept_buckets.items())
    ]

    recent_batches = db.query(UploadBatch).order_by(UploadBatch.created_at.desc()).limit(6).all()
    recent_audit = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(8).all()
    monthly_pending = _scope_query(
        db.query(MonthlyEvaluation).filter(
            MonthlyEvaluation.period_month == month_str, MonthlyEvaluation.status != "finalized"
        ),
        MonthlyEvaluation.employee_id,
        employee_ids,
    ).count()

    return {
        "target_date": target_date.isoformat(),
        "period_month": month_str,
        "kpis": {
            "total_employees": total_employees,
            "total_active_employees": total_active,
            "daily_records_computed": len(daily_rows),
            "present_today": present_today,
            "scrum_submitted_today": scrum_today,
            "eod_submitted_today": eod_today,
            "missing_eod_today": missing_eod_today,
            "late_submissions_today": late_today,
            "open_blockers": open_blockers,
            "delayed_tasks": len(delayed_tasks),
            "exceptions_today": exceptions_today,
            "pending_hr_daily_approvals": pending_hr_daily,
            "pending_pmo_daily_approvals": pending_pmo_daily,
            "unmatched_queue_count": unmatched_scrum + unmatched_hrms + unmatched_eod,
            "monthly_pending_finalization": monthly_pending,
            "avg_hr_score": avg_hr,
            "avg_pmo_score": avg_pmo,
            "avg_composite_score": avg_comp,
        },
        "hr_monthly_overview": hr_monthly_overview,
        "pmo_monthly_overview": pmo_monthly_overview,
        "employees_requiring_attention": attention_list[:15],
        "trend_14d": trend,
        "department_scores": departments,
        "recent_batches": [
            {
                "id": b.id,
                "batch_type": b.batch_type,
                "report_date": b.report_date.isoformat(),
                "original_filename": b.original_filename,
                "status": b.status,
                "matched_records": b.matched_records,
                "unmatched_records": b.unmatched_records,
                "created_at": b.created_at.isoformat(),
            }
            for b in recent_batches
        ],
        "recent_activity": [
            {
                "id": a.id,
                "user_email": a.user_email,
                "user_role": a.user_role,
                "action": a.action,
                "entity_type": a.entity_type,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_audit
        ],
    }


def get_hr_dashboard(db: Session, target_date: date) -> dict:
    active_employees = db.query(Employee).filter(Employee.status != "inactive").all()
    emp_map = {e.id: e for e in active_employees}
    month_str = target_date.strftime("%Y-%m")

    hrms_today = (
        db.query(HrmsAttendanceRecord)
        .filter(HrmsAttendanceRecord.attendance_date == target_date)
        .all()
    )
    daily_today = (
        db.query(DailyPerformanceRecord)
        .filter(DailyPerformanceRecord.record_date == target_date)
        .all()
    )

    present_count = sum(1 for r in hrms_today if r.status in ("present", "wfh"))
    late_count = sum(1 for r in hrms_today if r.is_late)
    absent_count = sum(1 for r in hrms_today if r.status == "absent")
    leave_count = sum(1 for r in hrms_today if r.status == "on_leave")
    half_day_count = sum(1 for r in hrms_today if r.status == "half_day")

    pending_hr_daily = [d for d in daily_today if d.hr_approval_status == "pending"]
    flagged_hr_daily = [d for d in daily_today if d.hr_approval_status == "flagged" or any(x in d.discrepancies for x in ("LATE_CHECKIN", "UNREPORTED_ABSENCE", "MISSING_HRMS", "EOD_OR_SCRUM_WHILE_ABSENT"))]

    pending_hr_evals = (
        db.query(HrEvaluation)
        .filter(HrEvaluation.approval_status.in_(["draft", "submitted"]))
        .count()
    )
    pending_monthly_hr = (
        db.query(MonthlyEvaluation)
        .filter(MonthlyEvaluation.period_month == month_str, MonthlyEvaluation.hr_approval_status != "approved")
        .count()
    )

    # 14-day attendance chart
    start_14 = target_date - timedelta(days=13)
    hrms_14 = (
        db.query(HrmsAttendanceRecord)
        .filter(and_(HrmsAttendanceRecord.attendance_date >= start_14, HrmsAttendanceRecord.attendance_date <= target_date))
        .all()
    )
    by_day: dict[date, list[HrmsAttendanceRecord]] = defaultdict(list)
    for r in hrms_14:
        by_day[r.attendance_date].append(r)

    attendance_trend = []
    for i in range(14):
        d = start_14 + timedelta(days=i)
        rows = by_day.get(d, [])
        attendance_trend.append(
            {
                "date": d.isoformat(),
                "present": sum(1 for r in rows if r.status in ("present", "wfh", "half_day")),
                "late": sum(1 for r in rows if r.is_late),
                "absent": sum(1 for r in rows if r.status == "absent"),
                "on_leave": sum(1 for r in rows if r.status == "on_leave"),
            }
        )

    # Department HR score comparison
    dept_scores: dict[str, list[float]] = defaultdict(list)
    for record in daily_today:
        emp = emp_map.get(record.employee_id)
        if emp:
            dept_scores[emp.department].append(record.hr_daily_score)

    return {
        "target_date": target_date.isoformat(),
        "period_month": month_str,
        "kpis": {
            "active_headcount": len(active_employees),
            "present_today": present_count,
            "late_today": late_count,
            "absent_today": absent_count,
            "on_leave_today": leave_count,
            "half_day_today": half_day_count,
            "attendance_rate_pct": round((present_count / len(active_employees)) * 100, 1) if active_employees else 0.0,
            "pending_hr_daily_reviews": len(pending_hr_daily),
            "pending_hr_evaluations": pending_hr_evals,
            "pending_monthly_hr_approvals": pending_monthly_hr,
        },
        "attendance_trend": attendance_trend,
        "department_hr_scores": [
            {"department": k, "avg_score": round(sum(v) / len(v), 1)} for k, v in sorted(dept_scores.items())
        ],
        "action_queue": [
            {
                "daily_record_id": d.id,
                "employee_id": d.employee_id,
                "employee_name": emp_map[d.employee_id].full_name if d.employee_id in emp_map else "Unknown",
                "employee_code": emp_map[d.employee_id].employee_code if d.employee_id in emp_map else "",
                "department": emp_map[d.employee_id].department if d.employee_id in emp_map else "",
                "attendance_status": d.attendance_status,
                "hr_daily_score": d.hr_daily_score,
                "hr_approval_status": d.hr_approval_status,
                "discrepancies": d.discrepancies,
            }
            for d in (flagged_hr_daily or pending_hr_daily)[:20]
        ],
    }


def get_pmo_dashboard(db: Session, target_date: date, employee_ids: set[int] | None = None) -> dict:
    active_employees = _scope_query(
        db.query(Employee).filter(Employee.status != "inactive"), Employee.id, employee_ids
    ).all()
    emp_map = {e.id: e for e in active_employees}
    month_str = target_date.strftime("%Y-%m")

    daily_today = _scope_query(
        db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == target_date),
        DailyPerformanceRecord.employee_id,
        employee_ids,
    ).all()
    scrum_today = _scope_query(
        db.query(ScrumEntry).filter(ScrumEntry.entry_date == target_date), ScrumEntry.employee_id, employee_ids
    ).all()
    eod_today = _scope_query(
        db.query(EodSubmission).filter(EodSubmission.eod_date == target_date), EodSubmission.employee_id, employee_ids
    ).all()
    all_tasks = _scope_query(db.query(Task), Task.employee_id, employee_ids).all()

    overdue_tasks = [t for t in all_tasks if t.due_date and t.due_date < target_date and t.status not in ("completed", "cancelled")]
    blocked_tasks = [t for t in all_tasks if t.status == "blocked"]
    completed_tasks = [t for t in all_tasks if t.status == "completed"]
    on_time_count = sum(1 for t in completed_tasks if t.is_on_time is not False)
    on_time_rate = round((on_time_count / len(completed_tasks)) * 100, 1) if completed_tasks else 0.0

    pending_pmo_daily = sum(1 for d in daily_today if d.pmo_approval_status == "pending")
    pending_pmo_evals = _scope_query(
        db.query(PmoEvaluation).filter(PmoEvaluation.approval_status.in_(["draft", "submitted"])),
        PmoEvaluation.employee_id,
        employee_ids,
    ).count()
    pending_monthly_pmo = _scope_query(
        db.query(MonthlyEvaluation).filter(
            MonthlyEvaluation.period_month == month_str, MonthlyEvaluation.pmo_approval_status != "approved"
        ),
        MonthlyEvaluation.employee_id,
        employee_ids,
    ).count()

    # 14-day scrum & EOD compliance trend
    start_14 = target_date - timedelta(days=13)
    daily_14 = _scope_query(
        db.query(DailyPerformanceRecord).filter(
            and_(DailyPerformanceRecord.record_date >= start_14, DailyPerformanceRecord.record_date <= target_date)
        ),
        DailyPerformanceRecord.employee_id,
        employee_ids,
    ).all()
    by_day: dict[date, list[DailyPerformanceRecord]] = defaultdict(list)
    for r in daily_14:
        by_day[r.record_date].append(r)

    delivery_trend = []
    for i in range(14):
        d = start_14 + timedelta(days=i)
        rows = by_day.get(d, [])
        delivery_trend.append(
            {
                "date": d.isoformat(),
                "scrum_count": sum(1 for r in rows if r.scrum_submitted),
                "eod_count": sum(1 for r in rows if r.eod_submitted),
                "pmo_avg": round(sum(r.pmo_daily_score for r in rows) / len(rows), 1) if rows else 0.0,
            }
        )

    # Task distribution by status
    status_counts: dict[str, int] = defaultdict(int)
    for t in all_tasks:
        status_counts[t.status] += 1

    active_blockers = []
    for s in scrum_today:
        if s.has_blocker:
            active_blockers.append(
                {
                    "source": "scrum",
                    "employee_id": s.employee_id,
                    "employee_name": emp_map[s.employee_id].full_name if s.employee_id in emp_map else s.raw_employee_name,
                    "blocker_text": s.blockers,
                }
            )
    for e in eod_today:
        if e.blockers:
            active_blockers.append(
                {
                    "source": "eod",
                    "employee_id": e.employee_id,
                    "employee_name": emp_map[e.employee_id].full_name if e.employee_id in emp_map else e.raw_author,
                    "blocker_text": e.blockers,
                }
            )

    return {
        "target_date": target_date.isoformat(),
        "period_month": month_str,
        "kpis": {
            "active_headcount": len(active_employees),
            "scrum_entries_today": len(scrum_today),
            "eod_submissions_today": len(eod_today),
            "open_blockers": len(active_blockers) + len(blocked_tasks),
            "overdue_tasks": len(overdue_tasks),
            "total_tasks": len(all_tasks),
            "on_time_delivery_pct": on_time_rate,
            "pending_pmo_daily_reviews": pending_pmo_daily,
            "pending_pmo_evaluations": pending_pmo_evals,
            "pending_monthly_pmo_approvals": pending_monthly_pmo,
        },
        "delivery_trend": delivery_trend,
        "task_status_distribution": dict(status_counts),
        "active_blockers": active_blockers[:15],
        "overdue_task_list": [
            {
                "id": t.id,
                "task_code": t.task_code,
                "title": t.title,
                "project_name": t.project_name,
                "employee_name": emp_map[t.employee_id].full_name if t.employee_id in emp_map else "Unknown",
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "priority": t.priority,
                "status": t.status,
            }
            for t in overdue_tasks[:15]
        ],
    }


def get_employee_360_dashboard(db: Session, employee_id: int, period_month: str) -> dict | None:
    emp = db.get(Employee, employee_id)
    if not emp:
        return None

    year, month = map(int, period_month.split("-"))
    from calendar import monthrange

    start_date = date(year, month, 1)
    end_date = date(year, month, monthrange(year, month)[1])

    daily_rows = (
        db.query(DailyPerformanceRecord)
        .filter(
            DailyPerformanceRecord.employee_id == employee_id,
            and_(DailyPerformanceRecord.record_date >= start_date, DailyPerformanceRecord.record_date <= end_date),
        )
        .order_by(DailyPerformanceRecord.record_date)
        .all()
    )
    hrms_rows = (
        db.query(HrmsAttendanceRecord)
        .filter(
            HrmsAttendanceRecord.employee_id == employee_id,
            and_(HrmsAttendanceRecord.attendance_date >= start_date, HrmsAttendanceRecord.attendance_date <= end_date),
        )
        .order_by(HrmsAttendanceRecord.attendance_date.desc())
        .all()
    )
    scrum_rows = (
        db.query(ScrumEntry)
        .filter(
            ScrumEntry.employee_id == employee_id,
            and_(ScrumEntry.entry_date >= start_date, ScrumEntry.entry_date <= end_date),
        )
        .order_by(ScrumEntry.entry_date.desc())
        .all()
    )
    eod_rows = (
        db.query(EodSubmission)
        .filter(
            EodSubmission.employee_id == employee_id,
            and_(EodSubmission.eod_date >= start_date, EodSubmission.eod_date <= end_date),
        )
        .order_by(EodSubmission.eod_date.desc())
        .all()
    )
    tasks = db.query(Task).filter(Task.employee_id == employee_id).order_by(Task.created_at.desc()).all()
    hr_evals = (
        db.query(HrEvaluation)
        .filter(HrEvaluation.employee_id == employee_id)
        .order_by(HrEvaluation.evaluation_date.desc())
        .limit(12)
        .all()
    )
    pmo_evals = (
        db.query(PmoEvaluation)
        .filter(PmoEvaluation.employee_id == employee_id)
        .order_by(PmoEvaluation.evaluation_date.desc())
        .limit(12)
        .all()
    )
    monthly = (
        db.query(MonthlyEvaluation)
        .filter(MonthlyEvaluation.employee_id == employee_id, MonthlyEvaluation.period_month == period_month)
        .first()
    )
    monthly_history = (
        db.query(MonthlyEvaluation)
        .filter(MonthlyEvaluation.employee_id == employee_id)
        .order_by(MonthlyEvaluation.period_month.desc())
        .limit(12)
        .all()
    )

    hr_avg = round(sum(d.hr_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else (monthly.hr_final_score if monthly else 0.0)
    pmo_avg = round(sum(d.pmo_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else (monthly.pmo_final_score if monthly else 0.0)
    comp_avg = round(sum(d.composite_daily_score for d in daily_rows) / len(daily_rows), 2) if daily_rows else (monthly.overall_score if monthly else 0.0)

    completed = [t for t in tasks if t.status == "completed"]
    on_time_pct = round((sum(1 for t in completed if t.is_on_time is not False) / len(completed)) * 100, 1) if completed else 0.0

    att_breakdown: dict[str, int] = defaultdict(int)
    for h in hrms_rows:
        att_breakdown[h.status] += 1

    return {
        "employee": {
            "id": emp.id,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "email": emp.email,
            "department": emp.department,
            "designation": emp.designation,
            "team_name": emp.team_name,
            "status": emp.status,
            "joining_date": emp.joining_date.isoformat() if emp.joining_date else None,
        },
        "period_month": period_month,
        "summary": {
            "hr_score": monthly.hr_final_score if monthly else hr_avg,
            "pmo_score": monthly.pmo_final_score if monthly else pmo_avg,
            "overall_score": monthly.overall_score if monthly else comp_avg,
            "monthly_status": monthly.status if monthly else "not_generated",
            "attendance_days": sum(1 for h in hrms_rows if h.status in ("present", "wfh", "half_day")),
            "late_days": sum(1 for h in hrms_rows if h.is_late),
            "scrum_days": len({s.entry_date for s in scrum_rows}),
            "eod_days": len({e.eod_date for e in eod_rows}),
            "tasks_total": len(tasks),
            "tasks_completed": len(completed),
            "on_time_delivery_pct": on_time_pct,
        },
        "daily_trend": [
            {
                "date": d.record_date.isoformat(),
                "hr_score": d.hr_daily_score,
                "pmo_score": d.pmo_daily_score,
                "composite_score": d.composite_daily_score,
                "attendance_status": d.attendance_status,
                "scrum_submitted": bool(d.scrum_submitted),
                "eod_submitted": bool(d.eod_submitted),
                "discrepancies": d.discrepancies,
                "hr_approval_status": d.hr_approval_status,
                "pmo_approval_status": d.pmo_approval_status,
            }
            for d in daily_rows
        ],
        "attendance_breakdown": dict(att_breakdown),
        "tasks": [
            {
                "id": t.id,
                "task_code": t.task_code,
                "title": t.title,
                "project_name": t.project_name,
                "priority": t.priority,
                "status": t.status,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "is_on_time": t.is_on_time,
                "verification_status": t.verification_status,
            }
            for t in tasks
        ],
        "hr_evaluations": [
            {
                "id": h.id,
                "period_month": h.period_month,
                "evaluation_date": h.evaluation_date.isoformat(),
                "overall_hr_score": h.overall_hr_score,
                "approval_status": h.approval_status,
                "hr_remarks": h.hr_remarks,
            }
            for h in hr_evals
        ],
        "pmo_evaluations": [
            {
                "id": p.id,
                "period_month": p.period_month,
                "evaluation_date": p.evaluation_date.isoformat(),
                "overall_pmo_score": p.overall_pmo_score,
                "approval_status": p.approval_status,
                "pmo_remarks": p.pmo_remarks,
            }
            for p in pmo_evals
        ],
        "monthly_history": [
            {
                "period_month": m.period_month,
                "hr_final_score": m.hr_final_score,
                "pmo_final_score": m.pmo_final_score,
                "overall_score": m.overall_score,
                "status": m.status,
                "performance_band": m.performance_band,
            }
            for m in monthly_history
        ],
    }


def get_team_analytics(
    db: Session, period_month: str, department: str | None = None, employee_ids: set[int] | None = None
) -> dict:
    """Aggregate team and department HR + PMO analytics for a given month."""
    from calendar import monthrange

    year, month = map(int, period_month.split("-"))
    start_date = date(year, month, 1)
    end_date = date(year, month, monthrange(year, month)[1])

    emp_q = _scope_query(db.query(Employee).filter(Employee.status != "inactive"), Employee.id, employee_ids)
    if department:
        emp_q = emp_q.filter(Employee.department == department)
    employees = emp_q.all()
    emp_map = {e.id: e for e in employees}

    daily_rows = _scope_query(
        db.query(DailyPerformanceRecord).filter(
            and_(DailyPerformanceRecord.record_date >= start_date, DailyPerformanceRecord.record_date <= end_date)
        ),
        DailyPerformanceRecord.employee_id,
        employee_ids,
    ).all()
    monthly_rows = _scope_query(
        db.query(MonthlyEvaluation).filter(MonthlyEvaluation.period_month == period_month),
        MonthlyEvaluation.employee_id,
        employee_ids,
    ).all()
    all_tasks = _scope_query(db.query(Task), Task.employee_id, employee_ids).all()

    team_groups: dict[str, dict] = {}
    for emp in employees:
        team_label = f"{emp.department} / {emp.team_name}" if emp.team_name else emp.department
        if team_label not in team_groups:
            team_groups[team_label] = {
                "team_label": team_label,
                "department": emp.department,
                "team_name": emp.team_name or "General",
                "employee_ids": set(),
                "daily": [],
                "monthly": [],
                "tasks": [],
            }
        team_groups[team_label]["employee_ids"].add(emp.id)

    for d in daily_rows:
        emp = emp_map.get(d.employee_id)
        if not emp:
            continue
        lbl = f"{emp.department} / {emp.team_name}" if emp.team_name else emp.department
        if lbl in team_groups:
            team_groups[lbl]["daily"].append(d)

    for m in monthly_rows:
        emp = emp_map.get(m.employee_id)
        if not emp:
            continue
        lbl = f"{emp.department} / {emp.team_name}" if emp.team_name else emp.department
        if lbl in team_groups:
            team_groups[lbl]["monthly"].append(m)

    for t in all_tasks:
        emp = emp_map.get(t.employee_id)
        if not emp:
            continue
        lbl = f"{emp.department} / {emp.team_name}" if emp.team_name else emp.department
        if lbl in team_groups:
            team_groups[lbl]["tasks"].append(t)

    teams_out = []
    today_d = date.today()
    for lbl, g in sorted(team_groups.items()):
        d_rows = g["daily"]
        m_rows = g["monthly"]
        t_rows = g["tasks"]
        hr_avg = (
            round(sum(m.hr_final_score for m in m_rows) / len(m_rows), 1)
            if m_rows
            else (round(sum(d.hr_daily_score for d in d_rows) / len(d_rows), 1) if d_rows else 0.0)
        )
        pmo_avg = (
            round(sum(m.pmo_final_score for m in m_rows) / len(m_rows), 1)
            if m_rows
            else (round(sum(d.pmo_daily_score for d in d_rows) / len(d_rows), 1) if d_rows else 0.0)
        )
        comp_avg = (
            round(sum(m.overall_score for m in m_rows) / len(m_rows), 1)
            if m_rows
            else (round(sum(d.composite_daily_score for d in d_rows) / len(d_rows), 1) if d_rows else 0.0)
        )
        eod_pct = round(sum(1 for d in d_rows if d.eod_submitted) / len(d_rows) * 100, 1) if d_rows else 0.0
        scrum_pct = round(sum(1 for d in d_rows if d.scrum_submitted) / len(d_rows) * 100, 1) if d_rows else 0.0
        delayed_cnt = sum(1 for t in t_rows if t.due_date and t.due_date < today_d and t.status not in ("completed", "cancelled"))
        blocked_cnt = sum(1 for t in t_rows if t.status == "blocked")

        teams_out.append({
            "team_label": lbl,
            "department": g["department"],
            "team_name": g["team_name"],
            "headcount": len(g["employee_ids"]),
            "hr_avg": hr_avg,
            "pmo_avg": pmo_avg,
            "composite_avg": comp_avg,
            "eod_compliance_pct": eod_pct,
            "scrum_compliance_pct": scrum_pct,
            "total_tasks": len(t_rows),
            "delayed_tasks": delayed_cnt,
            "blocked_tasks": blocked_cnt,
        })

    return {
        "period_month": period_month,
        "teams": teams_out,
        "summary": {
            "total_teams": len(teams_out),
            "total_headcount": len(employees),
            "avg_hr": round(sum(t["hr_avg"] for t in teams_out) / len(teams_out), 1) if teams_out else 0.0,
            "avg_pmo": round(sum(t["pmo_avg"] for t in teams_out) / len(teams_out), 1) if teams_out else 0.0,
        },
    }
