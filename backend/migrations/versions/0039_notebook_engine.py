"""notebook engine: versioned notebook documents and their history

Revision ID: 0039
Revises: 0038

Additive only. Two new tables; no column is added to, removed from, or rewritten in any existing
table, and no existing row is touched. An older build of the API keeps working against this schema
(it never queries the new tables), and the tables can be dropped without affecting notes, lectures,
library items or accounts.

Rollback plan (full text in docs/NOTEBOOK_DOCUMENT_SCHEMA.md):

  1. `alembic downgrade 0038` drops `notebook_versions` and then `notebooks`. Nothing else changes.
  2. The rows in these two tables are *new* data only (notebook documents and their history). If they
     must survive a rollback, export them first:
        pg_dump --data-only -t notebooks -t notebook_versions  > notebooks_backup.sql
     and restore with `psql < notebooks_backup.sql` after re-upgrading.
  3. Rolling the API image back does not undo this migration: the old build simply ignores the tables.
     That is why the schema change is separate from any behaviour change.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notebooks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=True),
        sa.Column("lecture_id", sa.Integer(), nullable=True),
        sa.Column("faculty_id", sa.String(length=40), nullable=False),
        sa.Column("mode", sa.String(length=8), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("doc_version", sa.Integer(), nullable=False),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column("doc_bytes", sa.Integer(), nullable=False),
        sa.Column("element_count", sa.Integer(), nullable=False),
        sa.Column("last_request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["lecture_id"], ["lectures.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_notebooks_owner_id"), "notebooks", ["owner_id"], unique=False)
    op.create_index("ix_notebooks_owner_updated", "notebooks", ["owner_id", "updated_at"], unique=False)

    op.create_table(
        "notebook_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("notebook_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column("doc_bytes", sa.Integer(), nullable=False),
        sa.Column("element_count", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["notebook_id"], ["notebooks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("notebook_id", "request_id", name="uq_notebook_version_request"),
        sa.UniqueConstraint("notebook_id", "version", name="uq_notebook_version"),
    )
    op.create_index(op.f("ix_notebook_versions_notebook_id"), "notebook_versions", ["notebook_id"], unique=False)
    op.create_index("ix_notebook_versions_nb_version", "notebook_versions", ["notebook_id", "version"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_notebook_versions_nb_version", table_name="notebook_versions")
    op.drop_index(op.f("ix_notebook_versions_notebook_id"), table_name="notebook_versions")
    op.drop_table("notebook_versions")
    op.drop_index("ix_notebooks_owner_updated", table_name="notebooks")
    op.drop_index(op.f("ix_notebooks_owner_id"), table_name="notebooks")
    op.drop_table("notebooks")
