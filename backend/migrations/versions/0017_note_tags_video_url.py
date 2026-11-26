"""note tags and lecture video link

Revision ID: 0017
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('notes', sa.Column('tags', postgresql.JSONB(), nullable=False, server_default='[]'))
    op.add_column('lectures', sa.Column('source_url', sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column('lectures', 'source_url')
    op.drop_column('notes', 'tags')
