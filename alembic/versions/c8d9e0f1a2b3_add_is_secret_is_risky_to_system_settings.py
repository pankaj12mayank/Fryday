"""add is_secret and is_risky to system_settings

Revision ID: c8d9e0f1a2b3
Revises: b7e2f4a9c3d1
Create Date: 2026-12-04 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, Sequence[str], None] = "b7e2f4a9c3d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SECRET_KEYS = (
    "smtp_password",
    "drive_client_secret",
    "email_inbox_password",
    "slack_webhook_url",
    "smart_assist_api_key",
    "mcp_token",
)

RISKY_KEYS = (
    "hr_weight_pct",
    "pmo_weight_pct",
    "auto_approve_enabled",
    "smtp_password",
    "drive_client_secret",
    "email_inbox_password",
    "slack_webhook_url",
    "smart_assist_api_key",
    "mcp_token",
    "session_timeout_minutes",
    "password_min_length",
    "max_login_attempts",
    "require_2fa",
    "secret_key_rotation_days",
    "app_name",
    "primary_color",
    "secondary_color",
    "custom_css",
    "backup_retention_days",
    "backup_schedule_cron",
)


def upgrade() -> None:
    op.add_column(
        "system_settings",
        sa.Column("is_secret", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "system_settings",
        sa.Column("is_risky", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # Mark known secret/risky keys. Existing secret values remain as-is (plaintext in legacy rows)
    # and will be encrypted on next write through the Config Center/settings service.
    settings = sa.table(
        "system_settings",
        sa.column("key", sa.String()),
        sa.column("is_secret", sa.Boolean()),
        sa.column("is_risky", sa.Boolean()),
    )
    op.execute(
        settings.update()
        .where(settings.c.key.in_(SECRET_KEYS))
        .values(is_secret=True)
    )
    op.execute(
        settings.update()
        .where(settings.c.key.in_(RISKY_KEYS))
        .values(is_risky=True)
    )


def downgrade() -> None:
    op.drop_column("system_settings", "is_risky")
    op.drop_column("system_settings", "is_secret")
