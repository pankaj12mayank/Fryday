"""Business-day resolution shared by the challenge engine.

Single source of truth for deciding whether a calendar date is a working day
for an employee, taking into account the configurable working week
(5/6/7-day), the organization holiday calendar, HRMS holiday rows, approved
leave, and absence.

Rules (strict precedence):

1. A weekday not listed in ``working_days`` is a weekend.
2. An explicit holiday (Config Center holiday calendar or an HRMS ``holiday``
   row) is a holiday. HRMS ``weekend`` rows are deliberately ignored here:
   the working week decides weekends, so a 6-day organization keeps its
   working Saturday even if HRMS marks that Saturday as a weekend.
3. Approved leave (``LeaveRecord`` covering the date) or HRMS ``on_leave``
   is leave.
4. HRMS ``absent`` is absence.
5. Everything else is a business day.

Weekends, holidays, leave, and absence are *excused*: they neither break a
streak nor count towards weekly mission targets. All date math happens in the
organization timezone (``org_timezone`` setting, ``Asia/Kolkata`` by default).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.operations import LeaveRecord
from app.models.uploads import HrmsAttendanceRecord
from app.services.settings_service import get_settings_map

WEEKDAY_NAMES: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_WORKING_DAYS: frozenset[str] = frozenset({"mon", "tue", "wed", "thu", "fri"})
DEFAULT_TIMEZONE = "Asia/Kolkata"

REASON_BUSINESS = "business"
REASON_WEEKEND = "weekend"
REASON_HOLIDAY = "holiday"
REASON_LEAVE = "leave"
REASON_ABSENT = "absent"


@dataclass(frozen=True)
class DayInfo:
    """Resolved classification of one calendar date for one employee."""

    day: date
    is_working_weekday: bool
    is_holiday: bool = False
    is_leave: bool = False
    is_absent: bool = False
    reason: str = REASON_BUSINESS

    @property
    def is_excused(self) -> bool:
        """True when the day must not break a streak or count in a target."""
        return self.reason != REASON_BUSINESS

    @property
    def counts_for_streak(self) -> bool:
        return self.reason == REASON_BUSINESS

    @property
    def counts_for_mission(self) -> bool:
        return self.reason == REASON_BUSINESS


def parse_working_days(raw: object) -> frozenset[str]:
    """Parse the ``working_days`` setting (``mon,tue,...``) into weekday keys.

    Unknown entries are dropped and the default Monday-Friday week is used when
    nothing valid remains, so a bad Config Center value cannot disable the app.
    """
    if not isinstance(raw, str) or not raw.strip():
        return DEFAULT_WORKING_DAYS
    days = {part.strip().lower()[:3] for part in raw.split(",") if part.strip()}
    valid = days & set(WEEKDAY_NAMES)
    return frozenset(valid) if valid else DEFAULT_WORKING_DAYS


def get_org_timezone(settings_map: Mapping[str, object] | None = None) -> ZoneInfo:
    """Return the organization timezone, falling back to Asia/Kolkata."""
    name = str((settings_map or {}).get("org_timezone") or DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def today_in_org_timezone(
    settings_map: Mapping[str, object] | None = None,
    now: datetime | None = None,
) -> date:
    """Current date in the organization timezone (not the server's timezone)."""
    tz = get_org_timezone(settings_map)
    if now is None:
        return datetime.now(tz).date()
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    return now.astimezone(tz).date()


def parse_holiday_calendar(raw: object) -> set[date]:
    """Parse the ``holiday_calendar`` setting into a set of dates.

    Accepts a JSON string (as stored in ``system_settings``), an already
    decoded list, or a single ISO date string. Items may be ISO strings
    (``2026-01-26``), dates, or dicts carrying a ``date`` key. Invalid items are
    skipped rather than failing the whole calendar.
    """
    if raw is None:
        return set()
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return set()
        try:
            items: object = json.loads(text)
        except json.JSONDecodeError:
            items = [text]
    else:
        items = raw
    if isinstance(items, (str, date, dict)):
        items = [items]
    if not isinstance(items, (list, tuple)):
        return set()

    holidays: set[date] = set()
    for item in items:
        if isinstance(item, datetime):
            holidays.add(item.date())
        elif isinstance(item, date):
            holidays.add(item)
        elif isinstance(item, str):
            try:
                holidays.add(date.fromisoformat(item.strip()[:10]))
            except ValueError:
                continue
        elif isinstance(item, dict) and item.get("date"):
            try:
                holidays.add(date.fromisoformat(str(item["date"]).strip()[:10]))
            except ValueError:
                continue
    return holidays


def resolve_day_inputs(
    target_date: date,
    *,
    working_days: frozenset[str] | set[str] | None = None,
    holidays: set[date] | None = None,
    hrms_status: str | None = None,
    has_approved_leave: bool = False,
) -> DayInfo:
    """Pure classification of a date from already-loaded inputs (unit-testable)."""
    days = working_days if working_days is not None else DEFAULT_WORKING_DAYS
    holiday_set = holidays or set()
    status = (hrms_status or "").strip().lower()

    is_working_weekday = WEEKDAY_NAMES[target_date.weekday()] in days
    if not is_working_weekday:
        return DayInfo(day=target_date, is_working_weekday=False, reason=REASON_WEEKEND)
    if target_date in holiday_set or status == "holiday":
        return DayInfo(day=target_date, is_working_weekday=True, is_holiday=True, reason=REASON_HOLIDAY)
    if has_approved_leave or status == "on_leave":
        return DayInfo(day=target_date, is_working_weekday=True, is_leave=True, reason=REASON_LEAVE)
    if status == "absent":
        return DayInfo(day=target_date, is_working_weekday=True, is_absent=True, reason=REASON_ABSENT)
    return DayInfo(day=target_date, is_working_weekday=True, reason=REASON_BUSINESS)


def _latest_hrms_status(db: Session, employee_id: int, target_date: date) -> str | None:
    row = (
        db.query(HrmsAttendanceRecord.status)
        .filter(
            HrmsAttendanceRecord.employee_id == employee_id,
            HrmsAttendanceRecord.attendance_date == target_date,
        )
        .order_by(HrmsAttendanceRecord.id.desc())
        .first()
    )
    return row[0] if row else None


def _has_approved_leave(db: Session, employee_id: int, target_date: date) -> bool:
    return (
        db.query(LeaveRecord.id)
        .filter(
            LeaveRecord.employee_id == employee_id,
            LeaveRecord.status == "approved",
            LeaveRecord.start_date <= target_date,
            LeaveRecord.end_date >= target_date,
        )
        .first()
        is not None
    )


def resolve_day(
    db: Session,
    employee_id: int | None,
    target_date: date,
    settings_map: Mapping[str, object] | None = None,
) -> DayInfo:
    """Classify ``target_date`` for an employee (or org-wide when ``None``)."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    working_days = parse_working_days(smap.get("working_days"))
    holidays = parse_holiday_calendar(smap.get("holiday_calendar"))

    hrms_status: str | None = None
    has_leave = False
    if employee_id is not None:
        hrms_status = _latest_hrms_status(db, employee_id, target_date)
        has_leave = _has_approved_leave(db, employee_id, target_date)

    return resolve_day_inputs(
        target_date,
        working_days=working_days,
        holidays=holidays,
        hrms_status=hrms_status,
        has_approved_leave=has_leave,
    )


def resolve_day_for_user(
    db: Session,
    user_id: int,
    target_date: date,
    settings_map: Mapping[str, object] | None = None,
) -> DayInfo:
    """Classify a date for a user account (reviewers without a profile stay org-wide)."""
    emp = db.query(Employee).filter(Employee.user_id == user_id).first()
    return resolve_day(db, emp.id if emp else None, target_date, settings_map=settings_map)


def _hrms_status_map(db: Session, employee_id: int, start_date: date, end_date: date) -> dict[date, str]:
    """Latest HRMS status per date for a range (2 queries total per range)."""
    rows = (
        db.query(HrmsAttendanceRecord.attendance_date, HrmsAttendanceRecord.status)
        .filter(
            HrmsAttendanceRecord.employee_id == employee_id,
            HrmsAttendanceRecord.attendance_date >= start_date,
            HrmsAttendanceRecord.attendance_date <= end_date,
        )
        .order_by(HrmsAttendanceRecord.id.asc())
        .all()
    )
    # Later rows overwrite earlier ones, so the newest record wins per date.
    return {day: status for day, status in rows}


def _leave_days(db: Session, employee_id: int, start_date: date, end_date: date) -> set[date]:
    """Approved leave dates inside a range, expanded from the stored ranges."""
    rows = (
        db.query(LeaveRecord.start_date, LeaveRecord.end_date)
        .filter(
            LeaveRecord.employee_id == employee_id,
            LeaveRecord.status == "approved",
            LeaveRecord.start_date <= end_date,
            LeaveRecord.end_date >= start_date,
        )
        .all()
    )
    days: set[date] = set()
    for leave_start, leave_end in rows:
        cursor = max(leave_start, start_date)
        last = min(leave_end, end_date)
        while cursor <= last:
            days.add(cursor)
            cursor += timedelta(days=1)
    return days


def business_days(
    db: Session,
    employee_id: int | None,
    start_date: date,
    end_date: date,
    settings_map: Mapping[str, object] | None = None,
) -> list[date]:
    """Return the dates in ``[start_date, end_date]`` that count for missions."""
    if end_date < start_date:
        return []
    smap = settings_map if settings_map is not None else get_settings_map(db)
    working_days = parse_working_days(smap.get("working_days"))
    holidays = parse_holiday_calendar(smap.get("holiday_calendar"))

    hrms_by_day: dict[date, str] = {}
    leave_days: set[date] = set()
    if employee_id is not None:
        hrms_by_day = _hrms_status_map(db, employee_id, start_date, end_date)
        leave_days = _leave_days(db, employee_id, start_date, end_date)

    result: list[date] = []
    cursor = start_date
    while cursor <= end_date:
        info = resolve_day_inputs(
            cursor,
            working_days=working_days,
            holidays=holidays,
            hrms_status=hrms_by_day.get(cursor),
            has_approved_leave=cursor in leave_days,
        )
        if info.counts_for_mission:
            result.append(cursor)
        cursor += timedelta(days=1)
    return result


def expected_days(
    db: Session,
    employee_id: int | None,
    start_date: date,
    end_date: date,
    settings_map: Mapping[str, object] | None = None,
) -> int:
    """Number of mission-counting days in a range (denominator for targets)."""
    return len(business_days(db, employee_id, start_date, end_date, settings_map=settings_map))


def week_bounds(target_date: date, week_start: str = "mon") -> tuple[date, date]:
    """Monday-Sunday (or configured week start) bounds for a date."""
    start_key = week_start.strip().lower()[:3]
    start_index = WEEKDAY_NAMES.index(start_key) if start_key in WEEKDAY_NAMES else 0
    offset = (target_date.weekday() - start_index) % 7
    start = target_date - timedelta(days=offset)
    return start, start + timedelta(days=6)
