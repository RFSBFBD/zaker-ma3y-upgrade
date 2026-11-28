"""Named chats per lecture

Revision ID: 0025
"""
import sqlalchemy as sa
from alembic import op

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('chat_threads',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('lecture_id', sa.Integer(), sa.ForeignKey('lectures.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_chat_threads_lecture_id', 'chat_threads', ['lecture_id'])
    op.add_column('chat_messages', sa.Column('thread_id', sa.Integer(), sa.ForeignKey('chat_threads.id', ondelete='CASCADE'), nullable=True))
    op.create_index('ix_chat_messages_thread_id', 'chat_messages', ['thread_id'])
    op.add_column('lectures', sa.Column('active_thread_id', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('lectures', 'active_thread_id')
    op.drop_index('ix_chat_messages_thread_id', table_name='chat_messages')
    op.drop_column('chat_messages', 'thread_id')
    op.drop_index('ix_chat_threads_lecture_id', table_name='chat_threads')
    op.drop_table('chat_threads')
