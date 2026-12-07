"""Journey counts for the admin analytics screen: the first time each student reached each step. Counts only, no content."""
from alembic import op
import sqlalchemy as sa

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "journey_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step", sa.String(16), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "step", name="uq_journey_user_step"),
    )
    op.create_index("ix_journey_steps_user_id", "journey_steps", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_journey_steps_user_id", table_name="journey_steps")
    op.drop_table("journey_steps")
