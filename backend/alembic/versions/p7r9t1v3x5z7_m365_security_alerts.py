"""Microsoft 365: security events, Intune devices, daily snapshots, e-mail alert rules / log / sends (2026-10-09,
docs/m365/SECURITY.md). Two default alert rules are created (licence renewal in 30 days, admins without 2FA); they
send only after default recipients are set.

Revision ID: p7r9t1v3x5z7
Revises: o6q8s0u2w4y6
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "p7r9t1v3x5z7"
down_revision = "o6q8s0u2w4y6"
branch_labels = None
depends_on = None


def _t(n, **kw):
    return sa.Column(n, sa.DateTime(timezone=True), **kw)


def _tenant(nullable=False, ondelete="CASCADE"):
    return sa.Column("tenant_ref", sa.Integer, sa.ForeignKey("m365_tenants.id", ondelete=ondelete), nullable=nullable, index=not nullable)


def upgrade() -> None:
    op.create_table("m365_events",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), _tenant(),
                    sa.Column("key", sa.String(255), nullable=False), sa.Column("kind", sa.String(40), nullable=False, index=True),
                    sa.Column("severity", sa.String(10), nullable=False), sa.Column("title", sa.Text, nullable=False),
                    sa.Column("user_upn", sa.String(255)), sa.Column("details", JSONB, nullable=False, server_default="{}"),
                    _t("occurred_at", index=True), _t("first_seen", server_default=sa.func.now(), nullable=False),
                    _t("last_seen", server_default=sa.func.now(), nullable=False),
                    sa.UniqueConstraint("tenant_ref", "key", name="uq_m365_event"))
    op.create_table("m365_devices",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), _tenant(),
                    sa.Column("device_id", sa.String(64), nullable=False), sa.Column("name", sa.String(255)), sa.Column("os", sa.String(60)),
                    sa.Column("os_version", sa.String(60)), sa.Column("compliance", sa.String(30)), sa.Column("owner_upn", sa.String(255)),
                    sa.Column("owner_type", sa.String(20)), sa.Column("model", sa.String(120)), sa.Column("manufacturer", sa.String(120)),
                    sa.Column("serial", sa.String(120)), sa.Column("encrypted", sa.Boolean), sa.Column("jailbroken", sa.String(20)),
                    _t("last_sync"), _t("enrolled"), sa.UniqueConstraint("tenant_ref", "device_id", name="uq_m365_device"))
    op.create_table("m365_daily",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), _tenant(),
                    _t("day", nullable=False), sa.Column("metrics", JSONB, nullable=False, server_default="{}"),
                    sa.UniqueConstraint("tenant_ref", "day", name="uq_m365_daily"))
    op.create_table("m365_alert_rules",
                    sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String(200), nullable=False),
                    sa.Column("kind", sa.String(40), nullable=False), sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
                    sa.Column("params", JSONB, nullable=False, server_default="{}"), sa.Column("tenants", JSONB),
                    sa.Column("recipients", sa.Text), sa.Column("repeat_days", sa.Integer), sa.Column("created_by", sa.String(255)),
                    _t("created_at", server_default=sa.func.now()), _t("updated_at", server_default=sa.func.now()))
    op.create_table("m365_alert_log",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("rule_id", sa.Integer, sa.ForeignKey("m365_alert_rules.id", ondelete="CASCADE"), nullable=False, index=True),
                    _tenant(nullable=True), sa.Column("item_key", sa.String(255), nullable=False),
                    _t("first_sent_at", server_default=sa.func.now(), nullable=False), _t("last_sent_at", server_default=sa.func.now(), nullable=False),
                    sa.Column("times", sa.Integer, nullable=False, server_default="1"),
                    sa.UniqueConstraint("rule_id", "tenant_ref", "item_key", name="uq_m365_alert_item"))
    op.create_table("m365_alert_sends",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("rule_id", sa.Integer, sa.ForeignKey("m365_alert_rules.id", ondelete="SET NULL"), index=True),
                    _tenant(nullable=True, ondelete="SET NULL"), sa.Column("company", sa.String(255)), sa.Column("rule_name", sa.String(200)),
                    sa.Column("subject", sa.Text), sa.Column("recipients", sa.Text), sa.Column("items", JSONB, nullable=False, server_default="[]"),
                    sa.Column("status", sa.String(10), nullable=False), sa.Column("error", sa.Text),
                    _t("sent_at", server_default=sa.func.now(), nullable=False, index=True))
    rules = sa.table("m365_alert_rules", sa.column("name", sa.String), sa.column("kind", sa.String), sa.column("params", JSONB),
                     sa.column("created_by", sa.String))
    op.bulk_insert(rules, [
        {"name": "מנוי מתחדש / מסתיים בעוד 30 יום", "kind": "license_expiring", "params": {"days": 30, "include_trial": True}, "created_by": "system"},
        {"name": "מנוי בתקופת חסד או מושעה", "kind": "license_grace", "params": {}, "created_by": "system"},
        {"name": "מנהל בלי 2FA", "kind": "admin_no_mfa", "params": {}, "created_by": "system"},
        {"name": "כניסות חשודות", "kind": "suspicious_signins", "params": {"min_severity": "medium"}, "created_by": "system"},
        {"name": "התראות אבטחה של Microsoft Defender", "kind": "defender_alerts", "params": {"min_severity": "medium"}, "created_by": "system"},
        {"name": "העברת דואר לכתובת חיצונית", "kind": "mail_forwarding", "params": {}, "created_by": "system"},
        {"name": "החיבור ל-Microsoft 365 נכשל", "kind": "sync_problem", "params": {}, "created_by": "system"},
    ])


def downgrade() -> None:
    for t in ("m365_alert_sends", "m365_alert_log", "m365_alert_rules", "m365_daily", "m365_devices", "m365_events"):
        op.drop_table(t)
