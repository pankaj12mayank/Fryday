"""Monthly employee dossiers, HR/PMO reports, Management Summary PDF, and multi-format exports."""

from calendar import monthrange
import csv
from datetime import date
from io import BytesIO, StringIO
import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.evaluation import (
    DailyPerformanceRecord,
    HrEvaluation,
    MonthlyEvaluation,
    PmoEvaluation,
)
from app.models.operations import Blocker, DeliveryRecord, LeaveRecord
from app.models.task import Task
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry
from app.models.user import User


def _month_bounds(period_month: str) -> tuple[date, date]:
    year, month = map(int, period_month.split("-"))
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def build_employee_monthly_dossier(db: Session, employee_id: int, period_month: str) -> dict | None:
    """Build complete employee monthly dossier explicitly separating Measured Data from Reviewer Observations."""
    emp = db.get(Employee, employee_id)
    if not emp:
        return None

    start_d, end_d = _month_bounds(period_month)
    users = {u.id: u for u in db.query(User).all()}

    monthly = (
        db.query(MonthlyEvaluation)
        .filter(MonthlyEvaluation.employee_id == employee_id, MonthlyEvaluation.period_month == period_month)
        .first()
    )
    hrms_rows = (
        db.query(HrmsAttendanceRecord)
        .filter(HrmsAttendanceRecord.employee_id == employee_id, and_(HrmsAttendanceRecord.attendance_date >= start_d, HrmsAttendanceRecord.attendance_date <= end_d))
        .order_by(HrmsAttendanceRecord.attendance_date.asc())
        .all()
    )
    leave_rows = (
        db.query(LeaveRecord)
        .filter(LeaveRecord.employee_id == employee_id, and_(LeaveRecord.start_date <= end_d, LeaveRecord.end_date >= start_d))
        .order_by(LeaveRecord.start_date.asc())
        .all()
    )
    scrum_rows = (
        db.query(ScrumEntry)
        .filter(ScrumEntry.employee_id == employee_id, and_(ScrumEntry.entry_date >= start_d, ScrumEntry.entry_date <= end_d))
        .order_by(ScrumEntry.entry_date.asc())
        .all()
    )
    eod_rows = (
        db.query(EodSubmission)
        .filter(EodSubmission.employee_id == employee_id, and_(EodSubmission.eod_date >= start_d, EodSubmission.eod_date <= end_d))
        .order_by(EodSubmission.eod_date.asc())
        .all()
    )
    all_tasks = db.query(Task).filter(Task.employee_id == employee_id).all()
    month_tasks = [
        t for t in all_tasks
        if (t.due_date and start_d <= t.due_date <= end_d)
        or (t.completed_at and start_d <= t.completed_at.date() <= end_d)
        or t.status in ("in_progress", "in_review", "blocked")
    ]
    delayed_tasks = [
        t for t in month_tasks
        if (t.due_date and t.due_date < end_d and t.status not in ("completed", "cancelled"))
        or t.is_on_time is False
    ]
    deliveries = (
        db.query(DeliveryRecord)
        .filter(DeliveryRecord.employee_id == employee_id, and_(DeliveryRecord.delivery_date >= start_d, DeliveryRecord.delivery_date <= end_d))
        .all()
    )
    blockers = (
        db.query(Blocker)
        .filter(Blocker.employee_id == employee_id, and_(Blocker.reported_date >= start_d, Blocker.reported_date <= end_d))
        .all()
    )

    hr_eval = (
        db.query(HrEvaluation)
        .filter(HrEvaluation.employee_id == employee_id, HrEvaluation.period_month == period_month)
        .order_by(HrEvaluation.id.desc())
        .first()
    )
    pmo_eval = (
        db.query(PmoEvaluation)
        .filter(PmoEvaluation.employee_id == employee_id, PmoEvaluation.period_month == period_month)
        .order_by(PmoEvaluation.id.desc())
        .first()
    )

    present_days = sum(1 for h in hrms_rows if h.status == "present")
    wfh_days = sum(1 for h in hrms_rows if h.status == "wfh")
    half_days = sum(1 for h in hrms_rows if h.status == "half_day")
    late_days = sum(1 for h in hrms_rows if h.is_late)
    total_late_mins = sum(h.late_minutes for h in hrms_rows if h.is_late)
    absent_days = sum(1 for h in hrms_rows if h.status == "absent")
    working_days = sum(1 for h in hrms_rows if h.status not in ("holiday", "weekend"))

    hr_params = [
        {
            "parameter": p.parameter_label,
            "score": p.score,
            "evidence": p.evidence,
            "remarks": p.remarks or "-",
            "improvement_requirement": p.improvement_requirement or "-",
            "reviewer": users[p.reviewer_id].full_name if p.reviewer_id in users else "-",
            "review_date": p.review_date.isoformat(),
        }
        for p in (hr_eval.parameters if hr_eval else [])
    ]
    pmo_params = [
        {
            "parameter": p.parameter_label,
            "score": p.score,
            "monthly_evidence": p.monthly_evidence,
            "expected_result": p.expected_result,
            "actual_result": p.actual_result,
            "reviewer_remarks": p.reviewer_remarks or "-",
            "improvement_areas": p.improvement_areas or "-",
            "reviewer": users[p.reviewer_id].full_name if p.reviewer_id in users else "-",
            "review_date": p.review_date.isoformat(),
        }
        for p in (pmo_eval.parameters if pmo_eval else [])
    ]

    strengths: list[str] = []
    improvement_areas: list[str] = []
    for p in hr_params:
        if p["score"] >= 4:
            strengths.append(f"HR – {p['parameter']} ({p['score']}/5)")
        if p["score"] <= 3 or (p["improvement_requirement"] and p["improvement_requirement"] not in ("-", "None")):
            improvement_areas.append(f"HR – {p['parameter']}: {p['improvement_requirement']}")
    for p in pmo_params:
        if p["score"] >= 4:
            strengths.append(f"PMO – {p['parameter']} ({p['score']}/5)")
        if p["score"] <= 3 or (p["improvement_areas"] and p["improvement_areas"] not in ("-", "None")):
            improvement_areas.append(f"PMO – {p['parameter']}: {p['improvement_areas']}")

    completed_cnt = sum(1 for t in month_tasks if t.status == "completed")
    on_time_cnt = sum(1 for t in month_tasks if t.status == "completed" and t.is_on_time is not False)

    return {
        "reporting_month": period_month,
        "employee_details": {
            "id": emp.id,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "email": emp.email,
            "department": emp.department,
            "designation": emp.designation,
            "team_name": emp.team_name or "-",
            "joining_date": emp.joining_date.isoformat() if emp.joining_date else "-",
            "status": emp.status,
        },
        "measured_data": {
            "attendance_summary": {
                "working_days": working_days,
                "present_days": present_days,
                "wfh_days": wfh_days,
                "half_days": half_days,
                "late_days": late_days,
                "total_late_minutes": total_late_mins,
                "absent_days": absent_days,
            },
            "leave_summary": {
                "leave_days": sum(leave_row.days_count for leave_row in leave_rows),
                "records": [
                    {
                        "leave_type": leave_row.leave_type,
                        "start_date": leave_row.start_date.isoformat(),
                        "end_date": leave_row.end_date.isoformat(),
                        "days_count": leave_row.days_count,
                        "status": leave_row.status,
                    }
                    for leave_row in leave_rows
                ],
            },
            "scrum_submission_record": {
                "total_entries": len(scrum_rows),
                "compliance_pct": monthly.scrum_compliance_pct if monthly else 0.0,
                "blocker_flags": sum(1 for s in scrum_rows if s.has_blocker),
                "entries": [
                    {
                        "date": s.entry_date.isoformat(),
                        "project": s.project_name or "-",
                        "status": s.task_status or s.attendance_flag,
                        "blocker": s.blockers or "None",
                    }
                    for s in scrum_rows[:31]
                ],
            },
            "eod_submission_record": {
                "total_submissions": len(eod_rows),
                "compliance_pct": monthly.eod_compliance_pct if monthly else 0.0,
                "verified_count": sum(1 for e in eod_rows if e.review_status == "verified"),
                "flagged_count": sum(1 for e in eod_rows if e.review_status == "flagged"),
                "total_hours_logged": round(sum(e.hours_logged or 0.0 for e in eod_rows), 2),
            },
            "task_completion_summary": {
                "assigned_count": len(month_tasks),
                "completed_count": completed_cnt,
                "on_time_pct": round((on_time_cnt / completed_cnt) * 100, 1) if completed_cnt else (monthly.tasks_on_time_pct if monthly else 0.0),
                "in_progress_count": sum(1 for t in month_tasks if t.status in ("in_progress", "in_review")),
                "blocked_count": sum(1 for t in month_tasks if t.status == "blocked"),
            },
            "delayed_tasks": [
                {
                    "task_code": t.task_code,
                    "title": t.title,
                    "project": t.project_name,
                    "due_date": t.due_date.isoformat() if t.due_date else "-",
                    "status": t.status,
                }
                for t in delayed_tasks
            ],
            "quality_and_rework_observations": {
                "total_deliveries": len(deliveries),
                "on_time_deliveries": sum(1 for d in deliveries if d.status in ("on_time", "early")),
                "delayed_deliveries": sum(1 for d in deliveries if d.status == "delayed"),
                "rework_count": sum(1 for d in deliveries if d.status == "rework"),
                "notes": [d.notes for d in deliveries if d.notes],
            },
            "blocker_management": {
                "total_blockers": len(blockers),
                "resolved_blockers": sum(1 for b in blockers if b.status == "resolved"),
                "open_blockers": sum(1 for b in blockers if b.status in ("open", "in_progress", "escalated")),
                "items": [
                    {"title": b.title, "severity": b.severity, "status": b.status, "resolution_notes": b.resolution_notes or "-"}
                    for b in blockers
                ],
            },
        },
        "reviewer_observations": {
            "hr_performance": {
                "computed_score": monthly.hr_computed_score if monthly else (hr_eval.overall_hr_score if hr_eval else 0.0),
                "final_score": monthly.hr_final_score if monthly else (hr_eval.overall_hr_score if hr_eval else 0.0),
                "rating_5": round(sum(p["score"] for p in hr_params) / len(hr_params), 2) if hr_params else None,
                "approval_status": monthly.hr_approval_status if monthly else (hr_eval.approval_status if hr_eval else "pending"),
                "reviewer": users[monthly.hr_reviewer_id].full_name if (monthly and monthly.hr_reviewer_id in users) else (users[hr_eval.reviewer_id].full_name if (hr_eval and hr_eval.reviewer_id in users) else "-"),
                "remarks": (monthly.hr_remarks if monthly and monthly.hr_remarks else (hr_eval.hr_remarks if hr_eval else None)) or "-",
                "parameters": hr_params,
            },
            "pmo_performance": {
                "computed_score": monthly.pmo_computed_score if monthly else (pmo_eval.overall_pmo_score if pmo_eval else 0.0),
                "final_score": monthly.pmo_final_score if monthly else (pmo_eval.overall_pmo_score if pmo_eval else 0.0),
                "rating_5": round(sum(p["score"] for p in pmo_params) / len(pmo_params), 2) if pmo_params else None,
                "approval_status": monthly.pmo_approval_status if monthly else (pmo_eval.approval_status if pmo_eval else "pending"),
                "reviewer": users[monthly.pmo_reviewer_id].full_name if (monthly and monthly.pmo_reviewer_id in users) else (users[pmo_eval.reviewer_id].full_name if (pmo_eval and pmo_eval.reviewer_id in users) else "-"),
                "remarks": (monthly.pmo_remarks if monthly and monthly.pmo_remarks else (pmo_eval.pmo_remarks if pmo_eval else None)) or "-",
                "parameters": pmo_params,
            },
            "strengths": strengths,
            "improvement_areas": improvement_areas,
            "final_approved_performance_rating": {
                "overall_score": monthly.overall_score if monthly else 0.0,
                "performance_band": monthly.performance_band if monthly else "needs_review",
                "approval_status": monthly.status if monthly else "draft",
            },
        },
    }


