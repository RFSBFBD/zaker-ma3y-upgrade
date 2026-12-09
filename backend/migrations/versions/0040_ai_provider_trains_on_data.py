"""ai_providers: let the admin mark a provider as training on the data it receives

The owner's rule (2026-12-09): a free tier may be used, but real student content never stays on a provider that trains on
it. The flag defaults to NULL = derive (free tier we do not run = trains; our own machine = does not), so nothing changes
for existing rows until the admin marks one.

Revision ID: 0040
Revises: 0039
"""
import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_providers", sa.Column("trains_on_data", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_providers", "trains_on_data")
