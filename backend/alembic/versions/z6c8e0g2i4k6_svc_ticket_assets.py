"""«קריאות שירות» stage 4b: customer devices tied to tickets (svc_ticket_assets)

Revision ID: z6c8e0g2i4k6
Revises: y5b7d9f1h3j5
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "z6c8e0g2i4k6"
down_revision = "y5b7d9f1h3j5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_ticket_assets",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("serial", sa.String(length=120), nullable=True),
        sa.Column("label", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id", "source", "key", name="uq_svc_ticket_asset"),
    )
    op.create_index("ix_svc_ticket_assets_ticket_id", "svc_ticket_assets", ["ticket_id"])
    op.create_index("ix_svc_ticket_assets_serial", "svc_ticket_assets", ["serial"])
    op.create_index("ix_svc_ticket_assets_source_key", "svc_ticket_assets", ["source", "key"])


def downgrade():
    op.drop_index("ix_svc_ticket_assets_source_key", table_name="svc_ticket_assets")
    op.drop_index("ix_svc_ticket_assets_serial", table_name="svc_ticket_assets")
    op.drop_index("ix_svc_ticket_assets_ticket_id", table_name="svc_ticket_assets")
    op.drop_table("svc_ticket_assets")
