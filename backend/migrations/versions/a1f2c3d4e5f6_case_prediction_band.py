"""case prediction confidence band

Revision ID: a1f2c3d4e5f6
Revises: 3cb411555970
Create Date: 2026-12-31 12:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1f2c3d4e5f6'
down_revision: str | None = '3cb411555970'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'case',
        sa.Column('predicted_lower_minutes', sa.Integer(), nullable=True),
    )
    op.add_column(
        'case',
        sa.Column('predicted_upper_minutes', sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('case', 'predicted_upper_minutes')
    op.drop_column('case', 'predicted_lower_minutes')
