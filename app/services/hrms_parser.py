"""HRMS Excel attendance parser with auto/manual column mapping, strict date validation & template generation."""

from dataclasses import dataclass
from datetime import date, datetime, time
from io import BytesIO
import re
from typing import cast
from dateutil import parser as date_parser
import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd


@dataclass
class ParsedHrmsRow:
    row_number: int
    attendance_date: date
    raw_employee_code: str | None
    raw_employee_name: str
    raw_email: str | None
    status: str
    check_in: time | None
    check_out: time | None
    work_hours: float | None
    late_minutes: int
    is_late: bool
    leave_type: str | None
    leave_status: str | None
    leave_balance: float | None
    remarks: str | None


COLUMN_ALIASES: dict[str, set[str]] = {
    "employee_code": {"employee_code", "emp_code", "emp_id", "employee_id", "staff_id", "code", "id"},
    "employee_name": {"employee_name", "full_name", "name", "emp_name", "staff_name"},
    "email": {"email", "work_email", "official_email", "email_id"},
    "attendance_date": {"attendance_date", "date", "work_date", "day"},
    "status": {"status", "attendance_status", "attendance", "present_status"},
    "check_in": {"check_in", "checkin", "check_in_time", "in_time", "punch_in", "clock_in", "start_time"},
    "check_out": {"check_out", "checkout", "check_out_time", "out_time", "punch_out", "clock_out", "end_time"},
    "work_hours": {"work_hours", "working_hours", "hours", "total_hours", "duration", "logged_hours"},
    "late_minutes": {"late_minutes", "late_arrival", "late_by", "late_mins", "late"},
    "leave_type": {"leave_type", "leave", "absence_reason"},
    "leave_status": {"leave_status", "leave_approval", "approval_status"},
    "leave_balance": {"leave_balance", "remaining_leave", "leave_bal"},
    "remarks": {"remarks", "notes", "comment", "comments"},
}

STATUS_MAP = {
    "p": "present",
    "present": "present",
    "in": "present",
    "wfh": "wfh",
    "work from home": "wfh",
    "remote": "wfh",
    "a": "absent",
    "absent": "absent",
    "lop": "absent",
    "hd": "half_day",
    "half day": "half_day",
    "half_day": "half_day",
    "half-day": "half_day",
    "l": "on_leave",
    "leave": "on_leave",
    "on leave": "on_leave",
    "on_leave": "on_leave",
    "cl": "on_leave",
    "sl": "on_leave",
    "pl": "on_leave",
    "holiday": "holiday",
    "h": "holiday",
    "wo": "weekend",
    "weekend": "weekend",
    "week off": "weekend",
}


