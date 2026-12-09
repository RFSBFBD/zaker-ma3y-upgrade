"""ai_providers: a measured quality coefficient and a per-row money ceiling

Revision ID: 0041
Revises: 0040
"""
from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("quality", sa.Float(), nullable=False, server_default="1.0"))
    op.add_column("ai_providers", sa.Column("daily_usd", sa.Float(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("ai_providers", "daily_usd")
    op.drop_column("ai_providers", "quality")
