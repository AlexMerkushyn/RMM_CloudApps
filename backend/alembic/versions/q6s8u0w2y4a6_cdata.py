"""C-Data — the Microsoft CSP marketplace (owner 2026-10-22, docs/cdata/): settings, customers, links, subscriptions,
invoices, catalog, cache, operations, requests, alert log; m365_subscriptions.commerce_id (Graph commerceSubscriptionId,
the id C-Data calls OcpSubscriptionId — the exact licence reconcile); the permissions cdata.* and portfolio.licenses.

Revision ID: q6s8u0w2y4a6
Revises: p5r7t9v1x3z5
Create Date: 2026-10-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "q6s8u0w2y4a6"
down_revision = "p5r7t9v1x3z5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ts = lambda n, **k: sa.Column(n, sa.DateTime(timezone=True), **k)  # noqa: E731
    op.create_table(
        "cdata_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("base_url", sa.String(255)), sa.Column("username", sa.String(255)), sa.Column("password_enc", sa.LargeBinary),
        sa.Column("sync_enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("writes_enabled", sa.Boolean, nullable=False, server_default="false"),
        ts("writes_changed_at"), sa.Column("writes_changed_by", sa.String(255)),
        sa.Column("options", JSONB, nullable=False, server_default="{}"),
        sa.Column("reseller_id", sa.BigInteger), sa.Column("reseller_name", sa.String(255)),
        ts("last_check_at"), sa.Column("last_check_ok", sa.Boolean), sa.Column("last_error", sa.Text),
        sa.Column("last_sync", JSONB, nullable=False, server_default="{}"),
        ts("updated_at", server_default=sa.func.now()), sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "cdata_customers",
        sa.Column("account_id", sa.BigInteger, primary_key=True), sa.Column("name", sa.String(255), nullable=False, server_default=""),
        sa.Column("vat_id", sa.String(64), index=True), sa.Column("numeric_id", sa.String(64)),
        sa.Column("domains", JSONB, nullable=False, server_default="[]"), sa.Column("tenant_id", sa.String(64), index=True),
        sa.Column("state", sa.String(20)), sa.Column("email", sa.String(255)), sa.Column("city", sa.String(120)), sa.Column("currency", sa.String(8)),
        sa.Column("credit", JSONB, nullable=False, server_default="{}"), sa.Column("data", JSONB, nullable=False, server_default="{}"),
        ts("synced_at"), ts("removed_at"),
    )
    op.create_table(
        "cdata_links",
        sa.Column("account_id", sa.BigInteger, sa.ForeignKey("cdata_customers.account_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("linked_by", sa.String(255)), ts("linked_at", server_default=sa.func.now()),
    )
    op.create_table(
        "cdata_subscriptions",
        sa.Column("account_id", sa.BigInteger, primary_key=True), sa.Column("customer_id", sa.BigInteger, nullable=False, index=True),
        sa.Column("parent_id", sa.BigInteger), sa.Column("dependency_id", sa.BigInteger, index=True),
        sa.Column("service_name", sa.String(255), nullable=False, server_default=""), sa.Column("display_name", sa.String(255)),
        sa.Column("vendor", sa.String(120)), sa.Column("kind", sa.String(20), nullable=False, server_default="licence"),
        sa.Column("state", sa.String(20)), sa.Column("provisioning", sa.String(40)), sa.Column("error", sa.Text),
        sa.Column("quantity", sa.Integer), sa.Column("billing_type", sa.String(120)), sa.Column("offer_id", sa.String(120)),
        sa.Column("tenant_id", sa.String(64), index=True), sa.Column("ocp_id", sa.String(64), index=True),
        ts("billing_start"), ts("contract_end"), ts("price_protection_end"), ts("grace_end"), ts("full_refund_end"), ts("scheduled_termination"),
        sa.Column("end_action", sa.String(20)), sa.Column("commitment_months", sa.Integer), sa.Column("currency", sa.String(8)),
        sa.Column("unit_cost", sa.Numeric(14, 4)), sa.Column("unit_price", sa.Numeric(14, 4)), sa.Column("unit_msrp", sa.Numeric(14, 4)),
        sa.Column("data", JSONB, nullable=False, server_default="{}"), ts("synced_at"), ts("removed_at"),
    )
    op.create_table(
        "cdata_invoices",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("period", sa.String(7), nullable=False, index=True),
        sa.Column("kind", sa.String(10), nullable=False, server_default="closed"), sa.Column("customer_id", sa.BigInteger, nullable=False, index=True),
        sa.Column("customer_name", sa.String(255)), sa.Column("invoice_number", sa.String(64)), sa.Column("currency", sa.String(8)),
        sa.Column("cost", sa.Numeric(14, 2), nullable=False, server_default="0"), sa.Column("sales", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("lines", JSONB, nullable=False, server_default="[]"), ts("fetched_at", server_default=sa.func.now()),
        sa.UniqueConstraint("period", "kind", "customer_id", name="uq_cdata_invoice"),
    )
    op.create_table(
        "cdata_catalog",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("marketplace_id", sa.BigInteger, nullable=False, index=True),
        sa.Column("product_name", sa.String(255), nullable=False, index=True), sa.Column("display_name", sa.String(255)),
        sa.Column("vendor", sa.String(120)), sa.Column("status", sa.String(20)), sa.Column("charges", JSONB, nullable=False, server_default="[]"),
        ts("fetched_at", server_default=sa.func.now()),
    )
    op.create_table(
        "cdata_cache",
        sa.Column("key", sa.String(120), primary_key=True), sa.Column("value", JSONB, nullable=False, server_default="{}"),
        ts("fetched_at", server_default=sa.func.now()),
    )
    op.create_table(
        "cdata_operations",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("kind", sa.String(40), nullable=False), sa.Column("method", sa.String(60), nullable=False),
        sa.Column("target_id", sa.BigInteger, index=True), sa.Column("customer_id", sa.BigInteger, index=True),
        sa.Column("summary", sa.Text, nullable=False, server_default=""), sa.Column("reason", sa.Text),
        sa.Column("request", JSONB, nullable=False, server_default="{}"), sa.Column("response", JSONB), sa.Column("before", JSONB),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"), sa.Column("error", sa.Text),
        sa.Column("user_id", UUID(as_uuid=True)), sa.Column("user_name", sa.String(255)), sa.Column("ip", sa.String(64)),
        ts("created_at", server_default=sa.func.now(), index=True), ts("finished_at"),
    )
    op.create_table(
        "cdata_requests",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("method", sa.String(60), nullable=False),
        sa.Column("write", sa.Boolean, nullable=False, server_default="false"), sa.Column("status", sa.Integer), sa.Column("duration_ms", sa.Integer),
        sa.Column("size", sa.Integer), sa.Column("error", sa.Text), sa.Column("source", sa.String(30)), sa.Column("user_name", sa.String(255)),
        ts("created_at", server_default=sa.func.now(), index=True),
    )
    op.create_table(
        "cdata_alert_log",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("key", sa.String(255), nullable=False, unique=True),
        ts("sent_at", server_default=sa.func.now()),
    )
    op.add_column("m365_subscriptions", sa.Column("commerce_id", sa.String(64), nullable=True, index=True))


def downgrade() -> None:
    op.drop_column("m365_subscriptions", "commerce_id")
    for t in ("cdata_alert_log", "cdata_requests", "cdata_operations", "cdata_cache", "cdata_catalog", "cdata_invoices",
              "cdata_subscriptions", "cdata_links", "cdata_customers", "cdata_settings"):
        op.drop_table(t)
