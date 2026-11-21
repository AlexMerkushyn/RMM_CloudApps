"""«קריאות שירות» stage 2d: svc_presence (shift / where today / availability), svc_presence_events, svc_settings.onsite_alert_min

Revision ID: s9v1x3z5b7d9
Revises: r8u0w2y4a6c8
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "s9v1x3z5b7d9"
down_revision = "r8u0w2y4a6c8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("onsite_alert_min", sa.Integer(), server_default="180", nullable=False))
    op.create_table(
        "svc_presence",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("shift_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shift_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("place", sa.String(length=12), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=True),
        sa.Column("status_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "svc_presence_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("before", sa.String(length=16), nullable=True),
        sa.Column("after", sa.String(length=16), nullable=True),
        sa.Column("source", sa.String(length=16), server_default="person", nullable=False),
        sa.Column("by_user_id", sa.UUID(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_presence_events_user_id", "svc_presence_events", ["user_id"])
    op.create_index("ix_svc_presence_events_at", "svc_presence_events", ["at"])


def downgrade():
    op.drop_index("ix_svc_presence_events_at", table_name="svc_presence_events")
    op.drop_index("ix_svc_presence_events_user_id", table_name="svc_presence_events")
    op.drop_table("svc_presence_events")
    op.drop_table("svc_presence")
    op.drop_column("svc_settings", "onsite_alert_min")
