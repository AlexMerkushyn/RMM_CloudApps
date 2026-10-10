"""Firewalls: FortiOS releases per model (Fortinet Upgrade Path Tool) and what FortiGuard offers a device (2026-10-10).

Revision ID: t2v4x6z8b0d2
Revises: s1u3w5y7a9c1
Create Date: 2026-10-10
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "t2v4x6z8b0d2"
down_revision = "s1u3w5y7a9c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("fw_firmware",
                    sa.Column("model", sa.String(16), primary_key=True), sa.Column("name", sa.String(120)),
                    sa.Column("versions", JSONB, nullable=False, server_default="[]"), sa.Column("paths", JSONB, nullable=False, server_default="{}"),
                    sa.Column("fetched_at", sa.DateTime(timezone=True)), sa.Column("error", sa.Text))
    op.add_column("fw_devices", sa.Column("offered", JSONB, nullable=False, server_default="{}"))
    op.add_column("fw_settings", sa.Column("catalog_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("fw_settings", "catalog_at")
    op.drop_column("fw_devices", "offered")
    op.drop_table("fw_firmware")
