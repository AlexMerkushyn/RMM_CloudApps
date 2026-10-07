"""Acronis billing: usage reports created in Acronis for past periods (owner's permission 2026-10-07);
acr_usage_history.sku

Revision ID: d7f9b1c3e5a7
Revises: c5e7a9b1d3f5
Create Date: 2026-10-07
"""
import sqlalchemy as sa
from alembic import op

revision = "d7f9b1c3e5a7"
down_revision = "c5e7a9b1d3f5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("acr_usage_history", sa.Column("sku", sa.String(40)))
    op.create_table(
        "acr_remote_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("connection_id", sa.Integer(), nullable=False, index=True),
        sa.Column("kind", sa.String(30), nullable=False, server_default="usage_summary"),
        sa.Column("period_start", sa.Date(), nullable=False), sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("report_id", sa.String(64)), sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("error", sa.Text()), sa.Column("import_id", sa.Integer()), sa.Column("rows", sa.Integer()),
        sa.Column("requested_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("connection_id", "kind", "period_start", "period_end", name="uq_acr_remote_report"),
    )


def downgrade():
    op.drop_table("acr_remote_reports")
    op.drop_column("acr_usage_history", "sku")
