"""ai_call_log: an index for the shared health read (provider name + time)

The router now derives each key's recent health from ai_call_log so the API process and the worker process (and any
future instance) share one view instead of each keeping its own in-memory board. That read is "last 15 minutes, grouped
by provider name", which the existing (provider_id, created_at) index does not serve.

Revision ID: 0039
Revises: 0038
"""
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_ai_call_log_provider_name_created", "ai_call_log", ["provider", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ai_call_log_provider_name_created", table_name="ai_call_log")
