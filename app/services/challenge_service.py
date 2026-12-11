"""Challenge engine: XP ledger, missions, streaks, badges and leaderboard.

Design rules (locked with the product owner):

* Challenges never touch the official HR/PMO scores or approvals.
* XP is earned from real work events only, is idempotent per source record and
  capped per day, so it cannot be farmed.
* Missions scale with the actual business days of the period, so a 6-day week,
  a holiday, or approved leave adjusts the target automatically.
* Streaks freeze (neither grow nor break) on weekends, holidays, leave and
  absence, resolved by :mod:`app.services.business_day_service`.
* Leaderboards are team/department level only; individual employee boards are
  not exposed.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from math import ceil
import logging

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.scoping import scoped_employee_ids
from app.models.challenges import (
    Badge,
    ChallengeCatalog,
    ChallengeInstance,
    Kudos,
    UserBadge,
    UserStats,
    XpEvent,
)
from app.models.employee import Employee
from app.models.user import User
from app.services.business_day_service import (
    business_days,
    get_org_timezone,
    resolve_day_for_user,
    today_in_org_timezone,
    week_bounds,
)
from app.services.settings_service import (
    get_bool_setting,
    get_float_setting,
    get_int_setting,
    get_settings_map,
)

logger = logging.getLogger("fryday.challenges")

# ---------------------------------------------------------------- constants

LEVELS: list[tuple[int, int]] = [
    (1, 0),
    (2, 100),
    (3, 250),
    (4, 500),
    (5, 900),
    (6, 1500),
    (7, 2400),
    (8, 3600),
]
LEVEL_TITLES: dict[int, str] = {
    1: "Rookie",
    2: "Contributor",
    3: "Performer",
    4: "Achiever",
    5: "Champion",
    6: "Legend",
    7: "Master",
    8: "Fryday Icon",
}

ROLE_TEAM_LABELS: dict[str, str] = {
    "super_admin": "Leadership",
    "hr": "HR",
    "project_manager": "PMO",
    "employee": "Employees",
}

EVENT_DEFAULT_XP: dict[str, int] = {
    "eod_submitted": 10,
    "eod_on_time": 5,
    "scrum_submitted": 10,
    "task_completed": 20,
    "task_verified": 5,
    "blocker_resolved": 15,
    "hr_evaluation_submitted": 20,
    "pmo_evaluation_submitted": 20,
    "daily_reviewed": 5,
    "monthly_gate_approved": 25,
    "hrms_uploaded": 15,
    "backup_verified": 20,
    "admin_action": 5,
    "kudos_received": 5,
}

KUDOS_DAILY_LIMIT = 5
KUDOS_XP = 5
KUDOS_CATEGORIES = ("great_work", "teamwork", "helping_hand", "above_and_beyond")
TEAM_WEEKLY_XP_PER_MEMBER = 100

DEFAULT_BADGES: list[dict] = [
    {"key": "first_steps", "title": "First Steps", "description": "Earn your first XP.", "icon": "🌱", "role_scope": "all"},
    {"key": "streak_7", "title": "Week Warrior", "description": "Keep a 7-day streak.", "icon": "🔥", "role_scope": "all"},
    {"key": "streak_30", "title": "Month Master", "description": "Keep a 30-day streak.", "icon": "🏆", "role_scope": "all"},
    {"key": "xp_500", "title": "500 XP Club", "description": "Earn 500 XP.", "icon": "⭐", "role_scope": "all"},
    {"key": "xp_1500", "title": "Fryday Legend", "description": "Earn 1500 XP.", "icon": "👑", "role_scope": "all"},
]

DEFAULT_CATALOG: list[dict] = [
    # Daily
    {"key": "emp_eod_daily", "title": "Submit today's EOD", "role_scope": "employee", "cadence": "daily", "event_key": "eod_submitted", "target_value": 1, "xp_reward": 10},
    {"key": "emp_scrum_daily", "title": "Post daily Scrum", "role_scope": "employee", "cadence": "daily", "event_key": "scrum_submitted", "target_value": 1, "xp_reward": 10},
    {"key": "hr_review_daily", "title": "Clear one HR review", "role_scope": "hr", "cadence": "daily", "event_key": "daily_reviewed", "target_value": 1, "xp_reward": 10},
    {"key": "pm_verify_daily", "title": "Verify one delivery", "role_scope": "project_manager", "cadence": "daily", "event_key": "task_verified", "target_value": 1, "xp_reward": 10},
    {"key": "sa_ops_daily", "title": "One admin action", "role_scope": "super_admin", "cadence": "daily", "event_key": "admin_action", "target_value": 1, "xp_reward": 10},
    # Weekly
    {"key": "emp_eod_week", "title": "EOD on 90% of working days", "role_scope": "employee", "cadence": "weekly", "event_key": "eod_on_time", "metric": "pct", "target_pct": 0.9, "xp_reward": 50},
    {"key": "emp_scrum_week", "title": "Scrum on 90% of working days", "role_scope": "employee", "cadence": "weekly", "event_key": "scrum_submitted", "metric": "pct", "target_pct": 0.9, "xp_reward": 40},
    {"key": "emp_tasks_week", "title": "Complete 3 tasks", "role_scope": "employee", "cadence": "weekly", "event_key": "task_completed", "target_value": 3, "xp_reward": 30},
    {"key": "hr_eval_week", "title": "Submit 3 HR evaluations", "role_scope": "hr", "cadence": "weekly", "event_key": "hr_evaluation_submitted", "target_value": 3, "xp_reward": 40},
    {"key": "hr_reviews_week", "title": "Review 10 HR exceptions", "role_scope": "hr", "cadence": "weekly", "event_key": "daily_reviewed", "target_value": 10, "xp_reward": 25},
    {"key": "pm_eval_week", "title": "Submit 3 PMO evaluations", "role_scope": "project_manager", "cadence": "weekly", "event_key": "pmo_evaluation_submitted", "target_value": 3, "xp_reward": 40},
    {"key": "pm_verify_week", "title": "Verify 5 deliveries", "role_scope": "project_manager", "cadence": "weekly", "event_key": "task_verified", "target_value": 5, "xp_reward": 25},
    {"key": "pm_blocker_week", "title": "Resolve 2 blockers", "role_scope": "project_manager", "cadence": "weekly", "event_key": "blocker_resolved", "target_value": 2, "xp_reward": 30},
    {"key": "sa_backup_week", "title": "Run one verified backup", "role_scope": "super_admin", "cadence": "weekly", "event_key": "backup_verified", "target_value": 1, "xp_reward": 20},
    {"key": "sa_admin_week", "title": "5 admin actions", "role_scope": "super_admin", "cadence": "weekly", "event_key": "admin_action", "target_value": 5, "xp_reward": 30},
    {"key": "staff_signoff_month", "title": "Approve a monthly gate", "role_scope": "super_admin,hr,project_manager", "cadence": "monthly", "event_key": "monthly_gate_approved", "target_value": 1, "xp_reward": 50},
]


# ---------------------------------------------------------------- seeding


def ensure_challenge_defaults(db: Session) -> None:
    """Seed the badge and mission catalogs once (idempotent by key)."""
    existing_badges = {key for (key,) in db.query(Badge.key).all()}
    for item in DEFAULT_BADGES:
        if item["key"] not in existing_badges:
            db.add(Badge(**item))

    existing_catalog = {key for (key,) in db.query(ChallengeCatalog.key).all()}
    for item in DEFAULT_CATALOG:
        if item["key"] not in existing_catalog:
            db.add(ChallengeCatalog(**item))

    db.commit()


# ---------------------------------------------------------------- helpers


def level_for_xp(xp_total: int) -> int:
    level = 1
    for threshold_level, threshold in LEVELS:
        if xp_total >= threshold:
            level = threshold_level
    return level


def next_level_xp(xp_total: int) -> int | None:
    for _, threshold in LEVELS:
        if xp_total < threshold:
            return threshold
    return None


def level_floor_xp(level: int) -> int:
    """XP required to reach a level (lower bound of the progress bar)."""
    for threshold_level, threshold in LEVELS:
        if threshold_level == level:
            return threshold
    return 0


def _period_bounds(target_date: date, cadence: str) -> tuple[date, date]:
    if cadence == "daily":
        return target_date, target_date
    if cadence == "monthly":
        start = target_date.replace(day=1)
        last_day = monthrange(target_date.year, target_date.month)[1]
        return start, target_date.replace(day=last_day)
    return week_bounds(target_date)


def _applies_to_role(catalog: ChallengeCatalog, role: str) -> bool:
    scope = (catalog.role_scope or "all").strip().lower()
    if scope == "all":
        return True
    return role in {part.strip() for part in scope.split(",") if part.strip()}


def _employee_id_for_user(db: Session, user_id: int) -> int | None:
    row = db.query(Employee.id).filter(Employee.user_id == user_id).first()
    return row[0] if row else None


def expected_days_for_user(
    db: Session,
    user_id: int,
    start_date: date,
    end_date: date,
    settings_map: dict | None = None,
) -> int:
    employee_id = _employee_id_for_user(db, user_id)
    return len(business_days(db, employee_id, start_date, end_date, settings_map=settings_map))


def get_or_create_stats(db: Session, user_id: int) -> UserStats:
    stats = db.get(UserStats, user_id)
    if stats is None:
        stats = UserStats(user_id=user_id)
        db.add(stats)
        db.flush()
    return stats


def _parse_cutoff(raw: object) -> time:
    try:
        hh, mm = str(raw or "19:00").strip().split(":")[:2]
        return time(hour=int(hh), minute=int(mm))
    except (TypeError, ValueError):
        return time(hour=19, minute=0)


def eod_is_on_time(
    db: Session,
    eod_date: date,
    submitted_at: datetime | None,
    settings_map: dict | None = None,
) -> bool:
    """True when an EOD for today was submitted before the configured cutoff."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    if eod_date != today_in_org_timezone(smap):
        return False
    if submitted_at is None:
        return False
    tz = get_org_timezone(smap)
    local = submitted_at.astimezone(tz) if submitted_at.tzinfo else submitted_at.replace(tzinfo=timezone.utc).astimezone(tz)
    return local.time() <= _parse_cutoff(smap.get("challenge_eod_cutoff"))


