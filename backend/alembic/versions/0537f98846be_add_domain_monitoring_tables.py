"""add_domain_monitoring_tables

Revision ID: 0537f98846be
Revises: 4e7fadf8e2e9
Create Date: 2026-02-03 23:04:38.623268

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0537f98846be'
down_revision: Union[str, None] = '4e7fadf8e2e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None




def upgrade() -> None:

    # Create domains table
    op.create_table(
        'domains',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('url', sa.String(255), nullable=False),
        sa.Column('ssl_expiry_date', sa.DateTime(), nullable=True),
        sa.Column('domain_expiry_date', sa.DateTime(), nullable=True),
        sa.Column('registrar_name', sa.String(255), nullable=True),
        sa.Column('last_check_at', sa.DateTime(), nullable=True),
        sa.Column('last_check_status', sa.Enum('success', 'error', 'pending', name='domain_check_status', create_type=False), nullable=False, server_default='pending'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('url')
    )
    op.create_index('ix_domains_url', 'domains', ['url'])
    
    # Create domain_settings table
    op.create_table(
        'domain_settings',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('smtp_host', sa.String(255), nullable=True),
        sa.Column('smtp_port', sa.Integer(), nullable=True),
        sa.Column('smtp_username', sa.String(255), nullable=True),
        sa.Column('smtp_password', sa.String(255), nullable=True),
        sa.Column('sender_email', sa.String(255), nullable=True),
        sa.Column('email_template', sa.Text(), nullable=True),
        sa.Column('notify_days_before', sa.ARRAY(sa.Integer()), nullable=False, server_default='{1,2,7}'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create domain_recipients table
    op.create_table(
        'domain_recipients',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create domain_notification_logs table
    op.create_table(
        'domain_notification_logs',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('domain_id', sa.UUID(), nullable=False),
        sa.Column('recipient_email', sa.String(255), nullable=False),
        sa.Column('notification_type', sa.String(50), nullable=True),
        sa.Column('sent_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('status', sa.String(20), nullable=True),
        sa.ForeignKeyConstraint(['domain_id'], ['domains.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('domain_notification_logs')
    op.drop_table('domain_recipients')
    op.drop_table('domain_settings')
    op.drop_index('ix_domains_url', 'domains')
    op.drop_table('domains')
    op.execute('DROP TYPE domain_check_status')
