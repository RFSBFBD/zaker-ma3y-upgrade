"""medical knowledge base: approved sources, citable chunks, per-sentence grounding on answers

Revision ID: 0037
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('medical_sources',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('title_en', sa.String(200), nullable=False, server_default=''),
        sa.Column('kind', sa.String(20), nullable=False, server_default='textbook'),
        sa.Column('authors', sa.String(500), nullable=False, server_default=''),
        sa.Column('edition', sa.String(60), nullable=False, server_default=''),
        sa.Column('publisher', sa.String(200), nullable=False, server_default=''),
        sa.Column('year', sa.Integer(), nullable=True),
        sa.Column('url', sa.String(400), nullable=False, server_default=''),
        sa.Column('licence', sa.String(40), nullable=False),
        sa.Column('attribution', sa.String(500), nullable=False),
        sa.Column('language', sa.String(8), nullable=False, server_default='ar'),
        sa.Column('faculties', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('subjects', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(10), nullable=False, server_default='draft'),
        sa.Column('reviewed_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('checksum', sa.String(64), nullable=False),
        sa.Column('chars', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('chunks', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_medical_sources_status', 'medical_sources', ['status'])
    op.create_index('ix_medical_sources_checksum', 'medical_sources', ['checksum'])
    op.create_table('medical_chunks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('source_id', sa.Integer(), sa.ForeignKey('medical_sources.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('n', sa.Integer(), nullable=False),
        sa.Column('heading', sa.String(200), nullable=False, server_default=''),
        sa.Column('page', sa.String(20), nullable=False, server_default=''),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('vecs', sa.LargeBinary(), nullable=True),
        sa.Column('vecs_sha', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('source_id', 'n', name='uq_medical_chunk_n'))
    op.add_column('chat_messages', sa.Column('grounding', postgresql.JSONB(), nullable=True))
    op.add_column('users', sa.Column('ai_training_opt_in', sa.Boolean(), nullable=False, server_default='false'))


def downgrade() -> None:
    op.drop_column('users', 'ai_training_opt_in')
    op.drop_column('chat_messages', 'grounding')
    op.drop_table('medical_chunks')
    op.drop_index('ix_medical_sources_checksum', table_name='medical_sources')
    op.drop_index('ix_medical_sources_status', table_name='medical_sources')
    op.drop_table('medical_sources')
