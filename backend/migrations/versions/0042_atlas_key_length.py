"""atlas structure keys: the source's real paths are longer than the 80 characters the first version allowed

BodyParts3D nests structures by path, and the deepest paths in the shipped seed are 252 characters
(`heart.left_side_of_heart...papillary_muscle_of_left_ventricle_2`). Widening a varchar is additive: no row is
rewritten and nothing else changes. The unique index on the column is rebuilt by the database as part of the change.

Rollback: narrowing back to 80 fails on any imported structure longer than that, so a downgrade has to drop the
imported atlas content first (`DELETE FROM atlas_structures WHERE length(key) > 80;` - the mesh mappings go with it
through the cascade). Notebook annotations store the key as plain text, so they survive either way.

Revision ID: 0042
Revises: 0041
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("atlas_structures", "key", type_=sa.String(300), existing_type=sa.String(80),
                    existing_nullable=False)


def downgrade() -> None:
    op.alter_column("atlas_structures", "key", type_=sa.String(80), existing_type=sa.String(300),
                    existing_nullable=False)