# ---------------------------------------------------------------- missions


def ensure_instances(
    db: Session,
    user: User,
    target_date: date,
    settings_map: dict | None = None,
) -> list[ChallengeInstance]:
    """Create missing mission instances for the periods containing ``target_date``."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    if not get_bool_setting(smap, "challenge_enabled", True):
        return []
    catalogs = (
        db.query(ChallengeCatalog)
        .filter(ChallengeCatalog.is_active.is_(True))
        .order_by(ChallengeCatalog.id)
        .all()
    )
    expected_cache: dict[tuple[date, date], int] = {}
    instances: list[ChallengeInstance] = []
    for catalog in catalogs:
        if not _applies_to_role(catalog, user.role):
            continue
        period_start, period_end = _period_bounds(target_date, catalog.cadence)
        inst = (
            db.query(ChallengeInstance)
            .filter(
                ChallengeInstance.user_id == user.id,
                ChallengeInstance.catalog_id == catalog.id,
                ChallengeInstance.period_start == period_start,
            )
            .first()
        )
        if inst is None:
            cache_key = (period_start, period_end)
            if cache_key not in expected_cache:
                expected_cache[cache_key] = expected_days_for_user(db, user.id, period_start, period_end, smap)
            expected = expected_cache[cache_key]
            if catalog.target_pct:
                ratio = get_float_setting(smap, "challenge_target_pct", float(catalog.target_pct))
                target = float(ceil(ratio * expected)) if expected else 0.0
            else:
                target = float(catalog.target_value)
            inst = ChallengeInstance(
                catalog_id=catalog.id,
                user_id=user.id,
                period_start=period_start,
                period_end=period_end,
                expected_days=expected,
                target_value=target,
                progress_value=0.0,
                status="excused" if expected == 0 else "pending",
                detail={"auto_scaled": bool(catalog.target_pct)},
            )
            db.add(inst)
            db.flush()
        elif inst.status in ("pending", "excused"):
            # Holidays/leave may be approved (or the working week changed) after
            # the instance was created: keep the target in sync while pending.
            cache_key = (period_start, period_end)
            if cache_key not in expected_cache:
                expected_cache[cache_key] = expected_days_for_user(db, user.id, period_start, period_end, smap)
            expected = expected_cache[cache_key]
            inst.expected_days = expected
            if catalog.target_pct:
                ratio = get_float_setting(smap, "challenge_target_pct", float(catalog.target_pct))
                inst.target_value = float(ceil(ratio * expected)) if expected else 0.0
            if expected == 0:
                inst.status = "excused"
            elif inst.status == "excused":
                inst.status = "pending"
        instances.append(inst)
    return instances


def _grant_mission_bonus(
    db: Session,
    user: User,
    instance: ChallengeInstance,
    catalog: ChallengeCatalog,
    target_date: date,
) -> int:
    if instance.xp_awarded:
        return 0
    points = int(catalog.xp_reward or 0)
    if points <= 0:
        return 0
    event = XpEvent(
        user_id=user.id,
        event_key=f"mission_bonus:{catalog.key}",
        source_type="challenge_instance",
        source_id=instance.id,
        points=points,
        event_date=target_date,
        period_month=target_date.strftime("%Y-%m"),
    )
    db.add(event)
    stats = get_or_create_stats(db, user.id)
    stats.xp_total += points
    stats.level = level_for_xp(stats.xp_total)
    _check_badges(db, user, stats)
    instance.xp_awarded = points
    return points


def progress_missions(
    db: Session,
    user: User,
    target_date: date,
    settings_map: dict | None = None,
) -> list[ChallengeInstance]:
    """Refresh progress for every pending mission of the periods containing a date."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    instances = ensure_instances(db, user, target_date, smap)
    touched: list[ChallengeInstance] = []
    for inst in instances:
        if inst.status != "pending":
            continue
        catalog = db.get(ChallengeCatalog, inst.catalog_id)
        if catalog is None:
            continue
        base = db.query(XpEvent).filter(
            XpEvent.user_id == user.id,
            XpEvent.event_key == catalog.event_key,
            XpEvent.event_date >= inst.period_start,
            XpEvent.event_date <= inst.period_end,
        )
        if catalog.metric == "pct":
            count = db.query(func.count(func.distinct(XpEvent.event_date))).filter(
                XpEvent.user_id == user.id,
                XpEvent.event_key == catalog.event_key,
                XpEvent.event_date >= inst.period_start,
                XpEvent.event_date <= inst.period_end,
            ).scalar() or 0
        else:
            count = base.count()
        inst.progress_value = float(count)

        if inst.expected_days == 0:
            inst.status = "excused"
        elif inst.target_value > 0 and inst.progress_value >= inst.target_value:
            inst.status = "completed"
            inst.completed_at = datetime.now(timezone.utc)
            _grant_mission_bonus(db, user, inst, catalog, target_date)
        touched.append(inst)
    db.flush()
    return touched


