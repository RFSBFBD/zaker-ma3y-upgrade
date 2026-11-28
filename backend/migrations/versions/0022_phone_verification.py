"""manual phone verification: users.phone_pending, one-time code purpose

Revision ID: 0022
"""
import sqlalchemy as sa
from alembic import op

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('phone_pending', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('password_resets', sa.Column('purpose', sa.String(10), nullable=False, server_default='reset'))


def downgrade() -> None:
    op.drop_column('password_resets', 'purpose')
    op.drop_column('users', 'phone_pending')
