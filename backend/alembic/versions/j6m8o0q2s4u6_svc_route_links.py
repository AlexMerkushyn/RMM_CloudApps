"""«קריאות שירות» (owner 2026-11-23): the quote's PDF read from Priority (svc_quotes.pdf_*) and the lab job made by an approved quote
(svc_lab_jobs.quote_id). The new steps («בוטלה» of a visit / quote, «יצא מהמעבדה» of a lab job) are plain strings — no change.

Revision ID: j6m8o0q2s4u6
Revises: i5l7n9p1r3t5
Create Date: 2026-11-23
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "j6m8o0q2s4u6"
down_revision = "i5l7n9p1r3t5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_quotes", sa.Column("pdf_state", sa.String(12), nullable=True))
    op.add_column("svc_quotes", sa.Column("pdf_error", sa.String(300), nullable=True))
    op.add_column("svc_quotes", sa.Column("pdf_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("svc_quotes", sa.Column("pdf_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("svc_lab_jobs", sa.Column("quote_id", sa.BigInteger(), sa.ForeignKey("svc_quotes.id", ondelete="SET NULL"), nullable=True))


def downgrade():
    op.drop_column("svc_lab_jobs", "quote_id")
    for c in ("pdf_at", "pdf_by", "pdf_error", "pdf_state"):
        op.drop_column("svc_quotes", c)
