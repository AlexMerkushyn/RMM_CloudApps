"""«מעקב דומיינים»: a person's word on findings and muted e-mails (domains.finding_overrides / mail_mutes) — 2026-10-17.

Revision ID: c1e3g5i7k9m1
Revises: b0d2f4h6j8l0
Create Date: 2026-10-17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c1e3g5i7k9m1"
down_revision = "b0d2f4h6j8l0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("domains", sa.Column("finding_overrides", JSONB, nullable=False, server_default="{}"))
    op.add_column("domains", sa.Column("mail_mutes", JSONB, nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("domains", "mail_mutes")
    op.drop_column("domains", "finding_overrides")
