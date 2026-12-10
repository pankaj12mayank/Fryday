"""AI provider pool for Smart Assist

Revision ID: h5c6d7e8f9a0
Revises: g4b5c6d7e8f9
Create Date: 2026-12-10 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "h5c6d7e8f9a0"
down_revision: Union[str, Sequence[str], None] = "g4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_providers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ai_providers_id"), "ai_providers", ["id"], unique=False)
    op.create_index(op.f("ix_ai_providers_name"), "ai_providers", ["name"], unique=True)
    op.create_index(op.f("ix_ai_providers_is_active"), "ai_providers", ["is_active"], unique=False)
    op.create_index(op.f("ix_ai_providers_last_used_at"), "ai_providers", ["last_used_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_providers_last_used_at"), table_name="ai_providers")
    op.drop_index(op.f("ix_ai_providers_is_active"), table_name="ai_providers")
    op.drop_index(op.f("ix_ai_providers_name"), table_name="ai_providers")
    op.drop_index(op.f("ix_ai_providers_id"), table_name="ai_providers")
    op.drop_table("ai_providers")
