"""add support_tickets table

Revision ID: cbf647588a65
Revises: 6b5bb3c52dc0
Create Date: 2026-07-20 15:44:39.597623

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'cbf647588a65'
down_revision: Union[str, None] = '6b5bb3c52dc0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ticket_status_enum = sa.Enum("open", "in_progress", "resolved", name="ticketstatus", create_type=False)


def upgrade() -> None:
    # Plain checkfirst=True has proven unreliable against the pooled/pgbouncer
    # connection this project runs behind (pg_type lookup vs. CREATE TYPE can
    # land in different pooled backends) — use an idempotent DO block instead.
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE ticketstatus AS ENUM ('open', 'in_progress', 'resolved');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)
    op.create_table(
        "support_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("summary", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("page_context", sa.String(255)),
        sa.Column("browser_info", sa.String(255)),
        sa.Column("status", ticket_status_enum, nullable=False, server_default="open"),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reporter_email", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("support_tickets")
    ticket_status_enum.drop(op.get_bind(), checkfirst=True)
