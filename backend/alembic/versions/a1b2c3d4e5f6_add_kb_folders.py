"""add_kb_folders

Revision ID: a1b2c3d4e5f6
Revises: f304dae9ca89
Create Date: 2026-04-04 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '087ec9818086'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create kb_folders table
    op.create_table(
        'kb_folders',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('parent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('kb_folders.id', ondelete='CASCADE'), nullable=True),
        sa.Column('company_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('companies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('is_pinned', sa.Boolean(), default=False, nullable=True),
        sa.Column('order', sa.Integer(), default=0, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    # Add folder_id to knowledge_articles
    op.add_column(
        'knowledge_articles',
        sa.Column('folder_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('kb_folders.id', ondelete='SET NULL'), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('knowledge_articles', 'folder_id')
    op.drop_table('kb_folders')
