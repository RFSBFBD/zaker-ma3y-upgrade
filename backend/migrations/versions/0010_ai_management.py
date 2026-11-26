"""AI Management: providers with encrypted keys, per-task routing

Revision ID: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('ai_providers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(60), nullable=False, unique=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('base_url', sa.String(200), nullable=False, server_default=''),
        sa.Column('model', sa.String(100), nullable=False, server_default=''),
        sa.Column('account_id', sa.String(80), nullable=False, server_default=''),
        sa.Column('key_enc', sa.Text(), nullable=False, server_default=''),
        sa.Column('key_last4', sa.String(8), nullable=False, server_default=''),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('role', sa.String(10), nullable=False, server_default='none'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('ai_routes',
        sa.Column('task', sa.String(30), primary_key=True),
        sa.Column('provider_id', sa.Integer(), sa.ForeignKey('ai_providers.id', ondelete='SET NULL'), nullable=True),
        sa.Column('model', sa.String(100), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_table('ai_routes')
    op.drop_table('ai_providers')
