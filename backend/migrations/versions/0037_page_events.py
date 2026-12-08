"""Page analytics: one row per page view or named event from the browser.

Additive only: a new table, nothing existing changes, so the previous code keeps running against this schema.
down_revision is 0036, the schema production is on; the accounts migration (0035) is still not part of a release,
so it has to chain after this one if it ever ships.

The table is anonymous: the browser makes its own visitor and session ids, and the server stores no IP and no
content. ``user_id`` is filled server-side when the tracking request happens to carry a session cookie.
"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "page_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("visitor_id", sa.String(40), nullable=False, index=True),
        sa.Column("session_id", sa.String(40), nullable=False, server_default="", index=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("kind", sa.String(12), nullable=False, server_default="pageview"),
        sa.Column("name", sa.String(60), nullable=False, server_default=""),
        sa.Column("path", sa.String(300), nullable=False, server_default=""),
        sa.Column("referrer", sa.String(300), nullable=False, server_default=""),
        sa.Column("utm_source", sa.String(80), nullable=False, server_default=""),
        sa.Column("utm_medium", sa.String(80), nullable=False, server_default=""),
        sa.Column("utm_campaign", sa.String(120), nullable=False, server_default=""),
        sa.Column("device", sa.String(10), nullable=False, server_default=""),
        sa.Column("lang", sa.String(5), nullable=False, server_default=""),
        sa.Column("mode", sa.String(8), nullable=False, server_default=""),
        sa.Column("ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("page_events")
