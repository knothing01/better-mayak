"""per-colour rating snapshots

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01 22:30:00

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0005'
down_revision: str | Sequence[str] | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'color_rating_snapshots',
        sa.Column('nm_id', sa.BigInteger(), nullable=False),
        sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
        sa.Column('group_id', sa.String(length=32), nullable=False),
        sa.Column('rating_count', sa.Integer(), nullable=False),
        sa.Column('rating', sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint('nm_id', 'ts'),
    )
    op.create_index('ix_color_rating_snapshots_group_ts', 'color_rating_snapshots', ['group_id', 'ts'])


def downgrade() -> None:
    op.drop_index('ix_color_rating_snapshots_group_ts', table_name='color_rating_snapshots')
    op.drop_table('color_rating_snapshots')
