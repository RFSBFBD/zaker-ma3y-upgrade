"""What the AI router needs to count: one row per attempt, and the key/account/difficulty it belonged to.

Additive only. Every new column on ``ai_call_log`` is nullable or has a server default, so the code that shipped
before the router keeps reading and writing the same table, and no existing row changes meaning. Nothing is
dropped and no existing column is altered.

``tokens`` stays the total (in + out) because the older admin screens read it; ``tokens_in``/``tokens_out`` split
it for the router's own numbers, and ``cost_usd`` is what the attempt actually cost at that provider's price.
"""
from alembic import op
import sqlalchemy as sa

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_call_log", sa.Column("provider_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_ai_call_log_provider", "ai_call_log", "ai_providers", ["provider_id"], ["id"], ondelete="SET NULL")
    op.add_column("ai_call_log", sa.Column("lane", sa.String(12), nullable=False, server_default=""))
    op.add_column("ai_call_log", sa.Column("difficulty", sa.String(10), nullable=False, server_default=""))
    op.add_column("ai_call_log", sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("ai_call_log", sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("ai_call_log", sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"))
    op.add_column("ai_call_log", sa.Column("user_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_ai_call_log_user", "ai_call_log", "users", ["user_id"], ["id"], ondelete="SET NULL")
    op.add_column("ai_call_log", sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("ai_call_log", sa.Column("raced", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_ai_call_log_provider_created", "ai_call_log", ["provider_id", "created_at"])
    op.create_index("ix_ai_call_log_user_created", "ai_call_log", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_call_log_user_created", table_name="ai_call_log")
    op.drop_index("ix_ai_call_log_provider_created", table_name="ai_call_log")
    op.drop_column("ai_call_log", "raced")
    op.drop_column("ai_call_log", "attempt")
    op.drop_constraint("fk_ai_call_log_user", "ai_call_log", type_="foreignkey")
    op.drop_column("ai_call_log", "user_id")
    op.drop_column("ai_call_log", "cost_usd")
    op.drop_column("ai_call_log", "tokens_out")
    op.drop_column("ai_call_log", "tokens_in")
    op.drop_column("ai_call_log", "difficulty")
    op.drop_column("ai_call_log", "lane")
    op.drop_constraint("fk_ai_call_log_provider", "ai_call_log", type_="foreignkey")
    op.drop_column("ai_call_log", "provider_id")
