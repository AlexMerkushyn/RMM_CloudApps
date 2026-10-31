"""«ספריית מסמכים» (owner 2026-10-27): folders and documents — editable text + the uploaded original (docs/DOCUMENTS.md).

Revision ID: u0w2y4a6c8e0
Revises: t9v1x3z5b7d9
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "u0w2y4a6c8e0"
down_revision = "t9v1x3z5b7d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "doc_folders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("parent_id", UUID(as_uuid=True), sa.ForeignKey("doc_folders.id", ondelete="CASCADE")),
        sa.Column("order", sa.Integer, server_default="0"), sa.Column("is_pinned", sa.Boolean, server_default="false"),
        sa.Column("color", sa.String(20)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_doc_folders_not_own_parent"),
    )
    op.create_table(
        "doc_files",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("folder_id", UUID(as_uuid=True), sa.ForeignKey("doc_folders.id", ondelete="SET NULL"), index=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text, nullable=False, server_default=""),
        sa.Column("kind", sa.String(10), nullable=False, server_default="doc"),
        sa.Column("orig_name", sa.String(255)), sa.Column("orig_mime", sa.String(120)), sa.Column("orig_size", sa.Integer),
        sa.Column("orig_data", sa.LargeBinary), sa.Column("orig_stale", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("order", sa.Integer, server_default="0"), sa.Column("is_pinned", sa.Boolean, server_default="false"),
        sa.Column("created_by", sa.String(150)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(150)), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("doc_files")
    op.drop_table("doc_folders")
