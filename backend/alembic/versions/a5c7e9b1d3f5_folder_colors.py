"""Folder colors in the KB and KMS sidebars

Revision ID: a5c7e9b1d3f5
Revises: f4d6a8c0e2b3
Create Date: 2026-09-30
"""
from alembic import op
import sqlalchemy as sa

revision = "a5c7e9b1d3f5"
down_revision = "f4d6a8c0e2b3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("kb_folders", sa.Column("color", sa.String(20), nullable=True))
    op.add_column("kms_folders", sa.Column("color", sa.String(20), nullable=True))


def downgrade():
    op.drop_column("kms_folders", "color")
    op.drop_column("kb_folders", "color")
