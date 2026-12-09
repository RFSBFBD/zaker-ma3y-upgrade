"""A weight per AI provider key: keys with the same priority share the requests in proportion to their weight.

Additive only: one column with a server default, so existing rows keep working and the previous code can still read the
table. down_revision is 0034, the schema production is on: the accounts groundwork migration (0035 on the
account-model-phase1 branch) is NOT part of this release, so when it ships it must chain after this one or a merge
revision must be added, otherwise alembic sees two heads.

Until now the spread was "the key with the fewest calls today goes first", which splits the load equally. A weight lets the
admin say one key should take twice the traffic of another (two free tiers with different limits, for example).
"""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("weight", sa.Integer(), nullable=False, server_default="100"))


def downgrade() -> None:
    op.drop_column("ai_providers", "weight")
