"""Telephony stage 5: the monitor of desk phones (pbx_ext_state, pbx_settings.monitor / check_fails) — 2026-11-08.

Revision ID: u8w0y2a4c6e8
Revises: t7v9x1z3b5d7
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "u8w0y2a4c6e8"
down_revision = "t7v9x1z3b5d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pbx_settings", sa.Column("monitor", postgresql.JSONB, nullable=False, server_default="{}"))
    op.add_column("pbx_settings", sa.Column("check_fails", sa.Integer, nullable=False, server_default="0"))
    op.create_table(
        "pbx_ext_state",
        sa.Column("ext", sa.String(10), primary_key=True),
        sa.Column("registered", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("devices", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_registered_at", sa.DateTime(timezone=True)),
        sa.Column("unregistered_since", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("pbx_ext_state")
    op.drop_column("pbx_settings", "check_fails")
    op.drop_column("pbx_settings", "monitor")
