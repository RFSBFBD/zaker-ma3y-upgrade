"""atlas domain model: organisms, systems, nested structures and the mesh mapping

Additive only: four new tables, nothing existing is touched. Rollback drops them in reverse order, and a notebook
that already stored a structure key keeps the key as plain text, so dropping these tables loses no notebook data.

Revision ID: 0041
Revises: 0040
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "atlas_organisms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True, index=True),
        sa.Column("name_ar", sa.String(120), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False, server_default=""),
        sa.Column("domain", sa.String(20), nullable=False, server_default="human"),
        sa.Column("variant_of_id", sa.Integer(), sa.ForeignKey("atlas_organisms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("faculties", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "atlas_systems",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True, index=True),
        sa.Column("organism_id", sa.Integer(), sa.ForeignKey("atlas_organisms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name_ar", sa.String(120), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False, server_default=""),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "atlas_structures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True, index=True),
        sa.Column("system_id", sa.Integer(), sa.ForeignKey("atlas_systems.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("atlas_structures.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("name_ar", sa.String(120), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False, server_default=""),
        sa.Column("latin", sa.String(120), nullable=False, server_default=""),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "atlas_mesh_map",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("structure_id", sa.Integer(), sa.ForeignKey("atlas_structures.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("mesh_name", sa.String(120), nullable=False),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("structure_id", "asset_id", "mesh_name", name="uq_atlas_mesh_map"),
    )


def downgrade() -> None:
    op.drop_table("atlas_mesh_map")
    op.drop_table("atlas_structures")
    op.drop_table("atlas_systems")
    op.drop_table("atlas_organisms")
