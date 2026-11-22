"""«קריאות שירות»: the attachments of a ticket in Priority (svc_prio_files) — the list read with the body, the bytes on demand

Revision ID: g3j5l7n9p1r3
Revises: f2i4k6m8o0q2
Create Date: 2026-11-22
"""
import sqlalchemy as sa
from alembic import op

revision = "g3j5l7n9p1r3"
down_revision = "f2i4k6m8o0q2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_prio_files",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), sa.ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("num", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("suffix", sa.String(length=20), nullable=True),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("prio_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.String(length=12), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stored", sa.String(length=64), nullable=True),
        sa.Column("mime", sa.String(length=100), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id", "num", name="uq_svc_prio_file"),
        sa.UniqueConstraint("stored"),
    )
    op.create_index("ix_svc_prio_files_ticket_id", "svc_prio_files", ["ticket_id"])


def downgrade():
    op.drop_index("ix_svc_prio_files_ticket_id", table_name="svc_prio_files")
    op.drop_table("svc_prio_files")
