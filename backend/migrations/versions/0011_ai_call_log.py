"""AI call log: latency and error class

Revision ID: 0011
"""
import sqlalchemy as sa
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('ai_call_log',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('task', sa.String(30), nullable=False, server_default=''),
        sa.Column('provider', sa.String(30), nullable=False, server_default=''),
        sa.Column('model', sa.String(100), nullable=False, server_default=''),
        sa.Column('ms', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('ok', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('error', sa.String(40), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))


def downgrade() -> None:
    op.drop_table('ai_call_log')
