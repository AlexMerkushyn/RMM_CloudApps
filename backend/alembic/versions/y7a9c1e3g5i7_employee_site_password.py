"""«סיסמה לאתר» of employees (EPIL_SITEPASS, encrypted) — 2026-10-13.

Revision ID: y7a9c1e3g5i7
Revises: x6z8b0d2f4h6
Create Date: 2026-10-13
"""
import sqlalchemy as sa
from alembic import op

revision = "y7a9c1e3g5i7"
down_revision = "x6z8b0d2f4h6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("site_password_enc", sa.LargeBinary))
    op.add_column("employees", sa.Column("site_password_at", sa.DateTime(timezone=True)))
    op.add_column("employees", sa.Column("site_password_dirty", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    for c in ("site_password_dirty", "site_password_at", "site_password_enc"):
        op.drop_column("employees", c)