# ---------------------------------------------------------------- streaks & badges


def _check_badges(db: Session, user: User, stats: UserStats) -> None:
    earned = {key for (key,) in db.query(UserBadge.badge_key).filter(UserBadge.user_id == user.id).all()}
    rules = {
        "first_steps": stats.xp_total > 0,
        "streak_7": stats.best_streak >= 7,
        "streak_30": stats.best_streak >= 30,
        "xp_500": stats.xp_total >= 500,
        "xp_1500": stats.xp_total >= 1500,
    }
    added = False
    for key, passed in rules.items():
        if passed and key not in earned:
            exists = db.get(Badge, key)
            if exists is not None:
                db.add(UserBadge(user_id=user.id, badge_key=key))
                earned.add(key)
                added = True
    # Sessions run with autoflush disabled: flush so a later check in the same
    # request sees these badges instead of inserting duplicates.
    if added:
        db.flush()


def update_streak(
    db: Session,
    user: User,
    target_date: date | None = None,
    settings_map: dict | None = None,
) -> UserStats:
    """Advance the streak to ``target_date``, freezing excused days."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    today = target_date or today_in_org_timezone(smap)
    stats = get_or_create_stats(db, user.id)

    if stats.last_streak_date is None:
        first_activity = db.query(func.min(XpEvent.event_date)).filter(XpEvent.user_id == user.id).scalar()
        if first_activity is None:
            return stats
        stats.last_streak_date = first_activity - timedelta(days=1)
    if stats.last_streak_date >= today:
        return stats

    cursor = stats.last_streak_date + timedelta(days=1)
    while cursor <= today:
        info = resolve_day_for_user(db, user.id, cursor, settings_map=smap)
        if info.is_excused:
            stats.last_streak_date = cursor
            cursor += timedelta(days=1)
            continue
        has_activity = (
            db.query(XpEvent.id)
            .filter(XpEvent.user_id == user.id, XpEvent.event_date == cursor)
            .first()
            is not None
        )
        stats.current_streak = stats.current_streak + 1 if has_activity else 0
        stats.best_streak = max(stats.best_streak, stats.current_streak)
        stats.last_streak_date = cursor
        cursor += timedelta(days=1)

    _check_badges(db, user, stats)
    return stats


# ---------------------------------------------------------------- XP ledger


def award_xp(
    db: Session,
    user: User,
    event_key: str,
    source_type: str = "system",
    source_id: int = 0,
    points: int | None = None,
    event_date: date | None = None,
    settings_map: dict | None = None,
) -> XpEvent | None:
    """Record one XP event (no commit). Returns None when disabled, capped, or duplicate."""
    smap = settings_map if settings_map is not None else get_settings_map(db)
    if not get_bool_setting(smap, "challenge_enabled", True):
        return None
    event_day = event_date or today_in_org_timezone(smap)
    max_backdate = get_int_setting(smap, "challenge_backdate_days", 1)
    if event_day < today_in_org_timezone(smap) - timedelta(days=max_backdate):
        return None
    source = int(source_id or 0)

    duplicate = (
        db.query(XpEvent.id)
        .filter(
            XpEvent.user_id == user.id,
            XpEvent.event_key == event_key,
            XpEvent.source_type == source_type,
            XpEvent.source_id == source,
            XpEvent.event_date == event_day,
        )
        .first()
    )
    if duplicate is not None:
        return None

    earned_today = (
        db.query(func.coalesce(func.sum(XpEvent.points), 0))
        .filter(XpEvent.user_id == user.id, XpEvent.event_date == event_day)
        .scalar()
        or 0
    )
    cap = get_int_setting(smap, "challenge_daily_xp_cap", 100)
    remaining = max(0, cap - int(earned_today))
    if remaining <= 0:
        return None
    base_points = int(points if points is not None else EVENT_DEFAULT_XP.get(event_key, 5))
    granted = min(base_points, remaining)
    if granted <= 0:
        return None

    event = XpEvent(
        user_id=user.id,
        event_key=event_key,
        source_type=source_type,
        source_id=source,
        points=granted,
        event_date=event_day,
        period_month=event_day.strftime("%Y-%m"),
    )
    db.add(event)
    db.flush()

    stats = get_or_create_stats(db, user.id)
    stats.xp_total += granted
    stats.level = level_for_xp(stats.xp_total)
    _check_badges(db, user, stats)
    return event


def record_events(db: Session, entries: list[dict]) -> list[XpEvent]:
    """Award a batch of events, then refresh missions/streaks once. Never raises.

    Each entry: ``{user, event_key, source_type, source_id, points?, event_date?}``.
    The caller's business transaction must already be committed: on failure this
    only rolls back the challenge bookkeeping.
    """
    if not entries:
        return []
    try:
        awarded: list[XpEvent] = []
        touched: dict[tuple[int, date], User] = {}
        smap = get_settings_map(db)
        for entry in entries:
            user = entry["user"]
            event = award_xp(
                db,
                user,
                entry["event_key"],
                source_type=entry.get("source_type", "system"),
                source_id=entry.get("source_id", 0),
                points=entry.get("points"),
                event_date=entry.get("event_date"),
                settings_map=smap,
            )
            if event is not None:
                awarded.append(event)
                touched[(user.id, event.event_date)] = user
        if awarded:
            for (_user_id, event_day), user in touched.items():
                progress_missions(db, user, event_day, settings_map=smap)
                update_streak(db, user, event_day, settings_map=smap)
        db.commit()
        return awarded
    except Exception:  # noqa: BLE001 - challenges must never break the business flow
        db.rollback()
        logger.exception("Challenge event recording failed")
        return []


def record_event(
    db: Session,
    user: User,
    event_key: str,
    source_type: str = "system",
    source_id: int = 0,
    points: int | None = None,
    event_date: date | None = None,
) -> list[XpEvent]:
    return record_events(
        db,
        [
            {
                "user": user,
                "event_key": event_key,
                "source_type": source_type,
                "source_id": source_id,
                "points": points,
                "event_date": event_date,
            }
        ],
    )


def record_repeatable_event(
    db: Session,
    user: User,
    event_key: str,
    source_type: str = "system",
    points: int | None = None,
    event_date: date | None = None,
) -> list[XpEvent]:
    """Record an event that may legitimately happen several times per day.

    A per-day sequence number is used as the source id, so the idempotency
    constraint still blocks exact retries while real repeated actions count.
    """
    smap = get_settings_map(db)
    event_day = event_date or today_in_org_timezone(smap)
    sequence = (
        db.query(func.count(XpEvent.id))
        .filter(
            XpEvent.user_id == user.id,
            XpEvent.event_key == event_key,
            XpEvent.event_date == event_day,
        )
        .scalar()
        or 0
    )
    return record_event(db, user, event_key, source_type, int(sequence) + 1, points, event_day)


def record_for_employee(
    db: Session,
    employee_id: int,
    event_key: str,
    source_type: str = "system",
    source_id: int = 0,
    points: int | None = None,
    event_date: date | None = None,
) -> list[XpEvent]:
    """Award an event to the employee's linked login account (if any)."""
    emp = db.get(Employee, employee_id)
    if emp is None or emp.user_id is None:
        return []
    user = db.get(User, emp.user_id)
    if user is None or not user.is_active:
        return []
    return record_event(db, user, event_key, source_type, source_id, points, event_date)


