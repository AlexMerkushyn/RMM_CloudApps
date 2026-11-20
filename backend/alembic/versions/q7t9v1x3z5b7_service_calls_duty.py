"""«קריאות שירות» stage 2b: svc_duty («מנהל תורן», one per day), svc_settings.duty_self / unassigned_alert_min

Revision ID: q7t9v1x3z5b7
Revises: p6s8u0w2y4a6
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "q7t9v1x3z5b7"
down_revision = "p6s8u0w2y4a6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("duty_self", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("svc_settings", sa.Column("unassigned_alert_min", sa.Integer(), server_default="60", nullable=False))
    op.create_table(
        "svc_duty",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("set_by", sa.String(length=255), nullable=True),
        sa.Column("set_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("day"),
    )


def downgrade():
    op.drop_table("svc_duty")
    op.drop_column("svc_settings", "unassigned_alert_min")
    op.drop_column("svc_settings", "duty_self")
