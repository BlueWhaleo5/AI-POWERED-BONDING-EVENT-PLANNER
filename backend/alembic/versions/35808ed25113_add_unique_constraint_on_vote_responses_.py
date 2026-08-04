"""add unique constraint on vote_responses session voter

Revision ID: 35808ed25113
Revises: 78636b2a74a1
Create Date: 2026-08-04 21:04:58.274690

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '35808ed25113'
down_revision: Union[str, None] = '78636b2a74a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_vote_response_session_voter", "vote_responses", ["session_id", "voter_name"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_vote_response_session_voter", "vote_responses", type_="unique")
