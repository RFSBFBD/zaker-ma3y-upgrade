"""Why an account is closed: the strike rule's automatic lock, or a person's decision.

Additive and nullable. Every row that is already locked reads back with no reason, which the access layer treats as
"admin" — the sentence the card showed before this change — so nothing a current student sees flips, and no existing
row changes meaning. Opening the account (``activate``) clears the value again.
"""
from alembic import op
import sqlalchemy as sa

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("locked_reason", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "locked_reason")
