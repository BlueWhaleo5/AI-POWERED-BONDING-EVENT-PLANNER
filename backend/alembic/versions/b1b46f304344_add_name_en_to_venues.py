"""add name_en to venues

Revision ID: b1b46f304344
Revises: 4f94630dc0e5
Create Date: 2026-07-17 16:34:52.535922

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b1b46f304344'
down_revision: Union[str, None] = '4f94630dc0e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("venues", sa.Column("name_en", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("venues", "name_en")