def export_employee_dossier_pdf(dossier: dict) -> bytes:
    """Generate Individual Employee Monthly PDF clearly separating Measured Data vs Reviewer Observations."""
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=letter, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    emp = dossier["employee_details"]
    md = dossier["measured_data"]
    ro = dossier["reviewer_observations"]
    att = md["attendance_summary"]
    scrum = md["scrum_submission_record"]
    eod = md["eod_submission_record"]
    tk = md["task_completion_summary"]
    qual = md["quality_and_rework_observations"]
    blk = md["blocker_management"]
    fin = ro["final_approved_performance_rating"]

    def _tbl(data, col_widths=None, header_hex="#0B1F3A"):
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_hex)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    els = [
        Paragraph(f"Fryday Monthly Performance Report – {emp['full_name']} ({emp['employee_code']})", styles["Heading2"]),
        Paragraph(f"Month: {dossier['reporting_month']} | Dept: {emp['department']} | Designation: {emp['designation']} | Team: {emp['team_name']}", styles["Normal"]),
        Spacer(1, 10),
        Paragraph("SECTION A: MEASURED DATA (Objective System Records)", styles["Heading3"]),
        _tbl([
            ["Metric Category", "Measured Facts"],
            ["Attendance", f"Working: {att['working_days']}d | Present: {att['present_days']}d | WFH: {att['wfh_days']}d | Late: {att['late_days']}d ({att['total_late_minutes']}m) | Absent: {att['absent_days']}d"],
            ["Leaves", f"Total Leave Days: {md['leave_summary']['leave_days']} | Records: {len(md['leave_summary']['records'])}"],
            ["Scrum Record", f"Entries: {scrum['total_entries']} | Compliance: {scrum['compliance_pct']}% | Blocker Flags: {scrum['blocker_flags']}"],
            ["EOD Record", f"Submissions: {eod['total_submissions']} | Compliance: {eod['compliance_pct']}% | Verified: {eod['verified_count']} | Flagged: {eod['flagged_count']} | Hours: {eod['total_hours_logged']}"],
            ["Tasks & Delivery", f"Assigned: {tk['assigned_count']} | Completed: {tk['completed_count']} | On-Time: {tk['on_time_pct']}% | Delayed: {len(md['delayed_tasks'])}"],
            ["Quality & Rework", f"Deliveries: {qual['total_deliveries']} | On-Time: {qual['on_time_deliveries']} | Delayed: {qual['delayed_deliveries']} | Rework: {qual['rework_count']}"],
            ["Blockers", f"Total: {blk['total_blockers']} | Resolved: {blk['resolved_blockers']} | Open: {blk['open_blockers']}"],
        ], col_widths=[130, 420]),
        Spacer(1, 10),
        Paragraph("SECTION B: REVIEWER OBSERVATIONS & PARAMETER SCORES (Human Evaluation)", styles["Heading3"]),
        _tbl([
            ["Domain", "Final Score", "1-5 Rating", "Approval", "Reviewer", "Reviewer Comments"],
            ["HR Performance", str(ro["hr_performance"]["final_score"]), str(ro["hr_performance"]["rating_5"] or "-"), ro["hr_performance"]["approval_status"], ro["hr_performance"]["reviewer"], ro["hr_performance"]["remarks"]],
            ["PMO Performance", str(ro["pmo_performance"]["final_score"]), str(ro["pmo_performance"]["rating_5"] or "-"), ro["pmo_performance"]["approval_status"], ro["pmo_performance"]["reviewer"], ro["pmo_performance"]["remarks"]],
            ["Final Approved Rating", str(fin["overall_score"]), "-", fin["approval_status"], "-", f"Band: {fin['performance_band']}"],
        ], header_hex="#2563EB"),
        Spacer(1, 8),
    ]

    if ro["hr_performance"]["parameters"]:
        els.append(Paragraph("HR Parameter Breakdown (1–5)", styles["Heading4"]))
        els.append(_tbl(
            [["Parameter", "Score", "Evidence", "Remarks", "Improvement Requirement"]] + [
                [p["parameter"], f"{p['score']}/5", p["evidence"][:90], p["remarks"][:80], p["improvement_requirement"][:80]]
                for p in ro["hr_performance"]["parameters"]
            ],
            header_hex="#0F766E",
        ))
        els.append(Spacer(1, 8))

    if ro["pmo_performance"]["parameters"]:
        els.append(Paragraph("PMO Parameter Breakdown (1–5)", styles["Heading4"]))
        els.append(_tbl(
            [["Parameter", "Score", "Monthly Evidence", "Expected vs Actual", "Improvement Areas"]] + [
                [p["parameter"], f"{p['score']}/5", p["monthly_evidence"][:80], f"Exp: {p['expected_result'][:40]} | Act: {p['actual_result'][:40]}", p["improvement_areas"][:70]]
                for p in ro["pmo_performance"]["parameters"]
            ],
            header_hex="#2563EB",
        ))
        els.append(Spacer(1, 8))

    els.append(Paragraph(f"<b>Strengths:</b> {'; '.join(ro['strengths']) or 'None recorded'}", styles["Normal"]))
    els.append(Paragraph(f"<b>Improvement Areas:</b> {'; '.join(ro['improvement_areas']) or 'None recorded'}", styles["Normal"]))
    doc.build(els)
    return out.getvalue()


