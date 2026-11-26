"""when an AI key was last set (rotation reminder)

Revision ID: 0013
"""
import sqlalchemy as sa
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('ai_providers', sa.Column('key_set_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('ai_providers', 'key_set_at')
