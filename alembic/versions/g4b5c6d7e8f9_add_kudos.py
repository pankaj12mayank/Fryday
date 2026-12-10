"""peer kudos table

Revision ID: g4b5c6d7e8f9
Revises: f3a4b5c6d7e8
Create Date: 2026-12-10 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "g4b5c6d7e8f9"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "kudos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("from_user_id", sa.Integer(), nullable=False),
        sa.Column("to_user_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("kudos_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["from_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["to_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_kudos_id"), "kudos", ["id"], unique=False)
    op.create_index(op.f("ix_kudos_from_user_id"), "kudos", ["from_user_id"], unique=False)
    op.create_index(op.f("ix_kudos_to_user_id"), "kudos", ["to_user_id"], unique=False)
    op.create_index(op.f("ix_kudos_kudos_date"), "kudos", ["kudos_date"], unique=False)
    op.create_index("ix_kudos_to_date", "kudos", ["to_user_id", "kudos_date"], unique=False)
    op.create_index("ix_kudos_from_date", "kudos", ["from_user_id", "kudos_date"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_kudos_from_date", table_name="kudos")
    op.drop_index("ix_kudos_to_date", table_name="kudos")
    op.drop_index(op.f("ix_kudos_kudos_date"), table_name="kudos")
    op.drop_index(op.f("ix_kudos_to_user_id"), table_name="kudos")
    op.drop_index(op.f("ix_kudos_from_user_id"), table_name="kudos")
    op.drop_index(op.f("ix_kudos_id"), table_name="kudos")
    op.drop_table("kudos")
