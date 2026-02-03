"""add_company_notes_table

Revision ID: 3672b6bc6288
Revises: 6c6d96a407b9
Create Date: 2026-02-02 21:01:53.171714

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3672b6bc6288'
down_revision: Union[str, None] = '6c6d96a407b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'company_notes',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('company_id', sa.UUID(), nullable=False),
        sa.Column('title', sa.String(length=200), server_default='', nullable=False),
        sa.Column('content', sa.Text(), server_default='', nullable=False),
        sa.Column('color', sa.String(length=20), server_default='#fff740', nullable=False),
        sa.Column('position_x', sa.Integer(), server_default='0', nullable=False),
        sa.Column('position_y', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_company_notes_company_id'), 'company_notes', ['company_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_company_notes_company_id'), table_name='company_notes')
    op.drop_table('company_notes')
