"""add layout coordinates to network devices

Revision ID: e7ed283427bc
Revises: 9731f00be5a6
Create Date: 2026-02-24 21:30:41.063419

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7ed283427bc'
down_revision: Union[str, None] = '9731f00be5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('network_devices', sa.Column('position_x', sa.Float(), nullable=True))
    op.add_column('network_devices', sa.Column('position_y', sa.Float(), nullable=True))

def downgrade() -> None:
    op.drop_column('network_devices', 'position_y')
    op.drop_column('network_devices', 'position_x')
