"""Firewalls: more FortiGates per company (fw_links) and multi-VDOM data (fw_devices.vdoms) — 2026-10-14.

Revision ID: b0d2f4h6j8l0
Revises: a9c1e3g5i7k9
Create Date: 2026-10-14
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "b0d2f4h6j8l0"
down_revision = "a9c1e3g5i7k9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("fw_devices", sa.Column("vdoms", JSONB, nullable=False, server_default="{}"))
    op.create_table(
        "fw_links",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("label", sa.String(120)),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("token_hash", sa.String(64), unique=True, index=True),
        sa.Column("token_hint", sa.String(16)),
        sa.Column("token_created_at", sa.DateTime(timezone=True)),
        sa.Column("token_created_by", sa.String(255)),
        sa.Column("options", JSONB, nullable=False, server_default="{}"),
        sa.Column("sftp_user", sa.String(40), unique=True),
        sa.Column("sftp_pass_hash", sa.String(64)),
        sa.Column("sftp_last_at", sa.DateTime(timezone=True)),
        sa.Column("device_id", sa.Integer, sa.ForeignKey("fw_devices.id", ondelete="SET NULL")),
        sa.Column("last_push_at", sa.DateTime(timezone=True)),
        sa.Column("last_ip", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("fw_links")
    op.drop_column("fw_devices", "vdoms")
