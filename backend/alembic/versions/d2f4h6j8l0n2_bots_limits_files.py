"""WhatsApp bots: messaging limits (typed / from Meta) and the sender of a technicians' bot file — 2026-10-17.

Revision ID: d2f4h6j8l0n2
Revises: c1e3g5i7k9m1
Create Date: 2026-10-17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d2f4h6j8l0n2"
down_revision = "c1e3g5i7k9m1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for t in ("wa_settings", "wr_settings"):
        op.add_column(t, sa.Column("limits", JSONB, nullable=False, server_default="{}"))
        op.add_column(t, sa.Column("meta_info", JSONB, nullable=False, server_default="{}"))
    op.add_column("wr_files", sa.Column("sender", sa.String(10)))


def downgrade() -> None:
    op.drop_column("wr_files", "sender")
    for t in ("wa_settings", "wr_settings"):
        op.drop_column(t, "meta_info")
        op.drop_column(t, "limits")
