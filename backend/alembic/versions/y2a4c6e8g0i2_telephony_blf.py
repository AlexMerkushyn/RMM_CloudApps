"""Telephony: the BLF buttons list (pbx_settings.blf_rows) — 2026-11-09.

Revision ID: y2a4c6e8g0i2
Revises: x1z3b5d7f9h1
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "y2a4c6e8g0i2"
down_revision = "x1z3b5d7f9h1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("blf_rows", JSONB, nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("pbx_settings", "blf_rows")
