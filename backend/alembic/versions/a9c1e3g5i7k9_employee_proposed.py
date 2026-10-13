"""Changes waiting for «עדכון ב-Priority» on a Priority-linked employee (employees.proposed) — 2026-10-13.

Revision ID: a9c1e3g5i7k9
Revises: z8b0d2f4h6j8
Create Date: 2026-10-13
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "a9c1e3g5i7k9"
down_revision = "z8b0d2f4h6j8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("proposed", JSONB))


def downgrade() -> None:
    op.drop_column("employees", "proposed")
