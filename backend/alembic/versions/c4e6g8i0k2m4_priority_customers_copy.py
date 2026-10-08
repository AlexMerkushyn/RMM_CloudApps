"""Our copy of the Priority customers (fewer paid API calls): priority_customers

Revision ID: c4e6g8i0k2m4
Revises: b2d4f6h8j0l2
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c4e6g8i0k2m4"
down_revision = "b2d4f6h8j0l2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "priority_customers",
        sa.Column("custname", sa.String(40), primary_key=True),
        sa.Column("custdes", sa.String(255), nullable=False, server_default=""),
        sa.Column("statdes", sa.String(60)),
        sa.Column("inactive", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mcustname", sa.String(40), index=True),
        sa.Column("data", JSONB(), nullable=False, server_default="{}"),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("priority_customers")
