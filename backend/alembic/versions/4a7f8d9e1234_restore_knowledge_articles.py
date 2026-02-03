"""Restore knowledge_articles table

Revision ID: 4a7f8d9e1234
Revises: 3f165b6f3e4c
Create Date: 2026-02-01 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '4a7f8d9e1234'
down_revision: Union[str, None] = '3f165b6f3e4c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Restore knowledge_articles table
    op.create_table('knowledge_articles',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('company_id', sa.UUID(), nullable=False),
        sa.Column('title', sa.VARCHAR(), nullable=False),
        sa.Column('content', sa.TEXT(), nullable=True),
        sa.Column('tags', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name='knowledge_articles_company_id_fkey', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name='knowledge_articles_pkey')
    )


def downgrade() -> None:
    op.drop_table('knowledge_articles')
