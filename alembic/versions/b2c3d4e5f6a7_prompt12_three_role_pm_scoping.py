"""prompt12_three_role_rbac_and_pm_project_scoping

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-03 16:30:00.000000

Role conversion performed by this migration
-------------------------------------------
* ``admin``            -> ``super_admin``
* ``pmo``              -> ``project_manager``
* ``manager``          -> ``project_manager``
* ``hr``               -> ``hr`` (unchanged)
* ``employee``         -> kept as a directory-only account and deactivated.
  The login endpoint rejects any role outside ``VALID_ROLES`` so employee
  accounts can never obtain a session, even if reactivated manually.

Data preserved
--------------
No rows are deleted. Existing projects keep their ``pmo_owner_id`` and each
owner whose converted role is ``project_manager`` receives a matching row in
``project_manager_assignments`` so project scoping works immediately after the
upgrade.

Downgrade limitation
--------------------
The original distinction between ``pmo`` and ``manager`` cannot be recovered
from the converted ``project_manager`` rows, so downgrade maps every
``project_manager`` account back to ``pmo``. Employee accounts that this
migration deactivated are reactivated, but any employee account that was
already inactive before the upgrade cannot be distinguished. Both limitations
are intentional and documented instead of deleting or inventing data.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create PM project assignments, convert roles, and deactivate employee logins."""
    op.create_table(
        "project_manager_assignments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_manager"),
    )
    op.create_index(op.f("ix_project_manager_assignments_id"), "project_manager_assignments", ["id"], unique=False)
    op.create_index(
        op.f("ix_project_manager_assignments_project_id"),
        "project_manager_assignments",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_project_manager_assignments_user_id"),
        "project_manager_assignments",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_project_manager_assignments_is_active"),
        "project_manager_assignments",
        ["is_active"],
        unique=False,
    )

    # Convert the five-role model to the three-role model without deleting rows.
    op.execute("UPDATE users SET role = 'super_admin' WHERE role = 'admin'")
    op.execute("UPDATE users SET role = 'project_manager' WHERE role = 'pmo'")
    op.execute("UPDATE users SET role = 'project_manager' WHERE role = 'manager'")
    op.execute("UPDATE users SET is_active = false WHERE role = 'employee'")

    # Backfill explicit PM assignments from the existing project owner link so
    # converted project_manager accounts immediately see their old projects.
    op.execute(
        """
        INSERT INTO project_manager_assignments (project_id, user_id, is_active, created_at)
        SELECT p.id, p.pmo_owner_id, true, CURRENT_TIMESTAMP
        FROM projects p
        JOIN users u ON u.id = p.pmo_owner_id
        WHERE p.pmo_owner_id IS NOT NULL
          AND u.role = 'project_manager'
        """
    )


def downgrade() -> None:
    """Restore the legacy role labels and remove PM project assignments."""
    op.execute("UPDATE users SET role = 'pmo' WHERE role = 'project_manager'")
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'super_admin'")
    op.execute("UPDATE users SET is_active = true WHERE role = 'employee'")

    op.drop_index(
        op.f("ix_project_manager_assignments_is_active"),
        table_name="project_manager_assignments",
    )
    op.drop_index(
        op.f("ix_project_manager_assignments_user_id"),
        table_name="project_manager_assignments",
    )
    op.drop_index(
        op.f("ix_project_manager_assignments_project_id"),
        table_name="project_manager_assignments",
    )
    op.drop_index(op.f("ix_project_manager_assignments_id"), table_name="project_manager_assignments")
    op.drop_table("project_manager_assignments")
