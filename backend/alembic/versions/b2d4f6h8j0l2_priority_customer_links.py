"""Company data ↔ Priority customers: priority_customer_links (values of the last run)

Revision ID: b2d4f6h8j0l2
Revises: a1c3e5g7i9k1
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "b2d4f6h8j0l2"
down_revision = "a1c3e5g7i9k1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "priority_customer_links",
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("custname", sa.String(40), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False, server_default="{}"),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)),
        sa.Column("last_status", sa.String(20)),
        sa.Column("last_error", sa.Text()),
    )


def downgrade():
    op.drop_table("priority_customer_links")
