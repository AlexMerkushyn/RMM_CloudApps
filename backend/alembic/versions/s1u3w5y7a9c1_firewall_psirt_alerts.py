"""Firewalls: Fortinet PSIRT advisories of FortiOS (firmware vulnerabilities) and e-mail alerts (2026-10-10).

Revision ID: s1u3w5y7a9c1
Revises: r9t1v3x5z7b9
Create Date: 2026-10-10
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "s1u3w5y7a9c1"
down_revision = "r9t1v3x5z7b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("fw_advisories",
                    sa.Column("id", sa.String(32), primary_key=True), sa.Column("title", sa.Text, nullable=False),
                    sa.Column("url", sa.String(255)), sa.Column("csaf_url", sa.String(500)),
                    sa.Column("published", sa.DateTime(timezone=True), index=True), sa.Column("cvss", sa.String(8)), sa.Column("severity", sa.String(10)),
                    sa.Column("cves", JSONB, nullable=False, server_default="[]"), sa.Column("affected", JSONB, nullable=False, server_default="[]"),
                    sa.Column("fixed", JSONB, nullable=False, server_default="{}"), sa.Column("exploited", sa.Boolean, nullable=False, server_default="false"),
                    sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table("fw_alert_log",
                    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
                    sa.Column("device_id", sa.Integer, sa.ForeignKey("fw_devices.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("kind", sa.String(30), nullable=False), sa.Column("item_key", sa.String(255), nullable=False),
                    sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.add_column("fw_settings", sa.Column("alerts", JSONB, nullable=False, server_default="{}"))
    op.add_column("fw_settings", sa.Column("psirt_at", sa.DateTime(timezone=True)))
    op.add_column("fw_settings", sa.Column("psirt_error", sa.Text))


def downgrade() -> None:
    for c in ("psirt_error", "psirt_at", "alerts"):
        op.drop_column("fw_settings", c)
    op.drop_table("fw_alert_log")
    op.drop_table("fw_advisories")
