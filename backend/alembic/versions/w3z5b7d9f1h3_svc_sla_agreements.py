"""«קריאות שירות» stage 3a: SLA — plans, agreements (with versions), pauses, marks; svc_settings.sla; the ticket's SLA columns

Revision ID: w3z5b7d9f1h3
Revises: v2y4a6c8e0g2
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "w3z5b7d9f1h3"
down_revision = "v2y4a6c8e0g2"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade():
    op.add_column("svc_settings", sa.Column("sla", JSONB, server_default="{}", nullable=False))
    op.add_column("svc_tickets", sa.Column("sla", JSONB, nullable=True))
    op.add_column("svc_tickets", sa.Column("sla_status", JSONB, nullable=True))
    op.add_column("svc_tickets", sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("svc_tickets", sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_svc_tickets_sla_due_at", "svc_tickets", ["sla_due_at"])
    op.create_table(
        "svc_plans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("terms", JSONB, server_default="{}", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "svc_agreements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("vip", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("terms", JSONB, server_default="{}", nullable=False),
        sa.Column("escalation", JSONB, server_default="[]", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["svc_plans.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_agreements_company_id", "svc_agreements", ["company_id"])
    op.create_table(
        "svc_agreement_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("agreement_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("by", sa.String(length=255), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["agreement_id"], ["svc_agreements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agreement_id", "version", name="uq_svc_agreement_version"),
    )
    op.create_index("ix_svc_agreement_versions_agreement_id", "svc_agreement_versions", ["agreement_id"])
    op.create_table(
        "svc_sla_pauses",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_sla_pauses_ticket_id", "svc_sla_pauses", ["ticket_id"])
    op.create_table(
        "svc_sla_marks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("target", sa.String(length=16), nullable=False),
        sa.Column("pct", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data", JSONB, server_default="{}", nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("explained_by", sa.String(length=255), nullable=True),
        sa.Column("explained_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id", "target", "pct", name="uq_svc_sla_mark"),
    )
    op.create_index("ix_svc_sla_marks_ticket_id", "svc_sla_marks", ["ticket_id"])


def downgrade():
    op.drop_index("ix_svc_sla_marks_ticket_id", table_name="svc_sla_marks")
    op.drop_table("svc_sla_marks")
    op.drop_index("ix_svc_sla_pauses_ticket_id", table_name="svc_sla_pauses")
    op.drop_table("svc_sla_pauses")
    op.drop_index("ix_svc_agreement_versions_agreement_id", table_name="svc_agreement_versions")
    op.drop_table("svc_agreement_versions")
    op.drop_index("ix_svc_agreements_company_id", table_name="svc_agreements")
    op.drop_table("svc_agreements")
    op.drop_table("svc_plans")
    op.drop_index("ix_svc_tickets_sla_due_at", table_name="svc_tickets")
    for c in ("first_response_at", "sla_due_at", "sla_status", "sla"):
        op.drop_column("svc_tickets", c)
    op.drop_column("svc_settings", "sla")
