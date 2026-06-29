"""group features: co-editor, venue suggestions, comment item_ref

Revision ID: c7f1349d7be9
Revises: fb37e3100d44
Create Date: 2026-06-29 13:56:50.368516

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c7f1349d7be9'
down_revision: Union[str, None] = 'fb37e3100d44'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'venue_suggestions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('venue_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('venue_name', sa.String(length=255), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('suggested_by_name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['session_id'], ['vote_sessions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['venue_id'], ['venues.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'venue_suggestion_votes',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('suggestion_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('voter_name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['suggestion_id'], ['venue_suggestions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('suggestion_id', 'voter_name', name='uq_suggestion_voter'),
    )
    op.add_column('comments', sa.Column('guest_name', sa.String(length=255), nullable=True))
    op.add_column('comments', sa.Column('item_ref', sa.String(length=100), server_default='general', nullable=False))
    op.alter_column('comments', 'user_id', existing_type=sa.UUID(), nullable=True)
    op.add_column('proposals', sa.Column('co_editor_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_proposals_co_editor_id_users', 'proposals', 'users', ['co_editor_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_proposals_co_editor_id_users', 'proposals', type_='foreignkey')
    op.drop_column('proposals', 'co_editor_id')
    op.alter_column('comments', 'user_id', existing_type=sa.UUID(), nullable=False)
    op.drop_column('comments', 'item_ref')
    op.drop_column('comments', 'guest_name')
    op.drop_table('venue_suggestion_votes')
    op.drop_table('venue_suggestions')
