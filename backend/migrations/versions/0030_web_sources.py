"""Web source list on chat messages."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("web_sources", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_messages", "web_sources")
