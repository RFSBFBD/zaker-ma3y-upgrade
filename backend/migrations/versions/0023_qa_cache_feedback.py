"""answer cache, feedback, shared reviewed answers

Revision ID: 0023
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('cache_id', sa.Integer(), nullable=True))
    op.add_column('chat_messages', sa.Column('served_from_cache', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('qa_cache',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('lecture_id', sa.Integer(), sa.ForeignKey('lectures.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('key', sa.String(64), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('cites', postgresql.JSONB(), nullable=False),
        sa.Column('reviewed', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('flagged', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('hits', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('lecture_id', 'key', name='uq_qa_cache_key'))
    op.create_table('qa_feedback',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('chat_messages.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rating', sa.String(4), nullable=False),
        sa.Column('reason', sa.String(12), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('message_id', 'user_id', name='uq_qa_feedback_one'))
    op.create_table('shared_answers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('faculties', postgresql.JSONB(), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('license', sa.String(30), nullable=False),
        sa.Column('attribution', sa.String(500), nullable=False),
        sa.Column('source_url', sa.String(300), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='draft', index=True),
        sa.Column('from_cache_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade() -> None:
    op.drop_table('shared_answers')
    op.drop_table('qa_feedback')
    op.drop_table('qa_cache')
    op.drop_column('chat_messages', 'served_from_cache')
    op.drop_column('chat_messages', 'cache_id')
