"""Editable system e-mails: login details for a new user and the password reset

Revision ID: c7e9a1b3d5f7
Revises: b6d8f0a2c4e6
Create Date: 2026-10-01
"""
from alembic import op
import sqlalchemy as sa

revision = "c7e9a1b3d5f7"
down_revision = "b6d8f0a2c4e6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mail_templates",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("subject", sa.String(300), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("attachment_name", sa.String(200), nullable=True),
        sa.Column("attachment_mime", sa.String(120), nullable=True),
        sa.Column("attachment_data", sa.LargeBinary(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by", sa.String(150), nullable=True),
    )


def downgrade():
    op.drop_table("mail_templates")
