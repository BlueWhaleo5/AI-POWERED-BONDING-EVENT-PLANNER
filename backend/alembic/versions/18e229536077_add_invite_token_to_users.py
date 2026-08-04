"""add invite_token to users

Revision ID: 18e229536077
Revises: cbf647588a65
Create Date: 2026-08-04 17:30:04.027310

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '18e229536077'
down_revision: Union[str, None] = 'cbf647588a65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('invite_token', sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'invite_token')