def record_for_employee_rows(
    db: Session,
    rows: list,
    event_key: str,
    source_type: str,
    date_attr: str = "event_date",
    points: int | None = None,
) -> list[XpEvent]:
    """Award one event per ingested row to each row's linked employee account."""
    entries: list[dict] = []
    for row in rows:
        employee_id = getattr(row, "employee_id", None)
        if not employee_id:
            continue
        emp = db.get(Employee, employee_id)
        if emp is None or emp.user_id is None:
            continue
        user = db.get(User, emp.user_id)
        if user is None or not user.is_active:
            continue
        entries.append(
            {
                "user": user,
                "event_key": event_key,
                "source_type": source_type,
                "source_id": row.id,
                "points": points,
                "event_date": getattr(row, date_attr),
            }
        )
    return record_events(db, entries)


def record_eod_events(db: Session, eods: list) -> list[XpEvent]:
    """Award EOD submission (and on-time) XP for one or more EOD rows."""
    smap = get_settings_map(db)
    entries: list[dict] = []
    for eod in eods:
        if not eod.employee_id:
            continue
        emp = db.get(Employee, eod.employee_id)
        if emp is None or emp.user_id is None:
            continue
        user = db.get(User, emp.user_id)
        if user is None or not user.is_active:
            continue
        base = {
            "user": user,
            "source_type": "eod_submission",
            "source_id": eod.id,
            "event_date": eod.eod_date,
        }
        entries.append({**base, "event_key": "eod_submitted"})
        if eod_is_on_time(db, eod.eod_date, eod.created_at, settings_map=smap):
            entries.append({**base, "event_key": "eod_on_time"})
    return record_events(db, entries)