def _norm_col(col: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_")


def _parse_time_val(val) -> time | None:
    if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() in ("", "-", "nan", "NaT", "None"):
        return None
    if isinstance(val, datetime):
        return val.time().replace(microsecond=0)
    if isinstance(val, time):
        return val.replace(microsecond=0)
    s = str(val).strip()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p"):
        try:
            return datetime.strptime(s, fmt).time()
        except ValueError:
            continue
    return None


def _parse_date_strict(val, fallback_date: date) -> tuple[date | None, str | None]:
    """Return (date, error_msg) validating explicit date cells strictly."""
    if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() in ("", "nan", "NaT", "None"):
        return fallback_date, None
    if isinstance(val, datetime):
        return val.date(), None
    if isinstance(val, date):
        return val, None
    s = str(val).strip()
    try:
        # Prefer ISO first, then dayfirst for DD/MM/YYYY or DD Mon YYYY
        if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
            return datetime.strptime(s, "%Y-%m-%d").date(), None
        return date_parser.parse(s, dayfirst=True).date(), None
    except Exception:
        return None, f"Invalid attendance date format: '{s}'"


def _parse_float_val(val) -> float | None:
    if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() in ("", "-", "nan", "None"):
        return None
    try:
        return round(float(val), 2)
    except Exception:
        return None


def _parse_checkin_threshold(checkin_str: str) -> time:
    try:
        return datetime.strptime(checkin_str.strip(), "%H:%M").time()
    except Exception:
        return time(9, 30)


def parse_hrms_excel_detailed(
    file_bytes: bytes,
    *,
    default_date: date,
    standard_checkin_str: str = "09:30",
    late_grace_minutes: int = 15,
    column_mapping: dict[str, str] | None = None,
    filename: str = "hrms.xlsx",
) -> tuple[list[ParsedHrmsRow], list[str], dict[str, str], list[dict]]:
    """Parse HRMS Excel/CSV with auto/manual column mapping, returning (rows, headers, applied_mapping, errors)."""
    if filename.lower().endswith(".csv"):
        df = pd.read_csv(BytesIO(file_bytes))
    else:
        df = pd.read_excel(BytesIO(file_bytes), engine="openpyxl")

    if df.empty:
        return [], [], {}, [{"row": 0, "error": "Uploaded Excel sheet contains no rows."}]

    headers = [str(c) for c in df.columns]
    col_lookup: dict[str, str] = {}
    for raw_col in headers:
        nc = _norm_col(raw_col)
        for canonical, aliases in COLUMN_ALIASES.items():
            if nc in aliases and canonical not in col_lookup:
                col_lookup[canonical] = raw_col

    if column_mapping:
        for canonical, mapped_col in column_mapping.items():
            if mapped_col and mapped_col in headers:
                col_lookup[canonical] = mapped_col

    if "employee_name" not in col_lookup and "employee_code" not in col_lookup:
        return [], headers, col_lookup, [
            {
                "row": 0,
                "error": "Missing required employee identifier column (Employee Code / Employee ID or Employee Name).",
            }
        ]

    threshold_time = _parse_checkin_threshold(standard_checkin_str)
    threshold_minutes = threshold_time.hour * 60 + threshold_time.minute

    parsed_rows: list[ParsedHrmsRow] = []
    errors: list[dict] = []

    for idx, row in df.iterrows():
        excel_row_num = int(cast(int, idx)) + 2
        raw_code = str(row[col_lookup["employee_code"]]).strip() if "employee_code" in col_lookup and pd.notna(row[col_lookup["employee_code"]]) else None
        raw_name = str(row[col_lookup["employee_name"]]).strip() if "employee_name" in col_lookup and pd.notna(row[col_lookup["employee_name"]]) else ""
        raw_email = str(row[col_lookup["email"]]).strip() if "email" in col_lookup and pd.notna(row[col_lookup["email"]]) else None

        if not raw_name and not raw_code:
            continue
        if not raw_name and raw_code:
            raw_name = raw_code

        if "attendance_date" in col_lookup:
            att_date, date_err = _parse_date_strict(row[col_lookup["attendance_date"]], default_date)
            if date_err or att_date is None:
                errors.append({"row": excel_row_num, "employee": raw_name, "error": date_err or "Invalid date."})
                continue
        else:
            att_date = default_date

        raw_status = str(row[col_lookup["status"]]).strip().lower() if "status" in col_lookup and pd.notna(row[col_lookup["status"]]) else "present"
        status = STATUS_MAP.get(raw_status, "present")

        check_in = _parse_time_val(row[col_lookup["check_in"]]) if "check_in" in col_lookup else None
        check_out = _parse_time_val(row[col_lookup["check_out"]]) if "check_out" in col_lookup else None
        work_hours = _parse_float_val(row[col_lookup["work_hours"]]) if "work_hours" in col_lookup else None

        if work_hours is None and check_in and check_out:
            in_mins = check_in.hour * 60 + check_in.minute
            out_mins = check_out.hour * 60 + check_out.minute
            if out_mins > in_mins:
                work_hours = round((out_mins - in_mins) / 60.0, 2)

        explicit_late_mins = None
        explicit_late_flag = False
        if "late_minutes" in col_lookup and pd.notna(row[col_lookup["late_minutes"]]):
            raw_late = str(row[col_lookup["late_minutes"]]).strip().lower()
            if raw_late in ("yes", "true", "late", "y", "1"):
                explicit_late_flag = True
                explicit_late_mins = 1
            elif raw_late in ("no", "false", "on time", "n", "0", "-"):
                explicit_late_mins = 0
            else:
                m_num = re.search(r"(\d+)", raw_late)
                if m_num:
                    explicit_late_mins = int(m_num.group(1))

        late_minutes = 0
        if explicit_late_mins is not None:
            late_minutes = explicit_late_mins
            if explicit_late_flag and check_in:
                in_mins = check_in.hour * 60 + check_in.minute
                late_minutes = max(1, in_mins - threshold_minutes)
        elif check_in and status in ("present", "wfh", "half_day"):
            in_mins = check_in.hour * 60 + check_in.minute
            diff = in_mins - threshold_minutes
            if diff > late_grace_minutes:
                late_minutes = diff

        is_late = late_minutes > 0 or explicit_late_flag
        leave_type = str(row[col_lookup["leave_type"]]).strip() if "leave_type" in col_lookup and pd.notna(row[col_lookup["leave_type"]]) else None
        leave_status = str(row[col_lookup["leave_status"]]).strip().lower() if "leave_status" in col_lookup and pd.notna(row[col_lookup["leave_status"]]) else None
        leave_balance = _parse_float_val(row[col_lookup["leave_balance"]]) if "leave_balance" in col_lookup else None
        remarks = str(row[col_lookup["remarks"]]).strip() if "remarks" in col_lookup and pd.notna(row[col_lookup["remarks"]]) else None

        if status == "absent" and leave_type:
            status = "on_leave"

        parsed_rows.append(
            ParsedHrmsRow(
                row_number=excel_row_num,
                attendance_date=att_date,
                raw_employee_code=raw_code,
                raw_employee_name=raw_name,
                raw_email=raw_email,
                status=status,
                check_in=check_in,
                check_out=check_out,
                work_hours=work_hours,
                late_minutes=late_minutes,
                is_late=is_late,
                leave_type=leave_type,
                leave_status=leave_status,
                leave_balance=leave_balance,
                remarks=remarks,
            )
        )

    return parsed_rows, headers, col_lookup, errors


def parse_hrms_excel(
    file_bytes: bytes,
    *,
    default_date: date,
    standard_checkin_str: str = "09:30",
    late_grace_minutes: int = 15,
) -> tuple[list[ParsedHrmsRow], list[dict]]:
    """Backward-compatible wrapper returning (parsed_rows, errors)."""
    rows, _, _, errors = parse_hrms_excel_detailed(
        file_bytes,
        default_date=default_date,
        standard_checkin_str=standard_checkin_str,
        late_grace_minutes=late_grace_minutes,
    )
    return rows, errors


def generate_hrms_template_xlsx() -> bytes:
    """Generate a clean blank HRMS attendance Excel template (no invented employee rows)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "HRMS Attendance"

    headers = [
        "Employee ID",
        "Employee Name",
        "Email",
        "Attendance Date",
        "Status",
        "Check-in Time",
        "Check-out Time",
        "Working Hours",
        "Late Arrival",
        "Leave Type",
        "Leave Status",
        "Leave Balance",
        "Remarks",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="0B1F3A", end_color="0B1F3A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        ws.column_dimensions[get_column_letter(col_idx)].width = 18

    notes = wb.create_sheet(title="Instructions")
    notes.append(["Field", "Accepted Values / Notes"])
    notes.append(["Employee ID", "Unique employee code (e.g., EMP001) - primary matching key"])
    notes.append(["Employee Name", "Full name or configured alias"])
    notes.append(["Attendance Date", "YYYY-MM-DD or DD/MM/YYYY"])
    notes.append(["Status", "present, wfh, absent, half_day, on_leave, holiday, weekend"])
    notes.append(["Check-in / Check-out", "24-hour HH:MM (e.g., 09:35, 18:30)"])
    notes.append(["Late Arrival", "Integer minutes or Yes/No (auto-calculated from Check-in if omitted)"])
    notes.append(["Leave Status / Balance", "approved/pending/rejected and numeric days remaining"])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
