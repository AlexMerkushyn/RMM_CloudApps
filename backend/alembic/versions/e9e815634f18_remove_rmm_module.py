"""Remove RMM module

Drops rmm_system_metrics / rmm_devices and strips the "rmm" key from
system_settings.module_settings and user_groups.permissions.

Revision ID: e9e815634f18
Revises: ad04ea9908ed
Create Date: 2026-09-26 08:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e9e815634f18'
down_revision: Union[str, None] = 'ad04ea9908ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS rmm_system_metrics CASCADE")
    op.execute("DROP TABLE IF EXISTS rmm_devices CASCADE")

    op.execute("""
        UPDATE system_settings
        SET module_settings = module_settings #- '{portfolio,submodules,rmm}'
        WHERE module_settings #> '{portfolio,submodules}' ? 'rmm'
    """)
    op.execute("""
        UPDATE user_groups
        SET permissions = permissions #- '{portfolio,rmm}'
        WHERE jsonb_typeof(permissions -> 'portfolio') = 'object'
          AND permissions -> 'portfolio' ? 'rmm'
    """)


def downgrade() -> None:
    # Recreates the empty tables only; removed data and JSON keys are not restored.
    op.create_table('rmm_devices',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('company_id', sa.UUID(), nullable=False),
    sa.Column('hostname', sa.String(), nullable=False),
    sa.Column('os_info', sa.String(), nullable=True),
    sa.Column('ip_address', sa.String(), nullable=True),
    sa.Column('mac_address', sa.String(), nullable=True),
    sa.Column('agent_version', sa.String(), nullable=True),
    sa.Column('status', sa.String(), nullable=True),
    sa.Column('last_seen', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_rmm_devices_id'), 'rmm_devices', ['id'], unique=False)
    op.create_table('rmm_system_metrics',
    sa.Column('time', sa.DateTime(), nullable=False),
    sa.Column('device_id', sa.String(), nullable=False),
    sa.Column('cpu_percent', sa.Float(), nullable=True),
    sa.Column('ram_total_mb', sa.Float(), nullable=True),
    sa.Column('ram_used_mb', sa.Float(), nullable=True),
    sa.Column('disk_total_gb', sa.Float(), nullable=True),
    sa.Column('disk_used_gb', sa.Float(), nullable=True),
    sa.Column('bytes_sent', sa.Float(), nullable=True),
    sa.Column('bytes_recv', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['rmm_devices.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('time', 'device_id')
    )
