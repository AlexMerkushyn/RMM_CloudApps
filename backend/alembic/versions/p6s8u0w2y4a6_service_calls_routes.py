"""«קריאות שירות» stage 2a: the special routes — svc_assets («ציוד לקוח»), svc_visits («הגעה ללקוח»), svc_quotes («הצעת מחיר»),
svc_lab_jobs («מעבדה») (docs/service_calls/CONCEPT.md §6)

Revision ID: p6s8u0w2y4a6
Revises: o5r7t9v1x3z5
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "p6s8u0w2y4a6"
down_revision = "o5r7t9v1x3z5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('svc_assets',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('company_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.String(length=40), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('serial', sa.String(length=80), nullable=True),
    sa.Column('name', sa.String(length=120), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_assets_company_id'), 'svc_assets', ['company_id'], unique=False)
    op.create_index(op.f('ix_svc_assets_serial'), 'svc_assets', ['serial'], unique=False)
    op.create_table('svc_visits',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('ticket_id', sa.BigInteger(), nullable=False),
    sa.Column('status', sa.String(length=12), server_default='pool', nullable=False),
    sa.Column('address', sa.String(length=300), nullable=True),
    sa.Column('what', sa.Text(), nullable=True),
    sa.Column('bring', sa.Text(), nullable=True),
    sa.Column('duration_min', sa.Integer(), nullable=True),
    sa.Column('window', sa.String(length=200), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('trip_date', sa.Date(), nullable=True),
    sa.Column('technician_id', sa.UUID(), nullable=True),
    sa.Column('order_no', sa.Integer(), nullable=True),
    sa.Column('arrived_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('left_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome', sa.String(length=16), nullable=True),
    sa.Column('outcome_note', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['technician_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['ticket_id'], ['svc_tickets.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_visits_status'), 'svc_visits', ['status'], unique=False)
    op.create_index(op.f('ix_svc_visits_technician_id'), 'svc_visits', ['technician_id'], unique=False)
    op.create_index(op.f('ix_svc_visits_ticket_id'), 'svc_visits', ['ticket_id'], unique=False)
    op.create_index(op.f('ix_svc_visits_trip_date'), 'svc_visits', ['trip_date'], unique=False)
    op.create_table('svc_quotes',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('ticket_id', sa.BigInteger(), nullable=False),
    sa.Column('step', sa.String(length=12), server_default='prepare', nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('preparer_id', sa.UUID(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('prio_number', sa.String(length=32), nullable=True),
    sa.Column('valid_until', sa.Date(), nullable=True),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answer_by', sa.String(length=120), nullable=True),
    sa.Column('answer_how', sa.String(length=60), nullable=True),
    sa.Column('decline_reason', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['preparer_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['ticket_id'], ['svc_tickets.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_quotes_step'), 'svc_quotes', ['step'], unique=False)
    op.create_index(op.f('ix_svc_quotes_ticket_id'), 'svc_quotes', ['ticket_id'], unique=False)
    op.create_table('svc_lab_jobs',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('ticket_id', sa.BigInteger(), nullable=False),
    sa.Column('asset_id', sa.BigInteger(), nullable=True),
    sa.Column('step', sa.String(length=16), server_default='received', nullable=False),
    sa.Column('received_items', sa.Text(), nullable=True),
    sa.Column('condition', sa.Text(), nullable=True),
    sa.Column('complaint', sa.Text(), nullable=True),
    sa.Column('how_arrived', sa.String(length=40), nullable=True),
    sa.Column('received_by', sa.UUID(), nullable=True),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('part', sa.Text(), nullable=True),
    sa.Column('part_eta', sa.Date(), nullable=True),
    sa.Column('return_how', sa.String(length=40), nullable=True),
    sa.Column('returned_to', sa.String(length=120), nullable=True),
    sa.Column('returned_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('step_since', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['asset_id'], ['svc_assets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['received_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['ticket_id'], ['svc_tickets.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_svc_lab_jobs_step'), 'svc_lab_jobs', ['step'], unique=False)
    op.create_index(op.f('ix_svc_lab_jobs_ticket_id'), 'svc_lab_jobs', ['ticket_id'], unique=False)


def downgrade():
    op.drop_table("svc_lab_jobs")
    op.drop_table("svc_quotes")
    op.drop_table("svc_visits")
    op.drop_table("svc_assets")
