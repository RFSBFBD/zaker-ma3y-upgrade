"""assets record which storage backend holds their bytes

Additive: one nullable-free column with a server default, so every existing row is `local` - which is true, they are
all on the local disk. Rollback drops the column; the bytes are untouched either way.

Revision ID: 0043
Revises: 0042
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assets", sa.Column("store", sa.String(40), nullable=False, server_default="local"))


def downgrade() -> None:
    op.drop_column("assets", "store")
