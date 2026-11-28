"""«חתימה למיילים» in «הפרופיל שלי» (owner 2026-11-28)

- user_mail_signatures: one row per user — text, an optional picture (resized), its place; added automatically to the e-mails the
  user sends through the portal (services/mail_signature.py).

Revision ID: u8x0z2b4d6f8
Revises: t7w9y1a3c5e7
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "u8x0z2b4d6f8"
down_revision = "t7w9y1a3c5e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_mail_signatures",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("image", sa.LargeBinary(), nullable=True),
        sa.Column("image_mime", sa.String(20), nullable=True),
        sa.Column("image_place", sa.String(8), nullable=False, server_default="side"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("user_mail_signatures")
