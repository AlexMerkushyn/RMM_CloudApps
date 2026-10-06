"""Acronis billing (docs/acronis/BILLING.md): usage history per day, imports of Acronis usage CSVs / invoices,
SKUs, invoice lines, saved usage-report views, storage locations; acr_usages.infra_id

Revision ID: b4d6f8a0c2e4
Revises: a3c5e7f9b1d3
Create Date: 2026-10-06
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b4d6f8a0c2e4"
down_revision = "a3c5e7f9b1d3"
branch_labels = None
depends_on = None
TZ = sa.DateTime(timezone=True)


def upgrade():
    op.add_column("acr_usages", sa.Column("infra_id", sa.String(64)))
    op.create_table(
        "acr_usage_history",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("day", sa.Date(), nullable=False, index=True),
        sa.Column("source", sa.String(10), nullable=False), sa.Column("source_key", sa.String(120), nullable=False),
        sa.Column("tenant_uuid", sa.String(64), index=True), sa.Column("tenant_path", sa.String(500), nullable=False),
        sa.Column("tenant_name", sa.String(255), nullable=False), sa.Column("tenant_kind", sa.String(20)), sa.Column("partner", sa.String(255)),
        sa.Column("service", sa.String(120)), sa.Column("edition", sa.String(80), nullable=False, server_default=""),
        sa.Column("metric", sa.String(300), nullable=False), sa.Column("location", sa.String(255)), sa.Column("unit", sa.String(20)),
        sa.Column("value", sa.Float(), nullable=False, server_default="0"),
        sa.UniqueConstraint("day", "source_key", "tenant_path", "metric", "edition", name="uq_acr_usage_history"),
    )
    op.create_table(
        "acr_billing_imports",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False), sa.Column("account", sa.String(255)), sa.Column("period_day", sa.Date()),
        sa.Column("rows", sa.Integer(), nullable=False, server_default="0"), sa.Column("uploaded_by", sa.String(255)),
        sa.Column("uploaded_at", TZ, server_default=sa.func.now()),
    )
    op.create_table(
        "acr_skus",
        sa.Column("sku", sa.String(40), primary_key=True), sa.Column("description", sa.String(300), nullable=False),
        sa.Column("unit_type", sa.String(80)), sa.Column("price", sa.Float()), sa.Column("dc", sa.String(40)),
        sa.Column("last_invoice", sa.Date()), sa.Column("lines", sa.Integer(), nullable=False, server_default="0"), sa.Column("note", sa.Text()),
    )
    op.create_table(
        "acr_invoice_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("import_id", sa.Integer(), sa.ForeignKey("acr_billing_imports.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("invoice_date", sa.Date(), index=True), sa.Column("account", sa.String(40)), sa.Column("customer", sa.String(255), nullable=False, index=True),
        sa.Column("sku", sa.String(40), index=True), sa.Column("description", sa.String(300)),
        sa.Column("quantity", sa.Float(), nullable=False, server_default="0"), sa.Column("total", sa.Float(), nullable=False, server_default="0"),
        sa.Column("unit_type", sa.String(80)), sa.Column("price", sa.Float()), sa.Column("start", sa.Date()), sa.Column("end", sa.Date()),
        sa.Column("dc", sa.String(40)),
    )
    op.create_table(
        "acr_usage_views",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default="{}"), sa.Column("created_by", sa.String(255)),
        sa.Column("updated_at", TZ, server_default=sa.func.now()),
    )
    op.create_table(
        "acr_infra",
        sa.Column("id", sa.String(64), primary_key=True), sa.Column("name", sa.String(255), nullable=False),
        sa.Column("capabilities", postgresql.JSONB(), nullable=False, server_default="[]"),
    )


def downgrade():
    for t in ("acr_infra", "acr_usage_views", "acr_invoice_lines", "acr_skus", "acr_billing_imports", "acr_usage_history"):
        op.drop_table(t)
    op.drop_column("acr_usages", "infra_id")
