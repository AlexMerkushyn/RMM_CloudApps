"""company procedures (נהלי החברה) in the KB: knowledge_articles.is_procedure + updated_by

Revision ID: h9j1l3n5p7r9
Revises: g8i0k2m4o6q8
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op

revision = "h9j1l3n5p7r9"
down_revision = "g8i0k2m4o6q8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_articles", sa.Column("is_procedure", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("knowledge_articles", sa.Column("updated_by", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("knowledge_articles", "updated_by")
    op.drop_column("knowledge_articles", "is_procedure")
