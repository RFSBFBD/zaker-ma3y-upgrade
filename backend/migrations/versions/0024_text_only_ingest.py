"""YouTube link removed; resumable chunk transcripts for recordings

Revision ID: 0024
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column('lectures', 'source_url')
    op.add_column('uploads', sa.Column('partial', postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('uploads', 'partial')
    op.add_column('lectures', sa.Column('source_url', sa.String(length=200), nullable=True))
