"""«קריאות שירות» stage 5a-5: labels and an internal target date on tickets (svc_tickets.tags, svc_tickets.due_at)

Revision ID: c9f1h3j5l7n9
Revises: b8e0g2i4k6m8
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c9f1h3j5l7n9"
down_revision = "b8e0g2i4k6m8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_tickets", sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False))
    op.add_column("svc_tickets", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_svc_tickets_due_at", "svc_tickets", ["due_at"])


def downgrade():
    op.drop_index("ix_svc_tickets_due_at", table_name="svc_tickets")
    op.drop_column("svc_tickets", "due_at")
    op.drop_column("svc_tickets", "tags")
