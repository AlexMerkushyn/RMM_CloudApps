"""Telephony stage 6: the AMI listener settings (pbx_settings.ami_*) — 2026-11-09.

Revision ID: w0y2a4c6e8g0
Revises: v9x1z3b5d7f9
"""
import sqlalchemy as sa
from alembic import op

revision = "w0y2a4c6e8g0"
down_revision = "v9x1z3b5d7f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("ami_enabled", sa.Boolean, nullable=False, server_default="false"))
    op.add_column("pbx_settings", sa.Column("ami_ssh_user", sa.String(64), nullable=False, server_default="portalami"))
    op.add_column("pbx_settings", sa.Column("ami_user", sa.String(64), nullable=False, server_default="portal_ro"))
    op.add_column("pbx_settings", sa.Column("ami_secret_enc", sa.LargeBinary))
    op.add_column("pbx_settings", sa.Column("ami_private_key_enc", sa.LargeBinary))
    op.add_column("pbx_settings", sa.Column("ami_public_key", sa.Text))
    op.add_column("pbx_settings", sa.Column("ami_key_created_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for c in ("ami_key_created_at", "ami_public_key", "ami_private_key_enc", "ami_secret_enc", "ami_user", "ami_ssh_user", "ami_enabled"):
        op.drop_column("pbx_settings", c)
