"""«קריאות שירות» stage 2g: svc_rule_hits («יומן כללים»), svc_settings.auto_rules

Revision ID: v2y4a6c8e0g2
Revises: u1x3z5b7d9f1
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v2y4a6c8e0g2"
down_revision = "u1x3z5b7d9f1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("auto_rules", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False))
    op.create_table(
        "svc_rule_hits",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("rule", sa.String(length=24), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("fp", sa.String(length=64), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rule", "ticket_id", "fp", name="uq_svc_rule_hit"),
    )
    op.create_index("ix_svc_rule_hits_rule", "svc_rule_hits", ["rule"])
    op.create_index("ix_svc_rule_hits_ticket_id", "svc_rule_hits", ["ticket_id"])
    op.create_index("ix_svc_rule_hits_at", "svc_rule_hits", ["at"])


def downgrade():
    op.drop_index("ix_svc_rule_hits_at", table_name="svc_rule_hits")
    op.drop_index("ix_svc_rule_hits_ticket_id", table_name="svc_rule_hits")
    op.drop_index("ix_svc_rule_hits_rule", table_name="svc_rule_hits")
    op.drop_table("svc_rule_hits")
    op.drop_column("svc_settings", "auto_rules")
