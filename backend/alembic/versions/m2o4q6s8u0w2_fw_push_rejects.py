"""Firewalls: fw_push_rejects — the pushes the portal refused (a wrong / replaced token, another company's FortiGate), so
«לא מדווח» can say why (owner 2026-10-22).

Revision ID: m2o4q6s8u0w2
Revises: l1n3p5r7t9v1
Create Date: 2026-10-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "m2o4q6s8u0w2"
down_revision = "l1n3p5r7t9v1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fw_push_rejects",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(160), nullable=False, unique=True),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("serial", sa.String(64), nullable=True, index=True),
        sa.Column("hostname", sa.String(255), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("token_hint", sa.String(16), nullable=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(20), nullable=True),
        sa.Column("count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("fw_push_rejects")
