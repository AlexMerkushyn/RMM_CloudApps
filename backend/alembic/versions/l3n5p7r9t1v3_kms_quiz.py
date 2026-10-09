"""«מאגר מידע פנימי»: an optional short quiz before approving an article (kms_articles.confirm_quiz) and the number of
attempts of each user (kms_read_confirmations.quiz_attempts), 2026-10-09

Revision ID: l3n5p7r9t1v3
Revises: k2m4o6q8s0u2
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "l3n5p7r9t1v3"
down_revision = "k2m4o6q8s0u2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kms_articles", sa.Column("confirm_quiz", JSONB, nullable=True))
    op.add_column("kms_read_confirmations", sa.Column("quiz_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("kms_read_confirmations", "quiz_attempts")
    op.drop_column("kms_articles", "confirm_quiz")