# ---------------------------------------------------------------- read views


def _mission_out(instance: ChallengeInstance, catalog: ChallengeCatalog) -> dict:
    return {
        "id": instance.id,
        "key": catalog.key,
        "title": catalog.title,
        "description": catalog.description,
        "cadence": catalog.cadence,
        "metric": catalog.metric,
        "progress": instance.progress_value,
        "target": instance.target_value,
        "expected_days": instance.expected_days,
        "status": instance.status,
        "xp_reward": catalog.xp_reward,
        "xp_awarded": instance.xp_awarded,
        "period_start": instance.period_start.isoformat(),
        "period_end": instance.period_end.isoformat(),
    }


def refresh_user(db: Session, user: User, target_date: date | None = None) -> None:
    """Lazily recompute missions and streak for the current user."""
    smap = get_settings_map(db)
    if not get_bool_setting(smap, "challenge_enabled", True):
        return
    today = target_date or today_in_org_timezone(smap)
    progress_missions(db, user, today, settings_map=smap)
    update_streak(db, user, today, settings_map=smap)
    db.commit()


def get_my_summary(db: Session, user: User, target_date: date | None = None) -> dict:
    smap = get_settings_map(db)
    today = target_date or today_in_org_timezone(smap)
    stats = get_or_create_stats(db, user.id)
    rows = (
        db.query(ChallengeInstance, ChallengeCatalog)
        .join(ChallengeCatalog, ChallengeInstance.catalog_id == ChallengeCatalog.id)
        .filter(
            ChallengeInstance.user_id == user.id,
            ChallengeInstance.period_start <= today,
            ChallengeInstance.period_end >= today,
        )
        .order_by(ChallengeCatalog.cadence, ChallengeCatalog.id)
        .all()
    )
    missions = [_mission_out(inst, cat) for inst, cat in rows]
    badges = (
        db.query(UserBadge, Badge)
        .join(Badge, UserBadge.badge_key == Badge.key)
        .filter(UserBadge.user_id == user.id)
        .order_by(UserBadge.awarded_at.desc())
        .all()
    )
    recent = (
        db.query(XpEvent)
        .filter(XpEvent.user_id == user.id)
        .order_by(XpEvent.id.desc())
        .limit(10)
        .all()
    )
    return {
        "date": today.isoformat(),
        "enabled": get_bool_setting(smap, "challenge_enabled", True),
        "level_title": LEVEL_TITLES.get(stats.level, "Rookie"),
        "level_floor_xp": level_floor_xp(stats.level),
        "next_level_xp": next_level_xp(stats.xp_total),
        "stats": {
            "xp_total": stats.xp_total,
            "level": stats.level,
            "current_streak": stats.current_streak,
            "best_streak": stats.best_streak,
        },
        "today_missions": [m for m in missions if m["cadence"] == "daily"],
        "weekly_missions": [m for m in missions if m["cadence"] == "weekly"],
        "monthly_missions": [m for m in missions if m["cadence"] == "monthly"],
        "badges": [
            {"key": badge.key, "title": badge.title, "icon": badge.icon, "awarded_at": earned.awarded_at.isoformat()}
            for earned, badge in badges
        ],
        "recent_xp": [
            {"event_key": e.event_key, "points": e.points, "event_date": e.event_date.isoformat()}
            for e in recent
        ],
    }


