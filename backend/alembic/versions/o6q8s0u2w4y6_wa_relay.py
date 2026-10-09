"""«בוט טכנאים» — WhatsApp relay between customers and technicians (2026-10-09, docs/WA_RELAY.md):
settings, technicians (portal users with their personal number), sessions (channels), inbound, files, events.
Permissions wa_relay.journal / wa_relay.settings start at none (Creator has everything).

Revision ID: o6q8s0u2w4y6
Revises: n5p7r9t1v3x5
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "o6q8s0u2w4y6"
down_revision = "n5p7r9t1v3x5"
branch_labels = None
depends_on = None


def _ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def upgrade() -> None:
    op.create_table(
        "wr_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("provider", sa.String(20), nullable=False, server_default="simulator"),
        sa.Column("webhook_token", sa.String(64)),
        sa.Column("meta_phone_number_id", sa.String(64)),
        sa.Column("meta_waba_id", sa.String(64)),
        sa.Column("meta_access_token_enc", sa.LargeBinary),
        sa.Column("meta_app_secret_enc", sa.LargeBinary),
        sa.Column("meta_verify_token", sa.String(128)),
        sa.Column("meta_api_version", sa.String(10)),
        sa.Column("meta_reuse_ticket_bot", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("display_phone", sa.String(32)),
        sa.Column("bot_name", sa.String(120)),
        sa.Column("flow", JSONB, nullable=False, server_default="{}"),
        sa.Column("alert_emails", sa.Text),
        _ts("updated_at", server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "wr_technicians",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("display_name", sa.String(60), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False, unique=True),
        sa.Column("active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("available", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("order", sa.Integer, nullable=False, server_default="0"),
        _ts("last_inbound_at"),
        _ts("created_at", server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "wr_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(12), nullable=False, unique=True, index=True),
        sa.Column("client_phone", sa.String(32), nullable=False, index=True),
        sa.Column("client_name", sa.String(255)),
        sa.Column("simulated", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("service", sa.String(40)),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("technician_id", UUID(as_uuid=True), sa.ForeignKey("wr_technicians.id", ondelete="SET NULL"), index=True),
        sa.Column("tech_name", sa.String(60)),
        sa.Column("tech_address", sa.String(32), index=True),
        sa.Column("offered", JSONB),
        sa.Column("page", sa.Integer, nullable=False, server_default="0"),
        sa.Column("photos", sa.Integer, nullable=False, server_default="0"),
        sa.Column("texts", JSONB, nullable=False, server_default="[]"),
        sa.Column("forwarded", sa.Integer, nullable=False, server_default="0"),
        sa.Column("close_reason", sa.String(40)),
        _ts("started_at", server_default=sa.func.now(), nullable=False),
        _ts("last_client_at"), _ts("last_tech_at"),
        _ts("last_activity_at", server_default=sa.func.now(), nullable=False, index=True),
        _ts("consent_asked_at"), _ts("consent_reminded_at"), _ts("opened_at"), _ts("close_asked_at"), _ts("nudge_due_at"), _ts("closed_at"),
    )
    op.create_table(
        "wr_inbound",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("message_id", sa.String(255), nullable=False, unique=True),
        sa.Column("phone", sa.String(32), nullable=False, index=True),
        sa.Column("profile_name", sa.String(255)),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("text", sa.Text),
        sa.Column("media", JSONB),
        sa.Column("raw", JSONB),
        _ts("received_at", server_default=sa.func.now(), nullable=False),
        _ts("processed_at", index=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("wr_sessions.id", ondelete="SET NULL")),
        sa.Column("error", sa.Text),
    )
    op.create_table(
        "wr_files",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("wr_sessions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(100)),
        sa.Column("size", sa.Integer),
        sa.Column("caption", sa.Text),
        sa.Column("data", sa.LargeBinary),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text),
        _ts("created_at", server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "wr_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("wr_sessions.id", ondelete="CASCADE"), index=True),
        sa.Column("phone", sa.String(32), index=True),
        sa.Column("party", sa.String(10)),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("text", sa.Text),
        sa.Column("details", JSONB),
        sa.Column("ok", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("provider_message_id", sa.String(255), index=True),
        sa.Column("delivery", sa.String(20)),
        _ts("created_at", server_default=sa.func.now(), nullable=False, index=True),
    )


def downgrade() -> None:
    for t in ("wr_events", "wr_files", "wr_inbound", "wr_sessions", "wr_technicians", "wr_settings"):
        op.drop_table(t)
