"""Firewalls of the customers — FortiGate push (2026-10-10, docs/FIREWALL.md): sources (tokens), devices, configuration
backups (encrypted), events, pushes. Permissions firewall.* / portfolio.firewall start at none (Creator has all).

Revision ID: q8s0u2w4y6a8
Revises: p7r9t1v3x5z7
Create Date: 2026-10-10
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "q8s0u2w4y6a8"
down_revision = "p7r9t1v3x5z7"
branch_labels = None
depends_on = None


def _t(n, **kw):
    return sa.Column(n, sa.DateTime(timezone=True), **kw)


def upgrade() -> None:
    op.create_table("fw_sources",
                    sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
                    sa.Column("token_hash", sa.String(64), unique=True, index=True), sa.Column("token_hint", sa.String(16)),
                    _t("token_created_at"), sa.Column("token_created_by", sa.String(255)),
                    sa.Column("options", JSONB, nullable=False, server_default="{}"), _t("last_push_at"), sa.Column("last_ip", sa.String(64)))
    op.create_table("fw_devices",
                    sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("serial", sa.String(64), nullable=False, unique=True), sa.Column("hostname", sa.String(255)),
                    sa.Column("model", sa.String(120)), sa.Column("version", sa.String(40)), sa.Column("build", sa.String(20)),
                    sa.Column("release", sa.String(40)),
                    *[sa.Column(n, JSONB, nullable=False, server_default=d) for n, d in
                      (("ha", "{}"), ("perf", "{}"), ("licenses", "[]"), ("vpn", "[]"), ("interfaces", "[]"), ("checks", "[]"), ("info", "{}"))],
                    sa.Column("raw_status", sa.Text), _t("first_seen", server_default=sa.func.now(), nullable=False),
                    _t("last_status_at"), _t("last_config_at"), _t("last_event_at"), sa.Column("last_ip", sa.String(64)))
    op.create_table("fw_configs",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("device_id", sa.Integer, sa.ForeignKey("fw_devices.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("sha256", sa.String(64), nullable=False), sa.Column("size", sa.Integer, nullable=False),
                    sa.Column("header", sa.String(255)), sa.Column("data_enc", sa.LargeBinary, nullable=False),
                    _t("received_at", server_default=sa.func.now(), nullable=False, index=True),
                    _t("last_seen_at", server_default=sa.func.now(), nullable=False), sa.Column("trigger", sa.String(20)))
    op.create_table("fw_events",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("device_id", sa.Integer, sa.ForeignKey("fw_devices.id", ondelete="SET NULL"), index=True),
                    sa.Column("kind", sa.String(40), nullable=False), sa.Column("title", sa.Text),
                    sa.Column("details", JSONB, nullable=False, server_default="{}"),
                    _t("received_at", server_default=sa.func.now(), nullable=False, index=True))
    op.create_table("fw_pushes",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), index=True),
                    sa.Column("device_id", sa.Integer, sa.ForeignKey("fw_devices.id", ondelete="SET NULL")),
                    sa.Column("kind", sa.String(20), nullable=False), sa.Column("size", sa.Integer, nullable=False, server_default="0"),
                    sa.Column("ip", sa.String(64)), sa.Column("ok", sa.Boolean, nullable=False, server_default="true"),
                    sa.Column("result", sa.Text), sa.Column("preview", sa.Text),
                    _t("received_at", server_default=sa.func.now(), nullable=False, index=True))


def downgrade() -> None:
    for t in ("fw_pushes", "fw_events", "fw_configs", "fw_devices", "fw_sources"):
        op.drop_table(t)
