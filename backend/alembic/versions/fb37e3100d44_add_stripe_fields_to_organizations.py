"""add_stripe_fields_to_organizations

Revision ID: fb37e3100d44
Revises: 905b8d2b63a6
Create Date: 2026-06-23 15:55:44.413671

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'fb37e3100d44'
down_revision: Union[str, None] = '905b8d2b63a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add Stripe payment fields to organizations table
    op.add_column('organizations', sa.Column('stripe_customer_id', sa.String(length=255), nullable=True))
    op.add_column('organizations', sa.Column('subscription_status', sa.String(length=50), nullable=True))
    op.add_column('organizations', sa.Column('stripe_subscription_id', sa.String(length=255), nullable=True))
    op.add_column('organizations', sa.Column('current_period_end', sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint('uq_organizations_stripe_customer_id', 'organizations', ['stripe_customer_id'])


def downgrade() -> None:
    op.drop_constraint('uq_organizations_stripe_customer_id', 'organizations', type_='unique')
    op.drop_column('organizations', 'current_period_end')
    op.drop_column('organizations', 'stripe_subscription_id')
    op.drop_column('organizations', 'subscription_status')
    op.drop_column('organizations', 'stripe_customer_id')