def compute_leaderboard(db: Session, target_date: date | None = None, user: User | None = None) -> dict:
    """Team/department weekly XP aggregate (no individual ranking)."""
    smap = get_settings_map(db)
    today = target_date or today_in_org_timezone(smap)
    start, end = week_bounds(today)
    rows = (
        db.query(XpEvent.user_id, func.sum(XpEvent.points))
        .filter(XpEvent.event_date >= start, XpEvent.event_date <= end)
        .group_by(XpEvent.user_id)
        .all()
    )
    teams: dict[str, dict] = {}
    if rows:
        user_ids = [uid for uid, _ in rows]
        users = {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()}
        employees = {e.user_id: e for e in db.query(Employee).filter(Employee.user_id.in_(user_ids)).all() if e.user_id}
        for user_id, xp in rows:
            member = users.get(user_id)
            if member is None:
                continue
            emp = employees.get(user_id)
            team = (emp.department if emp and emp.department else ROLE_TEAM_LABELS.get(member.role, "Operations"))
            bucket = teams.setdefault(team, {"team": team, "xp": 0, "members": 0})
            bucket["xp"] += int(xp or 0)
            bucket["members"] += 1
    ordered = sorted(teams.values(), key=lambda item: (-item["xp"], item["team"]))
    for rank, bucket in enumerate(ordered, start=1):
        bucket["rank"] = rank
        bucket["target"] = bucket["members"] * TEAM_WEEKLY_XP_PER_MEMBER
        bucket["pct"] = min(100, round((bucket["xp"] / bucket["target"]) * 100)) if bucket["target"] else 0

    my_team = _team_label_for_user(db, user) if user is not None else None
    my_rank = next((bucket["rank"] for bucket in ordered if bucket["team"] == my_team), None)
    return {
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "teams": ordered,
        "my_team": my_team,
        "my_rank": my_rank,
    }


