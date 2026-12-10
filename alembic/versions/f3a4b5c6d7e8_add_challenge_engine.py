"""challenge engine: catalog, instances, xp ledger, user stats, badges

Revision ID: f3a4b5c6d7e8
Revises: e1f2a3b4c5d6
Create Date: 2026-12-10 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "challenge_catalog",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("role_scope", sa.String(length=64), nullable=False),
        sa.Column("cadence", sa.String(length=16), nullable=False),
        sa.Column("event_key", sa.String(length=64), nullable=False),
        sa.Column("metric", sa.String(length=16), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=False),
        sa.Column("target_pct", sa.Float(), nullable=True),
        sa.Column("xp_reward", sa.Integer(), nullable=False),
        sa.Column("badge_key", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_challenge_catalog_id"), "challenge_catalog", ["id"], unique=False)
    op.create_index(op.f("ix_challenge_catalog_key"), "challenge_catalog", ["key"], unique=True)
    op.create_index(op.f("ix_challenge_catalog_cadence"), "challenge_catalog", ["cadence"], unique=False)
    op.create_index(op.f("ix_challenge_catalog_event_key"), "challenge_catalog", ["event_key"], unique=False)
    op.create_index(op.f("ix_challenge_catalog_is_active"), "challenge_catalog", ["is_active"], unique=False)

    op.create_table(
        "challenge_instances",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("catalog_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("expected_days", sa.Integer(), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=False),
        sa.Column("progress_value", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("xp_awarded", sa.Integer(), nullable=False),
        sa.Column("detail", JSON_TYPE, nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["catalog_id"], ["challenge_catalog.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "catalog_id", "period_start", name="uq_challenge_user_catalog_period"),
    )
    op.create_index(op.f("ix_challenge_instances_id"), "challenge_instances", ["id"], unique=False)
    op.create_index(op.f("ix_challenge_instances_catalog_id"), "challenge_instances", ["catalog_id"], unique=False)
    op.create_index(op.f("ix_challenge_instances_user_id"), "challenge_instances", ["user_id"], unique=False)
    op.create_index(op.f("ix_challenge_instances_period_start"), "challenge_instances", ["period_start"], unique=False)
    op.create_index(op.f("ix_challenge_instances_period_end"), "challenge_instances", ["period_end"], unique=False)
    op.create_index(op.f("ix_challenge_instances_status"), "challenge_instances", ["status"], unique=False)
    op.create_index("ix_challenge_instance_user_end", "challenge_instances", ["user_id", "period_end"], unique=False)
    op.create_index("ix_challenge_instance_status", "challenge_instances", ["status"], unique=False)

    op.create_table(
        "xp_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("event_key", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("period_month", sa.String(length=7), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "event_key", "source_type", "source_id", "event_date", name="uq_xp_event_source"),
    )
    op.create_index(op.f("ix_xp_events_id"), "xp_events", ["id"], unique=False)
    op.create_index(op.f("ix_xp_events_user_id"), "xp_events", ["user_id"], unique=False)
    op.create_index(op.f("ix_xp_events_event_key"), "xp_events", ["event_key"], unique=False)
    op.create_index(op.f("ix_xp_events_event_date"), "xp_events", ["event_date"], unique=False)
    op.create_index(op.f("ix_xp_events_period_month"), "xp_events", ["period_month"], unique=False)
    op.create_index("ix_xp_event_user_date", "xp_events", ["user_id", "event_date"], unique=False)
    op.create_index("ix_xp_event_user_month", "xp_events", ["user_id", "period_month"], unique=False)

    op.create_table(
        "user_stats",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("xp_total", sa.Integer(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("current_streak", sa.Integer(), nullable=False),
        sa.Column("best_streak", sa.Integer(), nullable=False),
        sa.Column("last_streak_date", sa.Date(), nullable=True),
        sa.Column("leaderboard_opt_in", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index(op.f("ix_user_stats_level"), "user_stats", ["level"], unique=False)

    op.create_table(
        "badges",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(length=16), nullable=False),
        sa.Column("role_scope", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "user_badges",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("badge_key", sa.String(length=64), nullable=False),
        sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["badge_key"], ["badges.key"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "badge_key", name="uq_user_badge"),
    )
    op.create_index(op.f("ix_user_badges_id"), "user_badges", ["id"], unique=False)
    op.create_index(op.f("ix_user_badges_user_id"), "user_badges", ["user_id"], unique=False)
    op.create_index(op.f("ix_user_badges_badge_key"), "user_badges", ["badge_key"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_user_badges_badge_key"), table_name="user_badges")
    op.drop_index(op.f("ix_user_badges_user_id"), table_name="user_badges")
    op.drop_index(op.f("ix_user_badges_id"), table_name="user_badges")
    op.drop_table("user_badges")
    op.drop_table("badges")
    op.drop_index(op.f("ix_user_stats_level"), table_name="user_stats")
    op.drop_table("user_stats")
    op.drop_index("ix_xp_event_user_month", table_name="xp_events")
    op.drop_index("ix_xp_event_user_date", table_name="xp_events")
    op.drop_index(op.f("ix_xp_events_period_month"), table_name="xp_events")
    op.drop_index(op.f("ix_xp_events_event_date"), table_name="xp_events")
    op.drop_index(op.f("ix_xp_events_event_key"), table_name="xp_events")
    op.drop_index(op.f("ix_xp_events_user_id"), table_name="xp_events")
    op.drop_index(op.f("ix_xp_events_id"), table_name="xp_events")
    op.drop_table("xp_events")
    op.drop_index("ix_challenge_instance_status", table_name="challenge_instances")
    op.drop_index("ix_challenge_instance_user_end", table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_status"), table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_period_end"), table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_period_start"), table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_user_id"), table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_catalog_id"), table_name="challenge_instances")
    op.drop_index(op.f("ix_challenge_instances_id"), table_name="challenge_instances")
    op.drop_table("challenge_instances")
    op.drop_index(op.f("ix_challenge_catalog_is_active"), table_name="challenge_catalog")
    op.drop_index(op.f("ix_challenge_catalog_event_key"), table_name="challenge_catalog")
    op.drop_index(op.f("ix_challenge_catalog_cadence"), table_name="challenge_catalog")
    op.drop_index(op.f("ix_challenge_catalog_key"), table_name="challenge_catalog")
    op.drop_index(op.f("ix_challenge_catalog_id"), table_name="challenge_catalog")
    op.drop_table("challenge_catalog")
