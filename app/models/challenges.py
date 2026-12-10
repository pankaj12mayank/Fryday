"""Challenge catalog, per-user missions, XP ledger, streaks and badges."""

from datetime import date, datetime, timezone
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")

VALID_CADENCES = ("daily", "weekly", "monthly")
VALID_INSTANCE_STATUSES = ("pending", "completed", "excused", "expired")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ChallengeCatalog(Base):
    """Mission definition: applies to a role, tracks one event key per period."""

    __tablename__ = "challenge_catalog"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    role_scope: Mapped[str] = mapped_column(String(64), nullable=False, default="all")
    cadence: Mapped[str] = mapped_column(String(16), nullable=False, default="weekly", index=True)
    event_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric: Mapped[str] = mapped_column(String(16), nullable=False, default="count")  # count | pct
    target_value: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    target_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # auto-scales with expected days
    xp_reward: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    badge_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class ChallengeInstance(Base):
    """One mission assigned to one user for one period (day/week/month)."""

    __tablename__ = "challenge_instances"
    __table_args__ = (
        UniqueConstraint("user_id", "catalog_id", "period_start", name="uq_challenge_user_catalog_period"),
        Index("ix_challenge_instance_user_end", "user_id", "period_end"),
        Index("ix_challenge_instance_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    catalog_id: Mapped[int] = mapped_column(ForeignKey("challenge_catalog.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    expected_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    target_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    progress_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    xp_awarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    catalog = relationship("ChallengeCatalog")


class XpEvent(Base):
    """Immutable XP ledger entry, unique per (user, event, source, date) to prevent farming."""

    __tablename__ = "xp_events"
    __table_args__ = (
        UniqueConstraint("user_id", "event_key", "source_type", "source_id", "event_date", name="uq_xp_event_source"),
        Index("ix_xp_event_user_date", "user_id", "event_date"),
        Index("ix_xp_event_user_month", "user_id", "period_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="system")
    source_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class UserStats(Base):
    """Fast-read XP, level and streak counters for one user."""

    __tablename__ = "user_stats"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    xp_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    current_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    best_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_streak_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    leaderboard_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Badge(Base):
    """Achievement definition."""

    __tablename__ = "badges"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str] = mapped_column(String(16), nullable=False, default="🏅")
    role_scope: Mapped[str] = mapped_column(String(64), nullable=False, default="all")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class UserBadge(Base):
    """Badge earned by a user."""

    __tablename__ = "user_badges"
    __table_args__ = (UniqueConstraint("user_id", "badge_key", name="uq_user_badge"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    badge_key: Mapped[str] = mapped_column(ForeignKey("badges.key", ondelete="CASCADE"), nullable=False, index=True)
    awarded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    badge = relationship("Badge")


class Kudos(Base):
    """Peer recognition message from one user to another."""

    __tablename__ = "kudos"
    __table_args__ = (
        Index("ix_kudos_to_date", "to_user_id", "kudos_date"),
        Index("ix_kudos_from_date", "from_user_id", "kudos_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="great_work")
    kudos_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    from_user = relationship("User", foreign_keys=[from_user_id])
    to_user = relationship("User", foreign_keys=[to_user_id])
