"""Phase 1 tests: business-day resolution for the challenge engine.

Covers the configurable working week (5/6/7-day), holidays, HRMS statuses,
leave, absence, timezone handling, and the excused-day rules that keep streaks
fair.
"""

from datetime import date, datetime, timezone

from app.models.employee import Employee
from app.models.operations import LeaveRecord
from app.models.uploads import HrmsAttendanceRecord, UploadBatch
from app.models.user import User
from app.services.business_day_service import (
    DEFAULT_WORKING_DAYS,
    REASON_ABSENT,
    REASON_BUSINESS,
    REASON_HOLIDAY,
    REASON_LEAVE,
    REASON_WEEKEND,
    business_days,
    expected_days,
    get_org_timezone,
    parse_holiday_calendar,
    parse_working_days,
    resolve_day,
    resolve_day_for_user,
    resolve_day_inputs,
    today_in_org_timezone,
    week_bounds,
)
from app.services.settings_service import set_setting
from tests.conftest import login_headers

SIX_DAY_WEEK = "mon,tue,wed,thu,fri,sat"
WEEK_START = date(2026, 12, 14)  # Monday
WEEK_END = date(2026, 12, 20)  # Sunday


# --------------------------------------------------------------------------
# Pure functions (no database)
# --------------------------------------------------------------------------


def test_parse_working_days():
    assert parse_working_days(None) == DEFAULT_WORKING_DAYS
    assert parse_working_days("") == DEFAULT_WORKING_DAYS
    assert parse_working_days("MON, Tue ,sat") == {"mon", "tue", "sat"}
    assert parse_working_days("mon,tue,wed,thu,fri,sat,sun") == set(
        ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    )
    # Invalid entries fall back to the safe default instead of an empty week.
    assert parse_working_days("foo,bar") == DEFAULT_WORKING_DAYS


def test_parse_holiday_calendar():
    assert parse_holiday_calendar(None) == set()
    assert parse_holiday_calendar("") == set()
    assert parse_holiday_calendar("[]") == set()
    assert parse_holiday_calendar('["2026-01-26", "bad-date"]') == {date(2026, 1, 26)}
    assert parse_holiday_calendar('["2026-01-26", {"date": "2026-03-04"}]') == {
        date(2026, 1, 26),
        date(2026, 3, 4),
    }
    # A plain non-JSON string is treated as a single ISO date.
    assert parse_holiday_calendar("2026-08-15") == {date(2026, 8, 15)}


def test_resolve_day_inputs_precedence():
    saturday = date(2026, 12, 19)
    five_day = {"mon", "tue", "wed", "thu", "fri"}
    six_day = five_day | {"sat"}

    assert resolve_day_inputs(saturday, working_days=five_day).reason == REASON_WEEKEND
    assert resolve_day_inputs(saturday, working_days=six_day).reason == REASON_BUSINESS
    # HRMS "weekend" must not override a configured working Saturday.
    assert resolve_day_inputs(saturday, working_days=six_day, hrms_status="weekend").reason == REASON_BUSINESS
    # Explicit holiday wins.
    assert (
        resolve_day_inputs(
            saturday,
            working_days=six_day,
            holidays={saturday},
            hrms_status="present",
        ).reason
        == REASON_HOLIDAY
    )
    assert resolve_day_inputs(saturday, working_days=six_day, hrms_status="holiday").reason == REASON_HOLIDAY
    # Holiday takes precedence over leave.
    assert (
        resolve_day_inputs(
            saturday,
            working_days=six_day,
            holidays={saturday},
            has_approved_leave=True,
        ).reason
        == REASON_HOLIDAY
    )
    assert resolve_day_inputs(saturday, working_days=six_day, has_approved_leave=True).reason == REASON_LEAVE
    assert resolve_day_inputs(saturday, working_days=six_day, hrms_status="on_leave").reason == REASON_LEAVE
    assert resolve_day_inputs(saturday, working_days=six_day, hrms_status="absent").reason == REASON_ABSENT
    half_day = resolve_day_inputs(saturday, working_days=six_day, hrms_status="half_day")
    assert half_day.reason == REASON_BUSINESS
    assert half_day.counts_for_mission and half_day.counts_for_streak
    # Excused days never count.
    for status in ("holiday", "on_leave", "absent"):
        info = resolve_day_inputs(saturday, working_days=six_day, hrms_status=status)
        assert info.is_excused
        assert not info.counts_for_mission
        assert not info.counts_for_streak


