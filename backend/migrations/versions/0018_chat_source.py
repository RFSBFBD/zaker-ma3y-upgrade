"""label chat answers by source (lecture or external knowledge)

Revision ID: 0018
"""
import sqlalchemy as sa
from alembic import op

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('source', sa.String(10), nullable=False, server_default='lecture'))


def downgrade() -> None:
    op.drop_column('chat_messages', 'source')
