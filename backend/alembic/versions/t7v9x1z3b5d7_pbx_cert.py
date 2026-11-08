"""Telephony stage 4: PBX certificate renewal state on pbx_settings — 2026-11-08.

Revision ID: t7v9x1z3b5d7
Revises: s6u8w0y2a4c6
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t7v9x1z3b5d7"
down_revision = "s6u8w0y2a4c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("cert_auto", sa.Boolean, nullable=False, server_default="false"))
    op.add_column("pbx_settings", sa.Column("cert_email", sa.String(255)))
    op.add_column("pbx_settings", sa.Column("cert_last", postgresql.JSONB, nullable=False, server_default="{}"))
    op.add_column("pbx_settings", sa.Column("cert_manual_ok_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for c in ("cert_manual_ok_at", "cert_last", "cert_email", "cert_auto"):
        op.drop_column("pbx_settings", c)
