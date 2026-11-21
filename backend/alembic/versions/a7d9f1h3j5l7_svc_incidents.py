"""«קריאות שירות» stage 4d: «תקלה כללית» (svc_incidents, svc_incident_tickets, svc_incident_updates)

Revision ID: a7d9f1h3j5l7
Revises: z6c8e0g2i4k6
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a7d9f1h3j5l7"
down_revision = "z6c8e0g2i4k6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_incidents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=8), server_default="open", nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("closed_by", sa.String(length=255), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_incidents_state", "svc_incidents", ["state"])
    op.create_table(
        "svc_incident_tickets",
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("added_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["svc_incidents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["added_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("incident_id", "ticket_id"),
    )
    op.create_index("ix_svc_incident_tickets_ticket_id", "svc_incident_tickets", ["ticket_id"])
    op.create_table(
        "svc_incident_updates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("sent", sa.Integer(), server_default="0", nullable=False),
        sa.Column("skipped", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("by", sa.String(length=255), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["svc_incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_incident_updates_incident_id", "svc_incident_updates", ["incident_id"])


def downgrade():
    op.drop_index("ix_svc_incident_updates_incident_id", table_name="svc_incident_updates")
    op.drop_table("svc_incident_updates")
    op.drop_index("ix_svc_incident_tickets_ticket_id", table_name="svc_incident_tickets")
    op.drop_table("svc_incident_tickets")
    op.drop_index("ix_svc_incidents_state", table_name="svc_incidents")
    op.drop_table("svc_incidents")
