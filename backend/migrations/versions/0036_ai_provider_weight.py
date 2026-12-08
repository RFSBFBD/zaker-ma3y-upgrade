"""A weight per AI provider key: keys with the same priority share the requests in proportion to their weight.

Additive only: one column with a server default, so existing rows keep working and the previous code can still read the
table. down_revision is 0035 (the accounts groundwork); the accounts branch must be merged before this one.

Until now the spread was "the key with the fewest calls today goes first", which splits the load equally. A weight lets the
admin say one key should take twice the traffic of another (two free tiers with different limits, for example).
"""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("weight", sa.Integer(), nullable=False, server_default="100"))


def downgrade() -> None:
    op.drop_column("ai_providers", "weight")
