"""internal knowledge base overhaul (docs/INTERNAL_KMS.md, 2026-10-09): article kind / language / last editor / origin,
personal → general requests (kms_promotions), favorites, zone check

Revision ID: j1l3n5p7r9t1
Revises: i0k2m4o6q8s0
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "j1l3n5p7r9t1"
down_revision = "i0k2m4o6q8s0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kms_articles", sa.Column("kind", sa.String(20), nullable=False, server_default="article"))
    op.add_column("kms_articles", sa.Column("language", sa.String(30), nullable=True))
    op.add_column("kms_articles", sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("kms_articles", sa.Column("origin_article_id", UUID(as_uuid=True), nullable=True))
    op.execute("UPDATE kms_articles SET zone = 'personal' WHERE zone NOT IN ('personal', 'general')")
    op.create_check_constraint("ck_kms_articles_zone", "kms_articles", "zone IN ('personal', 'general')")
    op.create_check_constraint("ck_kms_folders_zone", "kms_folders", "zone IN ('personal', 'general')")
    op.create_table(
        "kms_promotions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("kms_articles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("requested_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("target_folder_id", UUID(as_uuid=True), sa.ForeignKey("kms_folders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("keep_copy", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending", index=True),   # pending | approved | rejected | cancelled
        sa.Column("decided_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("result_article_id", UUID(as_uuid=True), sa.ForeignKey("kms_articles.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("uq_kms_promotion_pending", "kms_promotions", ["article_id"], unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_table(
        "kms_favorites",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("kms_articles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("kms_favorites")
    op.drop_index("uq_kms_promotion_pending", table_name="kms_promotions")
    op.drop_table("kms_promotions")
    op.drop_constraint("ck_kms_folders_zone", "kms_folders")
    op.drop_constraint("ck_kms_articles_zone", "kms_articles")
    for c in ("origin_article_id", "updated_by", "language", "kind"):
        op.drop_column("kms_articles", c)
