"""per-student AI limit overrides

Revision ID: 0012
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('ai_limits', JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'ai_limits')
