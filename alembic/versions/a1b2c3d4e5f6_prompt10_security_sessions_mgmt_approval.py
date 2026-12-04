"""prompt10_security_sessions_mgmt_approval

Revision ID: a1b2c3d4e5f6
Revises: f20c5a567174
Create Date: 2026-12-03 14:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = 'f20c5a567174'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema with user_sessions table and monthly management sign-off columns."""
    op.create_table(
        'user_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('jti', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('csrf_token', sa.String(length=128), nullable=False),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('user_agent', sa.String(length=255), nullable=True),
        sa.Column('is_revoked', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_user_sessions_id'), 'user_sessions', ['id'], unique=False)
    op.create_index(op.f('ix_user_sessions_is_revoked'), 'user_sessions', ['is_revoked'], unique=False)
    op.create_index(op.f('ix_user_sessions_jti'), 'user_sessions', ['jti'], unique=True)
    op.create_index(op.f('ix_user_sessions_user_id'), 'user_sessions', ['user_id'], unique=False)
    op.create_index('ix_user_sessions_user_revoked', 'user_sessions', ['user_id', 'is_revoked'], unique=False)

    op.add_column('monthly_evaluations', sa.Column('management_approval_status', sa.String(length=24), nullable=False, server_default='pending'))
    op.add_column('monthly_evaluations', sa.Column('management_reviewer_id', sa.Integer(), nullable=True))
    op.add_column('monthly_evaluations', sa.Column('management_approved_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('monthly_evaluations', sa.Column('management_remarks', sa.Text(), nullable=True))
    op.create_foreign_key(
        'fk_monthly_mgmt_reviewer_users',
        'monthly_evaluations',
        'users',
        ['management_reviewer_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_monthly_mgmt_reviewer_users', 'monthly_evaluations', type_='foreignkey')
    op.drop_column('monthly_evaluations', 'management_remarks')
    op.drop_column('monthly_evaluations', 'management_approved_at')
    op.drop_column('monthly_evaluations', 'management_reviewer_id')
    op.drop_column('monthly_evaluations', 'management_approval_status')

    op.drop_index('ix_user_sessions_user_revoked', table_name='user_sessions')
    op.drop_index(op.f('ix_user_sessions_user_id'), table_name='user_sessions')
    op.drop_index(op.f('ix_user_sessions_jti'), table_name='user_sessions')
    op.drop_index(op.f('ix_user_sessions_is_revoked'), table_name='user_sessions')
    op.drop_index(op.f('ix_user_sessions_id'), table_name='user_sessions')
    op.drop_table('user_sessions')
