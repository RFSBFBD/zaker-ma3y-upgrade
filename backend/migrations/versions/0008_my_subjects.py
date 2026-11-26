"""student's chosen library subjects

Revision ID: 0008
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('my_subjects', JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'my_subjects')
