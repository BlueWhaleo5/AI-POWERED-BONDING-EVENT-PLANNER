"""add last_momo_trans_id to organizations

Revision ID: 78636b2a74a1
Revises: 18e229536077
Create Date: 2026-08-04 17:32:59.494354

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '78636b2a74a1'
down_revision: Union[str, None] = '18e229536077'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('organizations', sa.Column('last_momo_trans_id', sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column('organizations', 'last_momo_trans_id')
