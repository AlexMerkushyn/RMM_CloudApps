"""Telephony stage B part 2: the last `security.status` the portal saw (baseline of ports / hashes / admins) — 2026-11-11.

Revision ID: c2e4g6i8k0m2
Revises: b1d3f5h7j9l1
Create Date: 2026-11-11
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c2e4g6i8k0m2"
down_revision = "b1d3f5h7j9l1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("security_state", JSONB, nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("pbx_settings", "security_state")
