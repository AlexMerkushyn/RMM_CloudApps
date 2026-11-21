"""«קריאות שירות» stage 2e: svc_transfers (hand-over with acceptance), svc_views (saved queue views), svc_settings.transfer_accept_min

Revision ID: t0w2y4a6c8e0
Revises: s9v1x3z5b7d9
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t0w2y4a6c8e0"
down_revision = "s9v1x3z5b7d9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("transfer_accept_min", sa.Integer(), server_default="30", nullable=False))
    op.create_table(
        "svc_transfers",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("from_id", sa.UUID(), nullable=True),
        sa.Column("to_id", sa.UUID(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("checked", sa.Text(), nullable=True),
        sa.Column("next_step", sa.Text(), nullable=True),
        sa.Column("customer_due", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.String(length=12), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(length=255), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["from_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["to_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_transfers_ticket_id", "svc_transfers", ["ticket_id"])
    op.create_index("ix_svc_transfers_to_id", "svc_transfers", ["to_id"])
    op.create_index("ix_svc_transfers_state", "svc_transfers", ["state"])
    op.create_index("uq_svc_transfer_pending", "svc_transfers", ["ticket_id"], unique=True, postgresql_where=sa.text("state = 'pending'"))
    op.create_table(
        "svc_views",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("query", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("shared", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_views_user_id", "svc_views", ["user_id"])


def downgrade():
    op.drop_index("ix_svc_views_user_id", table_name="svc_views")
    op.drop_table("svc_views")
    op.drop_index("uq_svc_transfer_pending", table_name="svc_transfers")
    op.drop_index("ix_svc_transfers_state", table_name="svc_transfers")
    op.drop_index("ix_svc_transfers_to_id", table_name="svc_transfers")
    op.drop_index("ix_svc_transfers_ticket_id", table_name="svc_transfers")
    op.drop_table("svc_transfers")
    op.drop_column("svc_settings", "transfer_accept_min")
