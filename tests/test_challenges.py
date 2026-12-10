"""Phase 3 tests: challenge engine (XP ledger, missions, streaks, badges, API)."""

from datetime import date

from app.core.security import hash_password
from app.models.challenges import ChallengeCatalog, UserStats, XpEvent
from app.models.employee import Employee
from app.models.user import User
from app.services.challenge_service import (
    award_xp,
    build_weekly_digest,
    compute_leaderboard,
    create_kudos,
    ensure_instances,
    get_my_summary,
    get_season_history,
    kudos_recipients,
    list_kudos,
    progress_missions,
    record_for_employee,
    refresh_all_challenges,
    send_weekly_digests,
    update_streak,
)
from app.services.scheduler_service import get_job_handler
from app.services.settings_service import set_setting
from tests.conftest import login_headers

SIX_DAY_WEEK = "mon,tue,wed,thu,fri,sat"
WEEK_START = date(2026, 11, 23)  # Monday
WEEK_END = date(2026, 11, 29)  # Sunday


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _allow_backdating(db) -> None:
    """Tests use fixed past dates; lift the backdate window for them."""
    set_setting(db, "challenge_backdate_days", "3650")


def _make_user(db, email: str, role: str, full_name: str | None = None) -> User:
    user = User(
        email=email,
        full_name=full_name or email.split("@")[0],
        password_hash=hash_password("Password1!"),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _make_employee_user(db, code: str, department: str = "Engineering") -> tuple[User, Employee]:
    user = _make_user(db, f"{code.lower()}@co.com", "employee", f"User {code}")
    emp = Employee(
        employee_code=code,
        full_name=f"User {code}",
        email=f"{code.lower()}@co.com",
        department=department,
        designation="Engineer",
        user_id=user.id,
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return user, emp


def _award(db, user: User, event_key: str, source_id: int = 1, day: date | None = None, points: int | None = None):
    event = award_xp(db, user, event_key, "test", source_id, points=points, event_date=day)
    db.commit()
    return event


# --------------------------------------------------------------------------
# catalog + XP ledger
# --------------------------------------------------------------------------


def test_challenge_catalog_and_badges_are_seeded(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        assert db.query(ChallengeCatalog).count() >= 16
        keys = {key for (key,) in db.query(ChallengeCatalog.key).all()}
        assert {"emp_eod_week", "pm_verify_week", "hr_eval_week", "sa_backup_week"} <= keys


def test_xp_award_is_idempotent_per_source(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user = _make_user(db, "idem@co.com", "hr")
        first = _award(db, user, "daily_reviewed", source_id=42, day=WEEK_START)
        second = _award(db, user, "daily_reviewed", source_id=42, day=WEEK_START)
        assert first is not None and second is None
        stats = db.get(UserStats, user.id)
        assert stats.xp_total == first.points
        assert db.query(XpEvent).filter(XpEvent.user_id == user.id).count() == 1


def test_daily_xp_cap(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        set_setting(db, "challenge_daily_xp_cap", "20")
        user = _make_user(db, "cap@co.com", "hr")
        first = _award(db, user, "daily_reviewed", source_id=1, day=WEEK_START, points=15)
        second = _award(db, user, "daily_reviewed", source_id=2, day=WEEK_START, points=15)
        third = _award(db, user, "daily_reviewed", source_id=3, day=WEEK_START, points=15)
        assert first.points == 15
        assert second.points == 5  # capped to the remaining 5
        assert third is None
        assert db.get(UserStats, user.id).xp_total == 20


def test_backdated_events_beyond_window_are_ignored(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        set_setting(db, "challenge_backdate_days", "0")
        user = _make_user(db, "old@co.com", "hr")
        assert award_xp(db, user, "daily_reviewed", "test", 1, event_date=date(2020, 1, 1)) is None


# --------------------------------------------------------------------------
# working-day scaling (6-day week + holiday)
# --------------------------------------------------------------------------


def test_weekly_mission_scales_with_six_day_week_and_holiday(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        set_setting(db, "working_days", SIX_DAY_WEEK)
        user, _emp = _make_employee_user(db, "SCALE1")

        instances = ensure_instances(db, user, WEEK_START)
        eod_week = next(i for i in instances if db.get(ChallengeCatalog, i.catalog_id).key == "emp_eod_week")
        assert eod_week.expected_days == 6
        assert eod_week.target_value == 6  # ceil(0.9 * 6)

        set_setting(db, "holiday_calendar", '["2026-11-25"]')
        instances = ensure_instances(db, user, WEEK_START)
        eod_week = next(i for i in instances if db.get(ChallengeCatalog, i.catalog_id).key == "emp_eod_week")
        assert eod_week.expected_days == 5
        assert eod_week.target_value == 5  # ceil(0.9 * 5)


def test_full_week_leave_marks_mission_excused(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        from app.models.operations import LeaveRecord

        user, emp = _make_employee_user(db, "LEAVE1")
        db.add(
            LeaveRecord(
                employee_id=emp.id,
                leave_type="Earned Leave",
                start_date=WEEK_START,
                end_date=WEEK_END,
                days_count=7,
                status="approved",
            )
        )
        db.commit()
        instances = ensure_instances(db, user, WEEK_START)
        daily_weekly = [
            i for i in instances
            if db.get(ChallengeCatalog, i.catalog_id).cadence in ("daily", "weekly")
        ]
        assert daily_weekly and all(i.status == "excused" for i in daily_weekly)


# --------------------------------------------------------------------------
# streaks
# --------------------------------------------------------------------------


def test_streak_freezes_on_holiday_and_leave(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user, emp = _make_employee_user(db, "STREAK1")
        monday = WEEK_START
        tuesday = date(2026, 11, 24)
        wednesday = date(2026, 11, 25)
        thursday = date(2026, 11, 26)

        _award(db, user, "daily_reviewed", source_id=1, day=monday)
        stats = update_streak(db, user, monday)
        db.commit()
        assert stats.current_streak == 1

        # Holiday Tuesday: frozen, not broken.
        set_setting(db, "holiday_calendar", '["2026-11-24"]')
        stats = update_streak(db, user, tuesday)
        db.commit()
        assert stats.current_streak == 1

        # Approved leave Wednesday: frozen too.
        from app.models.operations import LeaveRecord

        db.add(
            LeaveRecord(
                employee_id=emp.id,
                leave_type="Sick Leave",
                start_date=wednesday,
                end_date=wednesday,
                days_count=1,
                status="approved",
            )
        )
        db.commit()
        stats = update_streak(db, user, wednesday)
        db.commit()
        assert stats.current_streak == 1

        # Activity on Thursday: streak grows from the frozen value.
        _award(db, user, "daily_reviewed", source_id=2, day=thursday)
        stats = update_streak(db, user, thursday)
        db.commit()
        assert stats.current_streak == 2

        # Missing a business day resets it.
        stats = update_streak(db, user, date(2026, 11, 30))
        db.commit()
        assert stats.current_streak == 0
        assert stats.best_streak == 2


# --------------------------------------------------------------------------
# missions
# --------------------------------------------------------------------------


def test_daily_mission_completes_and_awards_bonus(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user, _emp = _make_employee_user(db, "MISSION1")
        _award(db, user, "eod_submitted", source_id=10, day=WEEK_START)
        instances = progress_missions(db, user, WEEK_START)
        db.commit()

        eod_daily = next(
            i for i in instances if db.get(ChallengeCatalog, i.catalog_id).key == "emp_eod_daily"
        )
        assert eod_daily.status == "completed"
        assert eod_daily.xp_awarded == 10
        stats = db.get(UserStats, user.id)
        assert stats.xp_total == 20  # 10 event + 10 mission bonus


def test_pct_mission_counts_distinct_dates(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user, _emp = _make_employee_user(db, "PCT1")
        for idx, day in enumerate([WEEK_START, date(2026, 11, 24), date(2026, 11, 25)]):
            _award(db, user, "eod_on_time", source_id=idx + 1, day=day)
        instances = progress_missions(db, user, date(2026, 11, 25))
        db.commit()
        eod_week = next(i for i in instances if db.get(ChallengeCatalog, i.catalog_id).key == "emp_eod_week")
        assert eod_week.progress_value == 3.0
        assert eod_week.target_value == 5.0  # ceil(0.9 * 5 working days)
        assert eod_week.status == "pending"


def test_record_for_employee_only_when_linked(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user, emp = _make_employee_user(db, "LINK1")
        events = record_for_employee(db, emp.id, "task_completed", "task", 7, event_date=WEEK_START)
        assert len(events) == 1 and events[0].user_id == user.id

        lonely = Employee(
            employee_code="NOLINK1",
            full_name="No Login",
            email="nologin@co.com",
            department="Engineering",
            designation="Engineer",
        )
        db.add(lonely)
        db.commit()
        assert record_for_employee(db, lonely.id, "task_completed", "task", 8) == []


# --------------------------------------------------------------------------
# API + leaderboard + scheduler
# --------------------------------------------------------------------------


def test_challenges_me_api_returns_own_summary(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        _make_user(db, "api-ch@co.com", "hr", "API Challenger")
    headers = login_headers(client, "api-ch@co.com", "Password1!")
    res = client.get("/api/challenges/me", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert {"stats", "today_missions", "weekly_missions", "badges", "recent_xp", "level_title"} <= set(body)
    assert body["stats"]["xp_total"] == 0


def test_leaderboard_aggregates_by_team(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        u1, _e1 = _make_employee_user(db, "TEAM1", department="Engineering")
        u2, _e2 = _make_employee_user(db, "TEAM2", department="Engineering")
        u3, _e3 = _make_employee_user(db, "TEAM3", department="QA")
        _award(db, u1, "task_completed", source_id=1, day=WEEK_START)
        _award(db, u2, "task_completed", source_id=2, day=WEEK_START)
        _award(db, u3, "task_completed", source_id=3, day=WEEK_START)
        db.commit()
        board = compute_leaderboard(db, WEEK_START)
        teams = {row["team"]: row for row in board["teams"]}
        assert teams["Engineering"]["members"] == 2
        assert teams["Engineering"]["xp"] == teams["QA"]["xp"] * 2
        assert teams["Engineering"]["target"] == 200
        assert teams["Engineering"]["pct"] == 20
        my_board = compute_leaderboard(db, WEEK_START, user=u1)
        assert my_board["my_team"] == "Engineering"
        assert my_board["my_rank"] == 1

    headers = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    res = client.get("/api/challenges/leaderboard", headers=headers)
    assert res.status_code == 200
    assert res.json()["enabled"] is True


def test_leaderboard_can_be_disabled(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        set_setting(db, "challenge_leaderboard_enabled", "false")
    headers = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    body = client.get("/api/challenges/leaderboard", headers=headers).json()
    assert body["enabled"] is False


def test_calendar_api_reflects_six_day_week_and_holiday(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        set_setting(db, "working_days", SIX_DAY_WEEK)
        set_setting(db, "holiday_calendar", '["2026-11-25"]')
    headers = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    res = client.get("/api/challenges/calendar?month=2026-11", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    days = {row["date"]: row for row in body["days"]}
    assert days["2026-11-25"]["reason"] == "holiday"
    assert days["2026-11-29"]["reason"] == "weekend"  # Sunday
    assert days["2026-11-28"]["counts"] is True  # Saturday works
    assert body["expected_days"] > 0


def test_refresh_job_is_registered_and_runs(test_env):
    _, SessionLocal = test_env
    assert get_job_handler("challenge_refresh") is not None
    with SessionLocal() as db:
        result = refresh_all_challenges(db)
        assert result["users"] >= 1
        assert "date" in result


def test_summary_excludes_other_users(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        u1 = _make_user(db, "sum1@co.com", "hr")
        u2 = _make_user(db, "sum2@co.com", "hr")
        _award(db, u1, "daily_reviewed", source_id=1, day=WEEK_START)
        _award(db, u2, "daily_reviewed", source_id=2, day=WEEK_START)
        s1 = get_my_summary(db, u1, WEEK_START)
        s2 = get_my_summary(db, u2, WEEK_START)
        assert s1["stats"]["xp_total"] == 5
        assert s2["stats"]["xp_total"] == 5
        assert all("user_id" not in m for m in s1["weekly_missions"])


def test_target_pct_setting_overrides_mission_target(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        set_setting(db, "working_days", SIX_DAY_WEEK)
        set_setting(db, "challenge_target_pct", "0.5")
        user, _emp = _make_employee_user(db, "PCTCFG")
        instances = ensure_instances(db, user, WEEK_START)
        eod_week = next(i for i in instances if db.get(ChallengeCatalog, i.catalog_id).key == "emp_eod_week")
        assert eod_week.expected_days == 6
        assert eod_week.target_value == 3  # ceil(0.5 * 6)


def test_disabled_challenges_do_not_award_or_create(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        set_setting(db, "challenge_enabled", "false")
        user = _make_user(db, "off@co.com", "hr")
        assert award_xp(db, user, "daily_reviewed", "test", 1, event_date=WEEK_START) is None
        assert ensure_instances(db, user, WEEK_START) == []


def test_challenge_api_requires_auth_and_allows_employee(test_env):
    client, SessionLocal = test_env
    assert client.get("/api/challenges/me").status_code == 401
    assert client.get("/api/challenges/leaderboard").status_code == 401

    with SessionLocal() as db:
        _make_employee_user(db, "CHAPIEMP")
    headers = login_headers(client, "chapiemp@co.com", "Password1!")
    assert client.get("/api/challenges/me", headers=headers).status_code == 200
    assert client.get("/api/challenges/calendar", headers=headers).status_code == 200
    assert client.get("/api/challenges/leaderboard", headers=headers).status_code == 200


def test_summary_includes_earned_badge(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user = _make_user(db, "badge@co.com", "hr")
        _award(db, user, "daily_reviewed", source_id=1, day=WEEK_START)
        summary = get_my_summary(db, user, WEEK_START)
        assert "first_steps" in {b["key"] for b in summary["badges"]}


def test_challenges_config_tab_is_available(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    tabs = client.get("/api/config-center/tabs", headers=admin_h).json()["tabs"]
    assert "challenges" in tabs
    settings = client.get("/api/config-center/settings/challenges", headers=admin_h).json()["settings"]
    assert {"challenge_enabled", "challenge_target_pct", "challenge_daily_xp_cap"} <= set(settings)


# --------------------------------------------------------------------------
# Phase 6: kudos, seasons, team challenges, weekly digest
# --------------------------------------------------------------------------


def test_kudos_recipients_scope_and_reward(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        u1, _e1 = _make_employee_user(db, "KUD1", department="Engineering")
        u2, _e2 = _make_employee_user(db, "KUD2", department="Engineering")
        u3, _e3 = _make_employee_user(db, "KUD3", department="QA")

        recipients = {r["user_id"] for r in kudos_recipients(db, u1)}
        assert u2.id in recipients
        assert u3.id not in recipients  # outside the employee's department

        kudos = create_kudos(db, u1, u2.id, "Great sprint support!")
        assert kudos.from_user_id == u1.id and kudos.to_user_id == u2.id
        assert db.get(UserStats, u2.id).xp_total == 5  # kudos reward

        received = list_kudos(db, u2, box="received")
        assert len(received) == 1 and received[0]["from_name"] == u1.full_name
        assert list_kudos(db, u2, box="sent") == []

        import pytest

        with pytest.raises(ValueError):
            create_kudos(db, u1, u1.id, "Self praise")
        with pytest.raises(PermissionError):
            create_kudos(db, u1, u3.id, "Out of scope")


def test_kudos_daily_limit(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        u1, _e1 = _make_employee_user(db, "LIM1", department="Engineering")
        u2, _e2 = _make_employee_user(db, "LIM2", department="Engineering")
        for i in range(5):
            create_kudos(db, u1, u2.id, f"Thanks {i}")
        import pytest

        with pytest.raises(ValueError):
            create_kudos(db, u1, u2.id, "One too many")


def test_kudos_api_roundtrip(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        recipient, _emp = _make_employee_user(db, "KAPI2")
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    recipients = client.get("/api/challenges/kudos/recipients", headers=admin_h).json()
    assert any(r["user_id"] == recipient.id for r in recipients)

    sent = client.post(
        "/api/challenges/kudos",
        headers=admin_h,
        json={"to_user_id": recipient.id, "message": "Great work on the release"},
    )
    assert sent.status_code == 201, sent.text

    emp_h = login_headers(client, "kapi2@co.com", "Password1!")
    received = client.get("/api/challenges/kudos?box=received", headers=emp_h).json()
    assert received and received[0]["message"] == "Great work on the release"


def test_season_history_aggregates_months(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user = _make_user(db, "season@co.com", "hr")
        _award(db, user, "daily_reviewed", source_id=1, day=date(2026, 11, 3))
        _award(db, user, "daily_reviewed", source_id=2, day=date(2026, 12, 1))
        history = get_season_history(db, user)
        months = {row["month"]: row for row in history["months"]}
        assert months["2026-11"]["xp"] == 5
        assert months["2026-12"]["xp"] == 5


def test_weekly_digest_context_and_send(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        _allow_backdating(db)
        user, _emp = _make_employee_user(db, "DIGEST1")
        _award(db, user, "task_completed", source_id=1, day=WEEK_START)
        # 2026-12-02 is Wednesday: last week = 2026-11-23..2026-11-29
        context = build_weekly_digest(db, user, date(2026, 12, 2))
        assert context["period"] == "2026-11-23 to 2026-11-29"
        assert context["xp"] == 20
        assert {"recipient_name", "level", "level_title", "streak", "missions_completed", "missions_total", "top_team"} <= set(context)

        result = send_weekly_digests(db)
        assert result["recipients"] >= 1
        assert result["sent"] == 0  # SMTP credentials are not configured in tests
        assert result["errors"] == []


def test_weekly_digest_job_is_registered(test_env):
    assert get_job_handler("challenge_weekly_digest") is not None
