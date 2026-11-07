"""Mail2Priority: limit of auto-replies per recipient per 24 h (default 3, 0 = no limit) — 2026-11-07.

Revision ID: q4s6u8w0y2a4
Revises: y3a5c7e9g1i3
"""
import sqlalchemy as sa
from alembic import op

revision = "q4s6u8w0y2a4"
down_revision = "y3a5c7e9g1i3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("m2p_settings", sa.Column("autoreply_daily_limit", sa.Integer, nullable=False, server_default="3"))


def downgrade() -> None:
    op.drop_column("m2p_settings", "autoreply_daily_limit")
