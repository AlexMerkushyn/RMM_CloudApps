"""Telephony (PBX provisioning): pbx_settings and users.pbx_extension — 2026-11-08.

Revision ID: r5t7v9x1z3b5
Revises: q4s6u8w0y2a4
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "r5t7v9x1z3b5"
down_revision = "q4s6u8w0y2a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pbx_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("simulate", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("host", sa.String(255)),
        sa.Column("ssh_port", sa.Integer, nullable=False, server_default="22"),
        sa.Column("ssh_user", sa.String(64), nullable=False, server_default="portalprov"),
        sa.Column("host_key", sa.Text),
        sa.Column("private_key_enc", sa.LargeBinary),
        sa.Column("public_key", sa.Text),
        sa.Column("key_created_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_ok", sa.Boolean),
        sa.Column("last_error", sa.Text),
        sa.Column("last_status", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.add_column("users", sa.Column("pbx_extension", sa.String(10), nullable=True))
    op.create_unique_constraint("uq_users_pbx_extension", "users", ["pbx_extension"])


def downgrade() -> None:
    op.drop_constraint("uq_users_pbx_extension", "users", type_="unique")
    op.drop_column("users", "pbx_extension")
    op.drop_table("pbx_settings")
