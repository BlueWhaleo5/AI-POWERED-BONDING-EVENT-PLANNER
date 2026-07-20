"""add platform_role and is_banned to users

Revision ID: 6b5bb3c52dc0
Revises: b1b46f304344
Create Date: 2026-07-20 13:13:38.738502

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6b5bb3c52dc0'
down_revision: Union[str, None] = 'b1b46f304344'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


platform_role_enum = sa.Enum("member", "moderator", "smod", "admin", name="platformrole")


def upgrade() -> None:
    platform_role_enum.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "users",
        sa.Column("platform_role", platform_role_enum, nullable=False, server_default="member"),
    )
    op.add_column(
        "users",
        sa.Column("is_banned", sa.Boolean(), nullable=False, server_default="false"),
    )
    # Backfill: anyone already flagged is_platform_admin=True becomes the top tier.
    op.execute("UPDATE users SET platform_role = 'admin' WHERE is_platform_admin = true")


def downgrade() -> None:
    op.drop_column("users", "is_banned")
    op.drop_column("users", "platform_role")
    platform_role_enum.drop(op.get_bind(), checkfirst=True)
