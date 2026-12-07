"""Who asked for each model call: the student ("user") or the platform's own background work ("background").

The hourly abuse cap now counts the student's own calls only, so a lecture being processed cannot eat the
allowance the student then needs for questions. Existing rows are classified from their run's goal.

NOTE: the storage branch (feat/storage-phase1) also claims revision 0034. Whichever merges second renumbers.
"""
from alembic import op
import sqlalchemy as sa

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usage_ledger", sa.Column("source", sa.String(12), nullable=False, server_default="user"))
    op.execute("UPDATE usage_ledger l SET source = 'background' "
               "FROM agent_runs r WHERE l.run_id = r.id AND r.goal = 'study_pack'")


def downgrade() -> None:
    op.drop_column("usage_ledger", "source")
