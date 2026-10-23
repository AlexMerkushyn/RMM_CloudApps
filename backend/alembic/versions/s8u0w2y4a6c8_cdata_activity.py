"""C-Data activity log (owner 2026-10-23: «в יומן פעולות должны писаться абсолютно все действия в модуле и кем»):
every request of the module and the system's own steps (services/cdata/activity.py).

Revision ID: s8u0w2y4a6c8
Revises: r7t9v1x3z5b7
Create Date: 2026-10-23
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "s8u0w2y4a6c8"
down_revision = "r7t9v1x3z5b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cdata_activity",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
        sa.Column("user_id", UUID(as_uuid=True)), sa.Column("user_name", sa.String(255), index=True), sa.Column("ip", sa.String(64)),
        sa.Column("category", sa.String(20), nullable=False, index=True), sa.Column("action", sa.String(255), nullable=False),
        sa.Column("target", sa.String(255)), sa.Column("detail", sa.Text), sa.Column("method", sa.String(10)), sa.Column("path", sa.String(255)),
        sa.Column("status", sa.Integer), sa.Column("duration_ms", sa.Integer),
    )


def downgrade() -> None:
    op.drop_table("cdata_activity")
