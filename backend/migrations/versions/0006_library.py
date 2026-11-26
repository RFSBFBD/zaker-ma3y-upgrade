"""admin-curated library items and sticker attribution

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('note_images', sa.Column('attribution', sa.Text(), nullable=True))
    for c, d in (('lx', '0.5'), ('ly', '0.5'), ('lscale', '1.0'), ('lrot', '0.0')):
        op.add_column('note_images', sa.Column(c, sa.Float(), nullable=False, server_default=d))
    op.create_table('library_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('faculties', postgresql.JSONB(), nullable=False),
        sa.Column('subjects', postgresql.JSONB(), nullable=False),
        sa.Column('pack_key', sa.String(length=80), nullable=True),
        sa.Column('pack_hash', sa.String(length=64), nullable=True),
        sa.Column('topic', sa.String(length=60), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('title_en', sa.String(length=120), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('preview_mime', sa.String(length=20), nullable=False),
        sa.Column('preview', sa.LargeBinary(), nullable=False),
        sa.Column('model', sa.LargeBinary(), nullable=True),
        sa.Column('source_url', sa.String(length=300), nullable=False),
        sa.Column('author', sa.String(length=200), nullable=False),
        sa.Column('license', sa.String(length=30), nullable=False),
        sa.Column('attribution', sa.String(length=500), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'))
    op.create_index(op.f('ix_library_items_pack_key'), 'library_items', ['pack_key'], unique=True)
    op.create_index(op.f('ix_library_items_status'), 'library_items', ['status'], unique=False)


def downgrade() -> None:
    op.drop_table('library_items')
    for c in ('lrot', 'lscale', 'ly', 'lx'):
        op.drop_column('note_images', c)
    op.drop_column('note_images', 'attribution')
