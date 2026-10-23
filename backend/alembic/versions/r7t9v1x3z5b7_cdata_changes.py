"""C-Data change history (owner 2026-10-23, «улучши модуль»): what changed in the account between two reads, whether a
portal operation explains it — «outside» changes reach the bell and an e-mail (services/cdata/changes.py).

Revision ID: r7t9v1x3z5b7
Revises: q6s8u0w2y4a6
Create Date: 2026-10-23
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "r7t9v1x3z5b7"
down_revision = "q6s8u0w2y4a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cdata_changes",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
        sa.Column("entity", sa.String(20), nullable=False), sa.Column("account_id", sa.BigInteger, nullable=False, index=True),
        sa.Column("customer_id", sa.BigInteger, index=True), sa.Column("name", sa.String(255)), sa.Column("customer_name", sa.String(255)),
        sa.Column("event", sa.String(20), nullable=False), sa.Column("changes", JSONB, nullable=False, server_default="[]"),
        sa.Column("source", sa.String(20), nullable=False), sa.Column("operation_id", sa.Integer),
        sa.Column("detected_by", sa.String(20), nullable=False, server_default="sync"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)), sa.Column("reviewed_by", sa.String(255)), sa.Column("review_note", sa.Text),
    )
    op.create_index("ix_cdata_changes_source", "cdata_changes", ["source"])


def downgrade() -> None:
    op.drop_index("ix_cdata_changes_source", "cdata_changes")
    op.drop_table("cdata_changes")
