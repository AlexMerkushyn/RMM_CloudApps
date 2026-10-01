"""WhatsApp → Priority tickets: wa_settings, wa_conversations, wa_inbound, wa_files, wa_events

Revision ID: e3f5a7b9c1d3
Revises: d8f0b2c4e6a8
Create Date: 2026-10-01
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e3f5a7b9c1d3"
down_revision = "d8f0b2c4e6a8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wa_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("provider", sa.String(20), nullable=False, server_default="simulator"),
        sa.Column("receive_mode", sa.String(20), nullable=False, server_default="webhook"),
        sa.Column("webhook_token", sa.String(64)),
        sa.Column("meta_phone_number_id", sa.String(64)),
        sa.Column("meta_waba_id", sa.String(64)),
        sa.Column("meta_access_token_enc", sa.LargeBinary()),
        sa.Column("meta_app_secret_enc", sa.LargeBinary()),
        sa.Column("meta_verify_token", sa.String(128)),
        sa.Column("meta_api_version", sa.String(10)),
        sa.Column("green_api_url", sa.String(255)),
        sa.Column("green_id_instance", sa.String(64)),
        sa.Column("green_api_token_enc", sa.LargeBinary()),
        sa.Column("display_phone", sa.String(32)),
        sa.Column("bot_name", sa.String(120)),
        sa.Column("signature", sa.Text()),
        sa.Column("signature_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("logo_name", sa.String(255)),
        sa.Column("logo_mime", sa.String(100)),
        sa.Column("logo_data", sa.LargeBinary()),
        sa.Column("priority_source", sa.String(10), nullable=False, server_default="m2p"),
        sa.Column("priority_base_url", sa.String(500)),
        sa.Column("priority_api_user", sa.String(255)),
        sa.Column("priority_api_pass_enc", sa.LargeBinary()),
        sa.Column("is_mock_mode", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("flow", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("alert_emails", sa.Text()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "wa_conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(12), nullable=False, unique=True, index=True),
        sa.Column("phone", sa.String(32), nullable=False, index=True),
        sa.Column("profile_name", sa.String(255)),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("contact", postgresql.JSONB()),
        sa.Column("candidates", postgresql.JSONB()),
        sa.Column("texts", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("files_accepted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_over_limit", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("open_count", sa.Integer()),
        sa.Column("ticket_no", sa.String(32), index=True),
        sa.Column("subject", sa.String(64)),
        sa.Column("create_attempted_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "wa_inbound",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("message_id", sa.String(255), nullable=False, unique=True),
        sa.Column("phone", sa.String(32), nullable=False, index=True),
        sa.Column("profile_name", sa.String(255)),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("media", postgresql.JSONB()),
        sa.Column("raw", postgresql.JSONB()),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), index=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("wa_conversations.id", ondelete="SET NULL")),
        sa.Column("error", sa.Text()),
    )
    op.create_table(
        "wa_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("wa_conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(100)),
        sa.Column("size", sa.Integer()),
        sa.Column("data", sa.LargeBinary()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "wa_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("wa_conversations.id", ondelete="CASCADE"), index=True),
        sa.Column("phone", sa.String(32), index=True),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("details", postgresql.JSONB()),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("provider_message_id", sa.String(255), index=True),
        sa.Column("delivery", sa.String(20)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
    )


def downgrade():
    for t in ("wa_events", "wa_files", "wa_inbound", "wa_conversations", "wa_settings"):
        op.drop_table(t)
