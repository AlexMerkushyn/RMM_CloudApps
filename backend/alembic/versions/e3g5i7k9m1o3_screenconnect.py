"""ScreenConnect (read-only): settings, the computers, group → company links, the request log — 2026-10-17.

Revision ID: e3g5i7k9m1o3
Revises: d2f4h6j8l0n2
Create Date: 2026-10-17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "e3g5i7k9m1o3"
down_revision = "d2f4h6j8l0n2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sc_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("base_url", sa.String(255)),
        sa.Column("connect_ip", sa.String(64)),
        sa.Column("secret_enc", sa.LargeBinary),
        sa.Column("verify_tls", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("host_group", sa.String(120)),
        sa.Column("full_minutes", sa.Integer, nullable=False, server_default="60"),
        sa.Column("delta_minutes", sa.Integer, nullable=False, server_default="5"),
        sa.Column("last_check_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_ok", sa.Boolean),
        sa.Column("last_error", sa.Text),
        sa.Column("last_full_at", sa.DateTime(timezone=True)),
        sa.Column("last_delta_at", sa.DateTime(timezone=True)),
        sa.Column("last_sync", JSONB, nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "sc_machines",
        sa.Column("session_id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255)),
        sa.Column("group_raw", sa.String(255)),
        sa.Column("group_key", sa.String(255), nullable=False, server_default=""),
        sa.Column("props", JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.String(10), nullable=False, server_default="never"),
        sa.Column("machine_name", sa.String(255)),
        sa.Column("domain", sa.String(255)),
        sa.Column("user_name", sa.String(255)),
        sa.Column("os_name", sa.String(255)),
        sa.Column("os_version", sa.String(64)),
        sa.Column("is_server", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("manufacturer", sa.String(255)),
        sa.Column("model", sa.String(255)),
        sa.Column("serial", sa.String(255)),
        sa.Column("cpu", sa.String(255)),
        sa.Column("cpu_cores", sa.Integer),
        sa.Column("ram_mb", sa.Integer),
        sa.Column("private_ip", sa.String(64)),
        sa.Column("public_ip", sa.String(64)),
        sa.Column("mac", sa.String(64)),
        sa.Column("client_version", sa.String(32)),
        sa.Column("last_connected_at", sa.DateTime(timezone=True)),
        sa.Column("last_disconnected_at", sa.DateTime(timezone=True)),
        sa.Column("online_since", sa.DateTime(timezone=True)),
        sa.Column("last_boot_at", sa.DateTime(timezone=True)),
        sa.Column("last_activity_at", sa.DateTime(timezone=True)),
        sa.Column("last_event_at", sa.DateTime(timezone=True)),
        sa.Column("created_in_sc_at", sa.DateTime(timezone=True)),
        sa.Column("data", JSONB, nullable=False, server_default="{}"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("synced_at", sa.DateTime(timezone=True)),
        sa.Column("missing_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
    )
    for col in ("group_key", "status", "machine_name", "serial", "removed_at"):
        op.create_index(f"ix_sc_machines_{col}", "sc_machines", [col])
    op.create_table(
        "sc_group_links",
        sa.Column("group_key", sa.String(255), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("linked_by", sa.String(255)),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_sc_group_links_company_id", "sc_group_links", ["company_id"])
    op.create_table(
        "sc_requests",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("method", sa.String(64), nullable=False),
        sa.Column("status", sa.Integer),
        sa.Column("duration_ms", sa.Integer),
        sa.Column("items", sa.Integer),
        sa.Column("size", sa.Integer),
        sa.Column("error", sa.Text),
        sa.Column("source", sa.String(40)),
        sa.Column("user_name", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_sc_requests_created_at", "sc_requests", ["created_at"])


def downgrade() -> None:
    op.drop_table("sc_requests")
    op.drop_table("sc_group_links")
    op.drop_table("sc_machines")
    op.drop_table("sc_settings")
