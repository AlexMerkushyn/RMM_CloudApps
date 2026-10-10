"""Firewalls: the SFTP receiver of full configuration backups (2026-10-10, docs/FIREWALL.md «SFTP»): fw_settings (port,
public host, host key — off until a port is approved) and the SFTP drop account of each company in fw_sources.

Revision ID: r9t1v3x5z7b9
Revises: q8s0u2w4y6a8
Create Date: 2026-10-10
"""
import sqlalchemy as sa
from alembic import op

revision = "r9t1v3x5z7b9"
down_revision = "q8s0u2w4y6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("fw_settings",
                    sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("sftp_enabled", sa.Boolean, nullable=False, server_default="false"),
                    sa.Column("sftp_port", sa.Integer), sa.Column("sftp_public_host", sa.String(255)), sa.Column("sftp_public_port", sa.Integer),
                    sa.Column("host_key_enc", sa.LargeBinary), sa.Column("max_mb", sa.Integer, nullable=False, server_default="20"),
                    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()), sa.Column("updated_by", sa.String(255)))
    op.add_column("fw_sources", sa.Column("sftp_user", sa.String(40), unique=True))
    op.add_column("fw_sources", sa.Column("sftp_pass_hash", sa.String(64)))
    op.add_column("fw_sources", sa.Column("sftp_last_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for c in ("sftp_last_at", "sftp_pass_hash", "sftp_user"):
        op.drop_column("fw_sources", c)
    op.drop_table("fw_settings")
