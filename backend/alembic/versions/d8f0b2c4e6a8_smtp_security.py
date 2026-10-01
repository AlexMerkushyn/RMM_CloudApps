"""System SMTP in «ניהול»: encryption mode, sender name, relay without login

Revision ID: d8f0b2c4e6a8
Revises: c7e9a1b3d5f7
Create Date: 2026-10-01
"""
from alembic import op
import sqlalchemy as sa

revision = "d8f0b2c4e6a8"
down_revision = "c7e9a1b3d5f7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("smtp_configs", sa.Column("security", sa.String(10), nullable=True))
    op.add_column("smtp_configs", sa.Column("sender_name", sa.String(120), nullable=True))
    # port 465 = SSL from the first byte; otherwise the old use_tls meant STARTTLS
    op.execute("UPDATE smtp_configs SET security = CASE WHEN port = 465 THEN 'ssl' WHEN use_tls THEN 'starttls' ELSE 'none' END")
    op.alter_column("smtp_configs", "username", existing_type=sa.String(), nullable=True)
    op.alter_column("smtp_configs", "password_enc", existing_type=sa.LargeBinary(), nullable=True)
    # a company row may hold only the ticket recipients and use the system server
    op.alter_column("smtp_configs", "host", existing_type=sa.String(), nullable=True)
    op.alter_column("smtp_configs", "port", existing_type=sa.Integer(), nullable=True)
    op.alter_column("smtp_configs", "sender_email", existing_type=sa.String(), nullable=True)


def downgrade():
    op.drop_column("smtp_configs", "sender_name")
    op.drop_column("smtp_configs", "security")
