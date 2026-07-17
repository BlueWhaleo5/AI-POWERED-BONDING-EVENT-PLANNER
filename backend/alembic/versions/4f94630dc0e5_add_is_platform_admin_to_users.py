"""add is_platform_admin to users

Revision ID: 4f94630dc0e5
Revises: cf632805d404
Create Date: 2026-07-17 10:51:42.564763

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4f94630dc0e5'
down_revision: Union[str, None] = 'cf632805d404'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("users", "is_platform_admin")
