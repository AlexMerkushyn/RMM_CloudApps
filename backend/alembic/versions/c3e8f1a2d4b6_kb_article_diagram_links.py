"""KB article <-> diagram links

Revision ID: c3e8f1a2d4b6
Revises: b7d4e2a9c1f0
Create Date: 2026-09-27
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c3e8f1a2d4b6"
down_revision = "b7d4e2a9c1f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "kb_article_diagram_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("article_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("knowledge_articles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("diagram_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("infrastructure_diagrams.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("article_id", "diagram_id", name="uq_kb_article_diagram"),
    )


def downgrade():
    op.drop_table("kb_article_diagram_links")
