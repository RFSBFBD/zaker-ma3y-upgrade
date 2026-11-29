"""Per-lecture cite references for multi-lecture answers."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("cite_refs", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_messages", "cite_refs")
