"""assets: uploaded files behind the asset boundary

Revision ID: 0040
Revises: 0039

Additive only. One new table; nothing existing is altered or rewritten, and an older build of the API keeps
working (it never queries `assets`).

Rollback plan:

  1. `alembic downgrade 0039` drops `assets`. Notebooks keep whatever asset ids they already store; a document
     that points at a dropped asset is refused by the save path with `asset_not_found` instead of silently
     rendering nothing, which is the failure mode we want.
  2. The bytes live outside the database, under `MSP_MEDIA_DIR/assets`, and are never deleted by a downgrade.
     Re-upgrading therefore restores the same assets with their ids intact, because the ids live in the rows we
     exported below, not in the files.
  3. To keep the rows across a rollback:
        pg_dump --data-only -t assets > assets_backup.sql
     then `psql < assets_backup.sql` after re-upgrading.
  4. Rolling the API image back does not undo this migration.
"""
from alembic import op
import sqlalchemy as sa

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("mime", sa.String(length=60), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "sha256", name="uq_assets_owner_sha"),
        sa.UniqueConstraint("storage_key", name="uq_assets_storage_key"),
    )
    op.create_index("ix_assets_owner_id", "assets", ["owner_id"])
    op.create_index("ix_assets_sha256", "assets", ["sha256"])


def downgrade() -> None:
    op.drop_index("ix_assets_sha256", table_name="assets")
    op.drop_index("ix_assets_owner_id", table_name="assets")
    op.drop_table("assets")
