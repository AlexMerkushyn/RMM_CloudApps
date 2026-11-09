"""Telephony: the unified admin password of the M7 phones (pbx_settings.admin_pwd_*) — 2026-11-09.

Revision ID: x1z3b5d7f9h1
Revises: w0y2a4c6e8g0
"""
import sqlalchemy as sa
from alembic import op

revision = "x1z3b5d7f9h1"
down_revision = "w0y2a4c6e8g0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("admin_pwd_enc", sa.LargeBinary))
    op.add_column("pbx_settings", sa.Column("admin_pwd_set_at", sa.DateTime(timezone=True)))
    op.add_column("pbx_settings", sa.Column("admin_pwd_set_by", sa.String(100)))


def downgrade() -> None:
    for c in ("admin_pwd_set_by", "admin_pwd_set_at", "admin_pwd_enc"):
        op.drop_column("pbx_settings", c)
