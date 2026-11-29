"""Segment embeddings for hybrid retrieval (bge-m3 via Cloudflare free allowance). Nullable: computed on first question."""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lectures", sa.Column("seg_vecs", sa.LargeBinary(), nullable=True))
    op.add_column("lectures", sa.Column("seg_vecs_sha", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("lectures", "seg_vecs_sha")
    op.drop_column("lectures", "seg_vecs")
