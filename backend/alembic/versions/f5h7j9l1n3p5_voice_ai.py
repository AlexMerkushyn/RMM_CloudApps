"""«עוזר קולי»: the AI that answers instead of Shidurit — settings, calls, recordings (docs/asterisc/VOICE_AI.md) — 2026-11-14.

Revision ID: f5h7j9l1n3p5
Revises: e4g6i8k0m2o4
Create Date: 2026-11-14
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "f5h7j9l1n3p5"
down_revision = "e4g6i8k0m2o4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_ai_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("mode", sa.String(1), nullable=False, server_default="D"),
        sa.Column("config", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("secrets_enc", sa.LargeBinary, nullable=True),
        sa.Column("token_hash", sa.String(64), nullable=True),
        sa.Column("token_hint", sa.String(8), nullable=True),
        sa.Column("token_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("allowed_ips", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255), nullable=True),
    )
    op.create_table(
        "voice_ai_calls",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("call_uuid", sa.String(36), nullable=False, unique=True),
        sa.Column("linkedid", sa.String(64), nullable=True, index=True),
        sa.Column("source", sa.String(4), nullable=False, server_default="pbx"),
        sa.Column("caller", sa.String(40), nullable=True),
        sa.Column("number_key", sa.String(12), nullable=True, index=True),
        sa.Column("context", sa.String(10), nullable=False, server_default="day"),
        sa.Column("mode", sa.String(1), nullable=False, server_default="D"),
        sa.Column("status", sa.String(10), nullable=False, server_default="routed", index=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), index=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_s", sa.Integer, nullable=True),
        sa.Column("company_id", pg.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("employee_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("match", sa.String(10), nullable=False, server_default="none"),
        sa.Column("known", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("contact", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("fields", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("transcript", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("events", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("metrics", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("urgent", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("ack_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ack_by", sa.String(255), nullable=True),
        sa.Column("ticket_status", sa.String(10), nullable=False, server_default="pending", index=True),
        sa.Column("ticket_no", sa.String(30), nullable=True),
        sa.Column("ticket_error", sa.Text, nullable=True),
        sa.Column("ticket_attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("confirm_status", sa.String(10), nullable=True),
        sa.Column("alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fallback_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "voice_ai_audio",
        sa.Column("call_id", pg.UUID(as_uuid=True), sa.ForeignKey("voice_ai_calls.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("wav", sa.LargeBinary, nullable=False),
        sa.Column("seconds", sa.Float, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("voice_ai_audio")
    op.drop_table("voice_ai_calls")
    op.drop_table("voice_ai_settings")