def export_employee_dossier_xlsx(dossier: dict) -> bytes:
    """Generate Individual Employee Monthly Excel workbook with separate Measured Data & Reviewer sheets."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary & Rating"

    emp = dossier["employee_details"]
    md = dossier["measured_data"]
    ro = dossier["reviewer_observations"]
    fin = ro["final_approved_performance_rating"]

    ws.append(["Fryday Individual Monthly Performance Report", dossier["reporting_month"]])
    ws.cell(row=1, column=1).font = Font(bold=True, size=13, color="0B1F3A")
    ws.append(["Employee Code", emp["employee_code"], "Full Name", emp["full_name"]])
    ws.append(["Department", emp["department"], "Designation", emp["designation"]])
    ws.append([])
    ws.append(["SECTION A: MEASURED DATA (Objective Metrics)"])
    att = md["attendance_summary"]
    ws.append(["Working Days", att["working_days"], "Present", att["present_days"], "WFH", att["wfh_days"], "Late Days", att["late_days"], "Absent", att["absent_days"]])
    ws.append(["Scrum Entries", md["scrum_submission_record"]["total_entries"], "Scrum %", md["scrum_submission_record"]["compliance_pct"], "EOD Count", md["eod_submission_record"]["total_submissions"], "EOD %", md["eod_submission_record"]["compliance_pct"]])
    ws.append(["Tasks Assigned", md["task_completion_summary"]["assigned_count"], "Completed", md["task_completion_summary"]["completed_count"], "On-Time %", md["task_completion_summary"]["on_time_pct"], "Rework Count", md["quality_and_rework_observations"]["rework_count"]])
    ws.append(["Blockers Total", md["blocker_management"]["total_blockers"], "Resolved", md["blocker_management"]["resolved_blockers"], "Open", md["blocker_management"]["open_blockers"]])
    ws.append([])
    ws.append(["SECTION B: REVIEWER OBSERVATIONS & APPROVED RATING"])
    ws.append(["HR Final Score", ro["hr_performance"]["final_score"], "HR Status", ro["hr_performance"]["approval_status"], "HR Reviewer", ro["hr_performance"]["reviewer"], "HR Remarks", ro["hr_performance"]["remarks"]])
    ws.append(["PMO Final Score", ro["pmo_performance"]["final_score"], "PMO Status", ro["pmo_performance"]["approval_status"], "PMO Reviewer", ro["pmo_performance"]["reviewer"], "PMO Remarks", ro["pmo_performance"]["remarks"]])
    ws.append(["Final Overall Score", fin["overall_score"], "Performance Band", fin["performance_band"], "Approval Status", fin["approval_status"]])
    ws.append(["Strengths", "; ".join(ro["strengths"]) or "-"])
    ws.append(["Improvement Areas", "; ".join(ro["improvement_areas"]) or "-"])

    ws_hr = wb.create_sheet("HR Parameters (1-5)")
    ws_hr.append(["Parameter", "Score (1-5)", "Evidence", "Remarks", "Improvement Requirement", "Reviewer", "Review Date"])
    for p in ro["hr_performance"]["parameters"]:
        ws_hr.append([p["parameter"], p["score"], p["evidence"], p["remarks"], p["improvement_requirement"], p["reviewer"], p["review_date"]])

    ws_pmo = wb.create_sheet("PMO Parameters (1-5)")
    ws_pmo.append(["Parameter", "Score (1-5)", "Monthly Evidence", "Expected Result", "Actual Result", "Reviewer Remarks", "Improvement Areas", "Reviewer", "Review Date"])
    for p in ro["pmo_performance"]["parameters"]:
        ws_pmo.append([p["parameter"], p["score"], p["monthly_evidence"], p["expected_result"], p["actual_result"], p["reviewer_remarks"], p["improvement_areas"], p["reviewer"], p["review_date"]])

    ws_tasks = wb.create_sheet("Delayed Tasks & Blockers")
    ws_tasks.append(["Type", "Code/Title", "Project/Severity", "Due Date/Status", "Notes"])
    for t in md["delayed_tasks"]:
        ws_tasks.append(["Delayed Task", f"{t['task_code']} - {t['title']}", t["project"], t["due_date"], t["status"]])
    for b in md["blocker_management"]["items"]:
        ws_tasks.append(["Blocker", b["title"], b["severity"], b["status"], b["resolution_notes"]])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def export_management_summary_pdf(
    db: Session, period_month: str, department: str | None = None, employee_ids: set[int] | None = None
) -> bytes:
    """Generate Management Summary PDF distinguishing measured team metrics vs reviewer approvals."""
    title, headers, rows = build_report_dataset(
        db, report_type="monthly", period_month=period_month, department=department, employee_ids=employee_ids
    )
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(letter), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()

    emp_q = db.query(Employee)
    if department:
        emp_q = emp_q.filter(Employee.department == department)
    if employee_ids is not None:
        emp_q = emp_q.filter(Employee.id.in_(employee_ids)) if employee_ids else emp_q.filter(Employee.id == -1)
    emp_ids = [e.id for e in emp_q.all()]
    monthly_rows = (
        db.query(MonthlyEvaluation)
        .filter(MonthlyEvaluation.period_month == period_month, MonthlyEvaluation.employee_id.in_(emp_ids or [-1]))
        .all()
    )
    avg_hr = round(sum(m.hr_final_score for m in monthly_rows) / len(monthly_rows), 1) if monthly_rows else 0.0
    avg_pmo = round(sum(m.pmo_final_score for m in monthly_rows) / len(monthly_rows), 1) if monthly_rows else 0.0
    avg_all = round(sum(m.overall_score for m in monthly_rows) / len(monthly_rows), 1) if monthly_rows else 0.0
    finalized_cnt = sum(1 for m in monthly_rows if m.status == "finalized")

    elements = [
        Paragraph(f"Fryday Management Summary Report ({period_month})", styles["Heading2"]),
        Paragraph(
            f"Evaluated Employees: {len(monthly_rows)} | Finalized: {finalized_cnt} | "
            f"Team HR Avg: {avg_hr} | Team PMO Avg: {avg_pmo} | Overall Composite Avg: {avg_all}",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]
    if rows:
        data = [headers] + [[str(c) for c in r] for r in rows]
        tbl = Table(data, repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1F3A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        elements.append(tbl)
    else:
        elements.append(Paragraph("No monthly evaluations generated for the selected filters.", styles["Normal"]))
    doc.build(elements)
    return out.getvalue()


def build_report_dataset(
    db: Session,
    *,
    report_type: str,
    target_date: date | None = None,
    period_month: str | None = None,
    department: str | None = None,
    employee_id: int | None = None,
    employee_ids: set[int] | None = None,
) -> tuple[str, list[str], list[list]]:
    """Build structured title, headers, and rows for preview and export."""
    emp_q = db.query(Employee)
    if department:
        emp_q = emp_q.filter(Employee.department == department)
    if employee_id:
        emp_q = emp_q.filter(Employee.id == employee_id)
    if employee_ids is not None:
        emp_q = emp_q.filter(Employee.id.in_(employee_ids)) if employee_ids else emp_q.filter(Employee.id == -1)
    employees = {e.id: e for e in emp_q.all()}
    users = {u.id: u for u in db.query(User).all()}

    if report_type == "daily":
        use_date = target_date or date.today()
        title = f"Fryday Daily Performance Report ({use_date.isoformat()})"
        headers = [
            "Code", "Employee", "Department", "Attendance", "Scrum", "EOD",
            "HR Score", "PMO Score", "Composite", "HR Approval", "PMO Approval", "Discrepancies",
        ]
        q = db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == use_date)
        if not employees:
            return title, headers, []
        q = q.filter(DailyPerformanceRecord.employee_id.in_(list(employees.keys())))
        rows = []
        for r in q.order_by(DailyPerformanceRecord.employee_id).all():
            emp = employees.get(r.employee_id)
            if not emp:
                continue
            rows.append([
                emp.employee_code, emp.full_name, emp.department, r.attendance_status,
                "Yes" if r.scrum_submitted else "No", "Yes" if r.eod_submitted else "No",
                r.hr_daily_score, r.pmo_daily_score, r.composite_daily_score,
                r.hr_approval_status, r.pmo_approval_status, ", ".join(r.discrepancies or []) or "None",
            ])
        return title, headers, rows

    if report_type in ("monthly", "management_summary"):
        use_month = period_month or date.today().strftime("%Y-%m")
        title = f"Fryday Monthly Team HR & PMO Report ({use_month})"
        headers = [
            "Code", "Employee", "Department",
            "Measured: Present/Work", "Measured: Late", "Measured: Scrum %", "Measured: EOD %", "Measured: On-Time %",
            "Reviewer: HR Final", "Reviewer: HR Remarks", "Reviewer: PMO Final", "Reviewer: PMO Remarks",
            "Overall", "Band", "Status",
        ]
        if not employees:
            return title, headers, []
        mq = db.query(MonthlyEvaluation).filter(
            MonthlyEvaluation.period_month == use_month,
            MonthlyEvaluation.employee_id.in_(list(employees.keys())),
        )
        rows = []
        for m in mq.order_by(MonthlyEvaluation.overall_score.desc()).all():
            emp = employees.get(m.employee_id)
            if not emp:
                continue
            rows.append([
                emp.employee_code, emp.full_name, emp.department,
                f"{m.present_days_count}/{m.working_days_count}", m.late_days_count,
                m.scrum_compliance_pct, m.eod_compliance_pct, m.tasks_on_time_pct,
                m.hr_final_score, m.hr_remarks or "-", m.pmo_final_score, m.pmo_remarks or "-",
                m.overall_score, m.performance_band, m.status,
            ])
        return title, headers, rows

    if report_type == "hr_monthly":
        use_month = period_month or date.today().strftime("%Y-%m")
        title = f"Fryday HR Monthly Performance Report ({use_month})"
        headers = [
            "Code", "Employee", "Department", "Working Days", "Present", "Late Days", "Absent", "Leaves",
            "Authority", "Punctuality", "Responsiveness", "Leave Mgmt", "Conflict Mgmt", "Behaviour",
            "HR Final Score", "HR Approval", "Reviewer", "HR Remarks",
        ]
        if not employees:
            return title, headers, []
        monthly_map = {
            m.employee_id: m
            for m in db.query(MonthlyEvaluation).filter(MonthlyEvaluation.period_month == use_month).all()
        }
        hr_evals = {
            e.employee_id: e
            for e in db.query(HrEvaluation).filter(HrEvaluation.period_month == use_month).order_by(HrEvaluation.id.asc()).all()
        }
        rows = []
        for eid, emp in sorted(employees.items(), key=lambda kv: kv[1].employee_code):
            m_eval: MonthlyEvaluation | None = monthly_map.get(eid)
            h_eval: HrEvaluation | None = hr_evals.get(eid)
            if m_eval is None and h_eval is None:
                continue
            p_map = {p.parameter_key: p.score for p in (h_eval.parameters if h_eval else [])}
            rows.append([
                emp.employee_code, emp.full_name, emp.department,
                m_eval.working_days_count if m_eval else 0, m_eval.present_days_count if m_eval else 0,
                m_eval.late_days_count if m_eval else 0, m_eval.absent_days_count if m_eval else 0, m_eval.leave_days_count if m_eval else 0,
                p_map.get("authority", "-"), p_map.get("punctuality", "-"), p_map.get("responsiveness", "-"),
                p_map.get("leave_management", "-"), p_map.get("people_conflict_management", "-"), p_map.get("workplace_behaviour", "-"),
                m_eval.hr_final_score if m_eval else (h_eval.overall_hr_score if h_eval else 0.0),
                m_eval.hr_approval_status if m_eval else (h_eval.approval_status if h_eval else "pending"),
                users[h_eval.reviewer_id].full_name if (h_eval and h_eval.reviewer_id in users) else "-",
                (m_eval.hr_remarks if m_eval and m_eval.hr_remarks else (h_eval.hr_remarks if h_eval else None)) or "-",
            ])
        return title, headers, rows

    if report_type == "pmo_monthly":
        use_month = period_month or date.today().strftime("%Y-%m")
        title = f"Fryday PMO Monthly Performance Report ({use_month})"
        headers = [
            "Code", "Employee", "Department", "Scrum %", "EOD %", "Tasks Completed", "On-Time %",
            "Scrum Mgmt", "EOD Sub", "Adhoc", "Task Switch", "Allocation", "Delivery", "Quality", "Work Perf",
            "PMO Final Score", "PMO Approval", "Reviewer", "PMO Remarks",
        ]
        if not employees:
            return title, headers, []
        monthly_map = {
            m.employee_id: m
            for m in db.query(MonthlyEvaluation).filter(MonthlyEvaluation.period_month == use_month).all()
        }
        pmo_evals = {
            e.employee_id: e
            for e in db.query(PmoEvaluation).filter(PmoEvaluation.period_month == use_month).order_by(PmoEvaluation.id.asc()).all()
        }
        rows = []
        for eid, emp in sorted(employees.items(), key=lambda kv: kv[1].employee_code):
            m_p: MonthlyEvaluation | None = monthly_map.get(eid)
            p_eval: PmoEvaluation | None = pmo_evals.get(eid)
            if m_p is None and p_eval is None:
                continue
            p_map = {x.parameter_key: x.score for x in (p_eval.parameters if p_eval else [])}
            rows.append([
                emp.employee_code, emp.full_name, emp.department,
                m_p.scrum_compliance_pct if m_p else 0.0, m_p.eod_compliance_pct if m_p else 0.0,
                f"{m_p.tasks_completed_count}/{m_p.tasks_assigned_count}" if m_p else "0/0",
                m_p.tasks_on_time_pct if m_p else 0.0,
                p_map.get("daily_scrum_management", "-"), p_map.get("scrum_eod_submission", "-"),
                p_map.get("adhoc_management", "-"), p_map.get("task_switching_management", "-"),
                p_map.get("resource_allocation", "-"), p_map.get("delivery_time_response", "-"),
                p_map.get("quality_of_work", "-"), p_map.get("overall_work_performance", "-"),
                m_p.pmo_final_score if m_p else (p_eval.overall_pmo_score if p_eval else 0.0),
                m_p.pmo_approval_status if m_p else (p_eval.approval_status if p_eval else "pending"),
                users[p_eval.reviewer_id].full_name if (p_eval and p_eval.reviewer_id in users) else "-",
                (m_p.pmo_remarks if m_p and m_p.pmo_remarks else (p_eval.pmo_remarks if p_eval else None)) or "-",
            ])
        return title, headers, rows

    if report_type == "attendance":
        use_month = period_month or date.today().strftime("%Y-%m")
        start_d, end_d = _month_bounds(use_month)
        title = f"Fryday HRMS Attendance Log ({use_month})"
        headers = [
            "Date", "Code", "Employee", "Department", "Status", "Check In", "Check Out", "Work Hours", "Late Mins", "Leave Type",
        ]
        if not employees:
            return title, headers, []
        hq = db.query(HrmsAttendanceRecord).filter(
            and_(HrmsAttendanceRecord.attendance_date >= start_d, HrmsAttendanceRecord.attendance_date <= end_d),
            HrmsAttendanceRecord.employee_id.in_(list(employees.keys())),
        )
        rows = []
        for att_rec in hq.order_by(HrmsAttendanceRecord.attendance_date.desc()).all():
            emp = employees.get(att_rec.employee_id) if att_rec.employee_id is not None else None
            if not emp:
                continue
            rows.append([
                att_rec.attendance_date.isoformat(), emp.employee_code, emp.full_name, emp.department, att_rec.status,
                att_rec.check_in.strftime("%H:%M") if att_rec.check_in else "-",
                att_rec.check_out.strftime("%H:%M") if att_rec.check_out else "-",
                att_rec.work_hours if att_rec.work_hours is not None else "-",
                att_rec.late_minutes, att_rec.leave_type or "-",
            ])
        return title, headers, rows

    if report_type == "tasks":
        title = "Fryday Task & Delivery Tracking Report"
        headers = ["Task Code", "Title", "Employee", "Project", "Sprint", "Priority", "Status", "Due Date", "On Time", "Verification"]
        if not employees:
            return title, headers, []
        tq = db.query(Task).filter(Task.employee_id.in_(list(employees.keys())))
        rows = []
        for task_rec in tq.order_by(Task.due_date.asc().nullslast()).all():
            emp = employees.get(task_rec.employee_id)
            if not emp:
                continue
            rows.append([
                task_rec.task_code, task_rec.title, emp.full_name, task_rec.project_name, task_rec.sprint_name or "-",
                task_rec.priority, task_rec.status, task_rec.due_date.isoformat() if task_rec.due_date else "-",
                "Yes" if task_rec.is_on_time is True else ("No" if task_rec.is_on_time is False else "-"),
                task_rec.verification_status,
            ])
        return title, headers, rows

    raise ValueError(f"Unsupported report type: {report_type}")


def export_csv(headers: list[str], rows: list[list]) -> bytes:
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def export_xlsx(title: str, headers: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.append([title])
    ws.cell(row=1, column=1).font = Font(bold=True, size=13, color="0B1F3A")
    ws.append([])
    ws.append(headers)

    header_fill = PatternFill(start_color="0B1F3A", end_color="0B1F3A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=3, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        ws.column_dimensions[get_column_letter(col_idx)].width = 18

    for r in rows:
        ws.append(r)

    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def export_pdf(title: str, headers: list[str], rows: list[list]) -> bytes:
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(letter), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    elements = [Paragraph(title, styles["Heading2"]), Spacer(1, 10)]

    if not rows:
        elements.append(Paragraph("No records matched the selected report filters.", styles["Normal"]))
    else:
        data = [headers] + [[str(cell) for cell in r] for r in rows]
        table = Table(data, repeatRows=1)
        table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1F3A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ])
        )
        elements.append(table)

    doc.build(elements)
    return out.getvalue()