def _team_label_for_user(db: Session, user: User) -> str:
    emp = db.query(Employee).filter(Employee.user_id == user.id).first()
    return emp.department if emp and emp.department else ROLE_TEAM_LABELS.get(user.role, "Operations")


def get_season_history(db: Session, user: User, months: int = 12) -> dict:
    """Monthly XP / mission / badge archive for the current user (no new table)."""
    xp_rows = (
        db.query(XpEvent.period_month, func.sum(XpEvent.points))
        .filter(XpEvent.user_id == user.id)
        .group_by(XpEvent.period_month)
        .order_by(XpEvent.period_month.desc())
        .limit(months)
        .all()
    )
    xp_by_month = {month: int(points or 0) for month, points in xp_rows}

    missions_by_month: dict[str, int] = {}
    completed_rows = (
        db.query(ChallengeInstance.completed_at)
        .filter(
            ChallengeInstance.user_id == user.id,
            ChallengeInstance.status == "completed",
            ChallengeInstance.completed_at.isnot(None),
        )
        .all()
    )
    for (completed_at,) in completed_rows:
        if completed_at:
            key = completed_at.strftime("%Y-%m")
            missions_by_month[key] = missions_by_month.get(key, 0) + 1

    badges_by_month: dict[str, int] = {}
    for (awarded_at,) in db.query(UserBadge.awarded_at).filter(UserBadge.user_id == user.id).all():
        if awarded_at:
            key = awarded_at.strftime("%Y-%m")
            badges_by_month[key] = badges_by_month.get(key, 0) + 1

    all_months = sorted(set(xp_by_month) | set(missions_by_month) | set(badges_by_month), reverse=True)[:months]
    return {
        "months": [
            {
                "month": month,
                "xp": xp_by_month.get(month, 0),
                "missions_completed": missions_by_month.get(month, 0),
                "badges": badges_by_month.get(month, 0),
            }
            for month in all_months
        ]
    }


def build_weekly_digest(db: Session, user: User, target_date: date | None = None) -> dict:
    """Context for the weekly challenge recap email (read-only)."""
    smap = get_settings_map(db)
    today = target_date or today_in_org_timezone(smap)
    this_week_start, _ = week_bounds(today)
    last_week_end = this_week_start - timedelta(days=1)
    last_week_start, _ = week_bounds(last_week_end)

    xp = (
        db.query(func.coalesce(func.sum(XpEvent.points), 0))
        .filter(
            XpEvent.user_id == user.id,
            XpEvent.event_date >= last_week_start,
            XpEvent.event_date <= last_week_end,
        )
        .scalar()
        or 0
    )
    weekly_instances = (
        db.query(ChallengeInstance)
        .filter(
            ChallengeInstance.user_id == user.id,
            ChallengeInstance.period_start == last_week_start,
            ChallengeInstance.period_end == last_week_start + timedelta(days=6),
        )
        .all()
    )
    stats = db.get(UserStats, user.id)
    board = compute_leaderboard(db, last_week_end)
    top_team = board["teams"][0]["team"] if board["teams"] else "No team yet"
    return {
        "recipient_name": user.full_name,
        "period": f"{last_week_start.isoformat()} to {last_week_end.isoformat()}",
        "xp": int(xp),
        "level": stats.level if stats else 1,
        "level_title": LEVEL_TITLES.get(stats.level if stats else 1, "Rookie"),
        "streak": stats.current_streak if stats else 0,
        "missions_completed": sum(1 for inst in weekly_instances if inst.status == "completed"),
        "missions_total": len(weekly_instances),
        "top_team": top_team,
    }


def send_weekly_digests(db: Session) -> dict:
    """Email the weekly recap to every active user (skips cleanly without SMTP)."""
    from app.services.email_service import send_template_email

    users = db.query(User).filter(User.is_active.is_(True)).all()
    sent = 0
    skipped = 0
    errors: list[str] = []
    for user in users:
        try:
            context = build_weekly_digest(db, user)
            result = send_template_email(db, template_key_prefix="challenge_weekly", to=user.email, context=context)
            if result.get("sent"):
                sent += 1
            else:
                skipped += 1
        except Exception as exc:  # noqa: BLE001 - one recipient must not stop the digest
            errors.append(f"{user.email}:{type(exc).__name__}")
    return {"sent": sent, "skipped": skipped, "recipients": len(users), "errors": errors[:10]}


# ---------------------------------------------------------------- kudos


