"""Open the AI usage caps for everyone: stored old defaults become 0 (no cap). The admin can set a cap again."""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for k, old in (("daily_global_budget_usd", "2"), ("user_daily_budget_usd", "0.5"), ("trial_chat_questions", "50")):
        op.execute(f"UPDATE settings SET value='0' WHERE key='{k}' AND value='{old}'")


def downgrade() -> None:
    pass
