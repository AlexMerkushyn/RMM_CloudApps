"""Telephony stage B: security events, registration baseline, settings — 2026-11-11.

Revision ID: b1d3f5h7j9l1
Revises: y2a4c6e8g0i2
Create Date: 2026-11-11
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "b1d3f5h7j9l1"
down_revision = "y2a4c6e8g0i2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("security", JSONB, nullable=False, server_default="{}"))
    op.create_table(
        "pbx_security_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(160), nullable=False, unique=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("ext", sa.String(10), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("detail", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ack_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ack_by", sa.String(255), nullable=True),
    )
    op.create_index("ix_pbx_security_events_kind", "pbx_security_events", ["kind"])
    op.create_index("ix_pbx_security_events_ext", "pbx_security_events", ["ext"])
    op.create_index("ix_pbx_security_events_created_at", "pbx_security_events", ["created_at"])
    op.create_table(
        "pbx_reg_seen",
        sa.Column("ext", sa.String(10), primary_key=True),
        sa.Column("ip", sa.String(64), primary_key=True),
        sa.Column("agent", sa.String(64), primary_key=True),
        sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("pbx_reg_seen")
    op.drop_table("pbx_security_events")
    op.drop_column("pbx_settings", "security")
