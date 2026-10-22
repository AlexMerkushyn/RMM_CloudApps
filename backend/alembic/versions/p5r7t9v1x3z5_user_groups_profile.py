"""Users (owner 2026-10-22): several security groups per user (user_group_members — the extra groups besides the main
users.group_id; the permissions of all of them apply), profile fields (phone, city, address, gender, avatar, photo) and
the recipients of «שכחתי סיסמה» (system_settings.password_help_recipients; empty = the Creator group).

Revision ID: p5r7t9v1x3z5
Revises: o4q6s8u0w2y4
Create Date: 2026-10-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "p5r7t9v1x3z5"
down_revision = "o4q6s8u0w2y4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_group_members",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("user_groups.id", ondelete="CASCADE"), primary_key=True, index=True),
    )
    for name, col in (("phone", sa.String(40)), ("city", sa.String(120)), ("address", sa.String(255)), ("gender", sa.String(10)),
                      ("avatar", sa.String(40)), ("photo", sa.Text)):
        op.add_column("users", sa.Column(name, col, nullable=True))
    op.add_column("system_settings", sa.Column("password_help_recipients", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("system_settings", "password_help_recipients")
    for name in ("photo", "avatar", "gender", "address", "city", "phone"):
        op.drop_column("users", name)
    op.drop_table("user_group_members")