def kudos_recipients(db: Session, user: User) -> list[dict]:
    """People the current user may recognise, respecting department/project scope."""
    own = db.query(Employee).filter(Employee.user_id == user.id).first()
    query = (
        db.query(User, Employee)
        .join(Employee, Employee.user_id == User.id)
        .filter(User.is_active.is_(True), User.id != user.id)
    )
    if user.role == "employee":
        if not own:
            return []
        query = query.filter(Employee.department == own.department)
    elif user.role == "project_manager":
        allowed = scoped_employee_ids(db, user)
        query = query.filter(Employee.id.in_(allowed)) if allowed else query.filter(Employee.id == -1)
    rows = query.order_by(Employee.department, User.full_name).limit(100).all()
    return [
        {"user_id": member.id, "full_name": member.full_name, "department": emp.department, "role": member.role}
        for member, emp in rows
    ]


def create_kudos(
    db: Session,
    from_user: User,
    to_user_id: int,
    message: str,
    category: str = "great_work",
) -> Kudos:
    """Create a kudos message and reward the recipient with a small XP bonus."""
    if to_user_id == from_user.id:
        raise ValueError("You cannot send kudos to yourself.")
    target = db.get(User, to_user_id)
    if target is None or not target.is_active:
        raise LookupError("Recipient not found.")
    if to_user_id not in {item["user_id"] for item in kudos_recipients(db, from_user)}:
        raise PermissionError("You can only send kudos to people in your scope.")
    text = (message or "").strip()
    if len(text) < 2:
        raise ValueError("Kudos message is too short.")
    if category not in KUDOS_CATEGORIES:
        category = "great_work"

    today = today_in_org_timezone(get_settings_map(db))
    sent_today = (
        db.query(func.count(Kudos.id))
        .filter(Kudos.from_user_id == from_user.id, Kudos.kudos_date == today)
        .scalar()
        or 0
    )
    if sent_today >= KUDOS_DAILY_LIMIT:
        raise ValueError(f"Daily kudos limit reached ({KUDOS_DAILY_LIMIT}).")

    kudos = Kudos(
        from_user_id=from_user.id,
        to_user_id=to_user_id,
        message=text[:280],
        category=category,
        kudos_date=today,
    )
    db.add(kudos)
    db.commit()
    db.refresh(kudos)
    record_event(db, target, "kudos_received", "kudos", kudos.id, points=KUDOS_XP)
    return kudos


def list_kudos(db: Session, user: User, box: str = "received", limit: int = 20) -> list[dict]:
    query = db.query(Kudos)
    if box == "sent":
        query = query.filter(Kudos.from_user_id == user.id)
    else:
        query = query.filter(Kudos.to_user_id == user.id)
    rows = query.order_by(Kudos.id.desc()).limit(min(max(limit, 1), 100)).all()
    user_ids = {row.from_user_id for row in rows} | {row.to_user_id for row in rows}
    names = {uid: name for uid, name in db.query(User.id, User.full_name).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    return [
        {
            "id": row.id,
            "from_user_id": row.from_user_id,
            "from_name": names.get(row.from_user_id, "Unknown"),
            "to_user_id": row.to_user_id,
            "to_name": names.get(row.to_user_id, "Unknown"),
            "message": row.message,
            "category": row.category,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def get_calendar(db: Session, user: User, month: str | None = None) -> dict:
    """Debug/read view of the resolved business calendar for the current user."""
    smap = get_settings_map(db)
    today = today_in_org_timezone(smap)
    if month:
        year, month_num = (int(x) for x in month.split("-")[:2])
        start = date(year, month_num, 1)
    else:
        start = today.replace(day=1)
    last_day = monthrange(start.year, start.month)[1]
    end = start.replace(day=last_day)
    employee_id = _employee_id_for_user(db, user.id)
    days = []
    counted = 0
    cursor = start
    while cursor <= end:
        info = resolve_day_for_user(db, user.id, cursor, settings_map=smap)
        if info.counts_for_mission:
            counted += 1
        days.append({"date": cursor.isoformat(), "reason": info.reason, "counts": info.counts_for_mission})
        cursor += timedelta(days=1)
    return {
        "month": start.strftime("%Y-%m"),
        "employee_id": employee_id,
        "expected_days": counted,
        "days": days,
    }


# ---------------------------------------------------------------- jobs


def refresh_all_challenges(db: Session) -> dict:
    """Nightly job: expire old missions and advance every active user's streak."""
    smap = get_settings_map(db)
    today = today_in_org_timezone(smap)
    expired = (
        db.query(ChallengeInstance)
        .filter(ChallengeInstance.status == "pending", ChallengeInstance.period_end < today)
        .update({"status": "expired"}, synchronize_session=False)
    )
    db.commit()

    users = db.query(User).filter(User.is_active.is_(True)).all()
    processed = 0
    completed = 0
    for user in users:
        try:
            touched = progress_missions(db, user, today, settings_map=smap)
            update_streak(db, user, today, settings_map=smap)
            completed += sum(1 for inst in touched if inst.status == "completed")
            db.commit()
            processed += 1
        except Exception:  # noqa: BLE001 - one user must not stop the job
            db.rollback()
            logger.exception("Challenge refresh failed for user_id=%s", user.id)
    return {"users": processed, "expired": expired, "completed": completed, "date": today.isoformat()}
