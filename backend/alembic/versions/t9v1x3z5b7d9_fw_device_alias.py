"""A name the team gives to a FortiGate (owner 2026-10-27: «возможность поменять имя у прикреплённого фаервола»):
`fw_devices.alias` shown instead of the hostname the device reports (the reported one is kept and still updated).

Revision ID: t9v1x3z5b7d9
Revises: s8u0w2y4a6c8
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op

revision = "t9v1x3z5b7d9"
down_revision = "s8u0w2y4a6c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("fw_devices", sa.Column("alias", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("fw_devices", "alias")
