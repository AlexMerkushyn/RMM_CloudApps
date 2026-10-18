"""ScreenConnect: the «open in ScreenConnect» link is a template in the settings (the Host page address depends on how the
server's session groups are built; owner 2026-10-18: the fixed «All Machines» link did not always select the computer).

Revision ID: g5i7k9m1o3q5
Revises: f4h6j8l0n2p4
Create Date: 2026-10-18
"""
import sqlalchemy as sa
from alembic import op

revision = "g5i7k9m1o3q5"
down_revision = "f4h6j8l0n2p4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sc_settings", sa.Column("link_template", sa.String(500)))


def downgrade() -> None:
    op.drop_column("sc_settings", "link_template")
