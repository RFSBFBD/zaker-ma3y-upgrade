"""ai_providers: why a row is benched (a spent quota is not a rate limit)

Revision ID: 0042
Revises: 0041
"""
from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("cooldown_reason", sa.String(length=20), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("ai_providers", "cooldown_reason")
