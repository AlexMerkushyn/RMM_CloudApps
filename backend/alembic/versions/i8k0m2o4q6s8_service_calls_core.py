"""«קריאות שירות» stage 1A: svc_settings, svc_tickets, svc_events, svc_technicians (docs/service_calls/CONCEPT.md §18)

Revision ID: i8k0m2o4q6s8
Revises: h7j9l1n3p5r7
Create Date: 2026-11-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "i8k0m2o4q6s8"
down_revision = "h7j9l1n3p5r7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('svc_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('auto_sync', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('monitor_from', sa.Date(), nullable=True),
    sa.Column('interval_work_s', sa.Integer(), server_default='60', nullable=False),
    sa.Column('interval_off_s', sa.Integer(), server_default='900', nullable=False),
    sa.Column('full_minutes', sa.Integer(), server_default='60', nullable=False),
    sa.Column('daily_call_limit', sa.Integer(), nullable=True),
    sa.Column('calendar', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('status_map', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('last_list_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_full_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_sync', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_by', sa.String(length=255), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('svc_tickets',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('docno', sa.String(length=16), nullable=False),
    sa.Column('doc', sa.BigInteger(), nullable=True),
    sa.Column('custname', sa.String(length=16), nullable=True),
    sa.Column('cust_des', sa.String(length=64), nullable=True),
    sa.Column('company_id', sa.UUID(), nullable=True),
    sa.Column('contact_name', sa.String(length=64), nullable=True),
    sa.Column('contact_phone', sa.String(length=32), nullable=True),
    sa.Column('details', sa.String(length=64), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('prio_status', sa.String(length=32), nullable=True),
    sa.Column('prio_status_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('prio_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('prio_technician', sa.String(length=32), nullable=True),
    sa.Column('prio_technicians', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('prio_opened_by', sa.String(length=32), nullable=True),
    sa.Column('prio_priority', sa.Integer(), nullable=True),
    sa.Column('call_type', sa.String(length=32), nullable=True),
    sa.Column('service_type', sa.String(length=64), nullable=True),
    sa.Column('contract_no', sa.String(length=32), nullable=True),
    sa.Column('serial_no', sa.String(length=64), nullable=True),
    sa.Column('prio_hash', sa.String(length=64), nullable=True),
    sa.Column('synced_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('state', sa.String(length=24), server_default='unassigned', nullable=False),
    sa.Column('state_since', sa.DateTime(timezone=True), nullable=True),
    sa.Column('owner_id', sa.UUID(), nullable=True),
    sa.Column('vip', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('vip_source', sa.String(length=16), nullable=True),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_tickets_company_id'), 'svc_tickets', ['company_id'], unique=False)
    op.create_index(op.f('ix_svc_tickets_custname'), 'svc_tickets', ['custname'], unique=False)
    op.create_index(op.f('ix_svc_tickets_docno'), 'svc_tickets', ['docno'], unique=True)
    op.create_index(op.f('ix_svc_tickets_owner_id'), 'svc_tickets', ['owner_id'], unique=False)
    op.create_index(op.f('ix_svc_tickets_prio_active'), 'svc_tickets', ['prio_active'], unique=False)
    op.create_index(op.f('ix_svc_tickets_prio_technician'), 'svc_tickets', ['prio_technician'], unique=False)
    op.create_index(op.f('ix_svc_tickets_started_at'), 'svc_tickets', ['started_at'], unique=False)
    op.create_index(op.f('ix_svc_tickets_state'), 'svc_tickets', ['state'], unique=False)
    op.create_table('svc_events',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('ticket_id', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['ticket_id'], ['svc_tickets.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_events_at'), 'svc_events', ['at'], unique=False)
    op.create_index(op.f('ix_svc_events_ticket_id'), 'svc_events', ['ticket_id'], unique=False)
    op.create_table('svc_technicians',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('priority_login', sa.String(length=32), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_by', sa.String(length=255), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id'),
    sa.UniqueConstraint('priority_login')
    )


def downgrade():
    op.drop_table("svc_technicians")
    op.drop_table("svc_events")
    op.drop_table("svc_tickets")
    op.drop_table("svc_settings")