def test_week_bounds():
    assert week_bounds(date(2026, 12, 10)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert week_bounds(date(2026, 12, 14)) == (WEEK_START, WEEK_END)
    # Sunday still belongs to the Monday-started week.
    assert week_bounds(WEEK_END) == (WEEK_START, WEEK_END)


def test_today_in_org_timezone():
    # 20:00 UTC = 01:30 IST next day.
    now_utc = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
    assert today_in_org_timezone({"org_timezone": "Asia/Kolkata"}, now=now_utc) == date(2026, 12, 11)
    assert today_in_org_timezone({"org_timezone": "UTC"}, now=now_utc) == date(2026, 12, 10)
    # Unknown timezone falls back to Asia/Kolkata.
    assert get_org_timezone({"org_timezone": "Mars/Base"}) == get_org_timezone({})


# --------------------------------------------------------------------------
# Database-backed integration tests
# --------------------------------------------------------------------------


def _make_employee(db, code: str = "BD001") -> Employee:
    emp = Employee(
        employee_code=code,
        full_name=f"Biz Day {code}",
        email=f"{code.lower()}@company.com",
        department="Engineering",
        designation="Engineer",
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp


def _add_hrms(db, employee_id: int, day: date, status: str) -> HrmsAttendanceRecord:
    batch = UploadBatch(batch_type="hrms_excel", report_date=day)
    db.add(batch)
    db.flush()
    rec = HrmsAttendanceRecord(
        batch_id=batch.id,
        employee_id=employee_id,
        attendance_date=day,
        raw_employee_name="Biz Day",
        status=status,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def _add_leave(db, employee_id: int, start: date, end: date, status: str = "approved") -> None:
    db.add(
        LeaveRecord(
            employee_id=employee_id,
            leave_type="Casual Leave",
            start_date=start,
            end_date=end,
            days_count=float((end - start).days + 1),
            status=status,
        )
    )
    db.commit()


def test_six_day_week_counts_saturday(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        days = business_days(db, emp.id, WEEK_START, WEEK_END)
        assert len(days) == 6
        assert date(2026, 12, 19) in days  # Saturday works
        assert date(2026, 12, 20) not in days  # Sunday off


def test_holiday_calendar_reduces_expected_days(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        set_setting(db, "holiday_calendar", '["2026-12-16"]')  # Wednesday
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 5
        info = resolve_day(db, emp.id, date(2026, 12, 16))
        assert info.reason == REASON_HOLIDAY and info.is_excused


def test_hrms_holiday_on_working_saturday(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        _add_hrms(db, emp.id, date(2026, 12, 19), "holiday")
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 5
        assert resolve_day(db, emp.id, date(2026, 12, 19)).reason == REASON_HOLIDAY


def test_hrms_weekend_on_working_saturday_is_ignored(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        _add_hrms(db, emp.id, date(2026, 12, 19), "weekend")
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 6
        assert resolve_day(db, emp.id, date(2026, 12, 19)).reason == REASON_BUSINESS


def test_leave_and_absence_are_excused(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        _add_leave(db, emp.id, date(2026, 12, 15), date(2026, 12, 15))  # Tuesday
        _add_hrms(db, emp.id, date(2026, 12, 14), "absent")  # Monday
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 4
        assert resolve_day(db, emp.id, date(2026, 12, 15)).reason == REASON_LEAVE
        assert resolve_day(db, emp.id, date(2026, 12, 14)).reason == REASON_ABSENT


def test_pending_leave_is_not_excused(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        _add_leave(db, emp.id, WEEK_START, WEEK_START, status="pending")
        assert resolve_day(db, emp.id, WEEK_START).reason == REASON_BUSINESS


def test_default_five_day_week(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 5
        assert resolve_day(db, emp.id, WEEK_END).reason == REASON_WEEKEND


def test_full_week_leave_gives_zero_expected_days(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        _add_leave(db, emp.id, WEEK_START, WEEK_END)
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 0


def test_latest_hrms_row_wins(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        day = date(2026, 12, 15)
        _add_hrms(db, emp.id, day, "holiday")
        _add_hrms(db, emp.id, day, "present")
        assert resolve_day(db, emp.id, day).reason == REASON_BUSINESS


def test_invalid_holiday_calendar_is_ignored(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "holiday_calendar", "not-a-calendar")
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 5


def test_resolve_day_for_user_uses_linked_employee(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        emp = _make_employee(db)
        user = User(
            email="bd-employee@company.com",
            full_name="BD Employee",
            password_hash="x",
            role="employee",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        emp.user_id = user.id
        db.commit()
        _add_leave(db, emp.id, date(2026, 12, 15), date(2026, 12, 15))

        assert resolve_day_for_user(db, user.id, date(2026, 12, 15)).reason == REASON_LEAVE
        # A reviewer without an employee profile is resolved org-wide.
        assert resolve_day_for_user(db, 999_999, date(2026, 12, 15)).counts_for_mission


def test_holiday_calendar_roundtrip_through_settings_api(test_env):
    """The Config Center can store the holiday calendar and the resolver reads it."""
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    res = client.put(
        "/api/settings",
        headers=admin_h,
        json={"settings": {"holiday_calendar": '["2026-12-16"]'}},
    )
    assert res.status_code == 200, res.text

    rows = client.get("/api/settings", headers=admin_h).json()
    row = next(r for r in rows if r["key"] == "holiday_calendar")
    assert row["value"] == '["2026-12-16"]'

    with SessionLocal() as db:
        emp = _make_employee(db)
        set_setting(db, "working_days", SIX_DAY_WEEK)
        assert resolve_day(db, emp.id, date(2026, 12, 16)).reason == REASON_HOLIDAY
        assert expected_days(db, emp.id, WEEK_START, WEEK_END) == 5
