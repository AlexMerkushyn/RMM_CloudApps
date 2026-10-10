"""Remote-access wizard: which portal address the FortiGate blocks / AD scripts push to (2026-10-10).

Revision ID: u3w5y7a9c1e3
Revises: t2v4x6z8b0d2
Create Date: 2026-10-10
"""
import sqlalchemy as sa
from alembic import op

revision = "u3w5y7a9c1e3"
down_revision = "t2v4x6z8b0d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("fw_sources", sa.Column("portal_host", sa.String(255)))
    op.add_column("ad_sync_sources", sa.Column("portal_host", sa.String(255)))


def downgrade() -> None:
    op.drop_column("ad_sync_sources", "portal_host")
    op.drop_column("fw_sources", "portal_host")
