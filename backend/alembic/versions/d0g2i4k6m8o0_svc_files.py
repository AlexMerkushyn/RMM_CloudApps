"""«קריאות שירות» stage 5b-1: files kept by the portal (svc_files) — internal ticket files, quote PDF / approval, signed agreements

Revision ID: d0g2i4k6m8o0
Revises: c9f1h3j5l7n9
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d0g2i4k6m8o0"
down_revision = "c9f1h3j5l7n9"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_files",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), sa.ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=True),
        sa.Column("quote_id", sa.BigInteger(), sa.ForeignKey("svc_quotes.id", ondelete="CASCADE"), nullable=True),
        sa.Column("agreement_id", sa.Integer(), sa.ForeignKey("svc_agreements.id", ondelete="CASCADE"), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("stored", sa.String(length=64), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("mime", sa.String(length=100), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stored"),
    )
    for col in ("kind", "ticket_id", "quote_id", "agreement_id"):
        op.create_index(f"ix_svc_files_{col}", "svc_files", [col])


def downgrade():
    for col in ("kind", "ticket_id", "quote_id", "agreement_id"):
        op.drop_index(f"ix_svc_files_{col}", table_name="svc_files")
    op.drop_table("svc_files")
