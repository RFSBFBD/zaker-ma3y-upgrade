"""Several providers with automatic failover: priority, the provider's own daily limits, cooldown, and tokens per call."""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("priority", sa.Integer(), nullable=False, server_default="100"))
    op.add_column("ai_providers", sa.Column("daily_requests", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("ai_providers", sa.Column("daily_tokens", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("ai_providers", sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ai_call_log", sa.Column("tokens", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    for c in ("priority", "daily_requests", "daily_tokens", "cooldown_until"):
        op.drop_column("ai_providers", c)
    op.drop_column("ai_call_log", "tokens")
