"""FSRS scheduling state on flashcards (py-fsrs, MIT). Nullable: old cards are bootstrapped on first review."""
from alembic import op
import sqlalchemy as sa

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for n, t in (("fsrs_state", sa.Integer()), ("fsrs_step", sa.Integer()), ("stability", sa.Float()), ("difficulty", sa.Float())):
        op.add_column("flashcards", sa.Column(n, t, nullable=True))


def downgrade() -> None:
    for n in ("difficulty", "stability", "fsrs_step", "fsrs_state"):
        op.drop_column("flashcards", n)
