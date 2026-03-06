"""add system role to userrole enum

Revision ID: 6d934cb9743e
Revises: 0537f98846be
Create Date: 2026-02-04 20:41:37.191944

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6d934cb9743e'
down_revision: Union[str, None] = '0537f98846be'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add 'SYSTEM' value to 'userrole' enum
    # PostgreSQL doesn't allow ALTER TYPE ... ADD VALUE in a transaction
    op.execute("COMMIT")
    op.execute("ALTER TYPE userrole ADD VALUE 'SYSTEM'")


def downgrade() -> None:
    pass
