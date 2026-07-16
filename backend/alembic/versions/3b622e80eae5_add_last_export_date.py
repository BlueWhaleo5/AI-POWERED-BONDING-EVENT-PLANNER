"""add last_export_date

Revision ID: 3b622e80eae5
Revises: e4644a291001
Create Date: 2026-07-08 10:53:40.374591

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '3b622e80eae5'
down_revision: Union[str, None] = 'e4644a291001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('last_export_date', sa.DateTime(timezone=True), nullable=True))

def downgrade() -> None:
    op.drop_column('users', 'last_export_date')
