"""Acronis local read-only copy: acr_tenants, acr_devices, acr_vaults, acr_archives, acr_alerts, acr_usages, acr_sync_runs,
acr_report_templates

Revision ID: b7c9d1e3f5a7
Revises: a6b8c0d2e4f6
Create Date: 2026-10-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b7c9d1e3f5a7"
down_revision = "a6b8c0d2e4f6"
branch_labels = None
depends_on = None

TABLES = ("acr_tenants", "acr_devices", "acr_vaults", "acr_archives", "acr_alerts", "acr_usages", "acr_sync_runs", "acr_report_templates")


def upgrade():
    op.create_table(
        "acr_tenants",
        sa.Column('uuid', sa.String(64), primary_key=True),
        sa.Column('numeric_id', sa.BigInteger(), index=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False, index=True),
        sa.Column('parent_uuid', sa.String(64), index=True),
        sa.Column('customer_uuid', sa.String(64), index=True),
        sa.Column('path', sa.Text()),
        sa.Column('enabled', sa.Boolean()),
        sa.Column('raw', postgresql.JSONB()),
        sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_devices",
        sa.Column('resource_id', sa.String(64), primary_key=True),
        sa.Column('tenant_uuid', sa.String(64), index=True),
        sa.Column('customer_uuid', sa.String(64), index=True),
        sa.Column('tenant_numeric', sa.BigInteger()),
        sa.Column('tenant_name', sa.String(255)),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('type', sa.String(80), nullable=False, index=True),
        sa.Column('agent_id', sa.String(64), index=True),
        sa.Column('online', sa.Boolean()),
        sa.Column('agent_version', sa.String(40)),
        sa.Column('os_name', sa.String(255)),
        sa.Column('ip', sa.String(255)),
        sa.Column('status', sa.String(32), index=True),
        sa.Column('plan_names', sa.Text()),
        sa.Column('last_backup', sa.DateTime(timezone=True)),
        sa.Column('last_success', sa.DateTime(timezone=True)),
        sa.Column('next_backup', sa.DateTime(timezone=True)),
        sa.Column('cyberfit', sa.Integer()),
        sa.Column('license', sa.String(80)),
        sa.Column('hardware', postgresql.JSONB()),
        sa.Column('policies', postgresql.JSONB()),
        sa.Column('attributes', postgresql.JSONB()),
        sa.Column('acr_updated_at', sa.DateTime(timezone=True)),
        sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_vaults",
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('customer_uuid', sa.String(64), index=True),
        sa.Column('tenant_numeric', sa.BigInteger()),
        sa.Column('tenant_name', sa.String(255)),
        sa.Column('name', sa.String(255)),
        sa.Column('storage_type', sa.String(40)),
        sa.Column('archive_count', sa.Integer()),
        sa.Column('backups_count', sa.Integer()),
        sa.Column('occupied_size', sa.BigInteger()),
        sa.Column('backed_up_size', sa.BigInteger()),
        sa.Column('original_size', sa.BigInteger()),
        sa.Column('last_backup', sa.DateTime(timezone=True)),
        sa.Column('status', sa.String(40)),
        sa.Column('raw', postgresql.JSONB()),
        sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_archives",
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('customer_uuid', sa.String(64), index=True),
        sa.Column('tenant_numeric', sa.BigInteger()),
        sa.Column('vault_id', sa.String(64), index=True),
        sa.Column('resource_id', sa.String(64), index=True),
        sa.Column('resource_name', sa.String(255)),
        sa.Column('resource_type', sa.String(40)),
        sa.Column('agent_name', sa.String(255)),
        sa.Column('plan_id', sa.String(64)),
        sa.Column('plan_name', sa.String(255)),
        sa.Column('name', sa.String(500)),
        sa.Column('type', sa.String(40)),
        sa.Column('size', sa.BigInteger()),
        sa.Column('data_size', sa.BigInteger()),
        sa.Column('original_size', sa.BigInteger()),
        sa.Column('backup_count', sa.Integer()),
        sa.Column('first_backup', sa.DateTime(timezone=True)),
        sa.Column('last_backup', sa.DateTime(timezone=True)),
        sa.Column('last_backup_size', sa.BigInteger()),
        sa.Column('encrypted', sa.Boolean()),
        sa.Column('malware_found', sa.Boolean()),
        sa.Column('deleted', sa.Boolean()),
        sa.Column('raw', postgresql.JSONB()),
        sa.Column('synced_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_alerts",
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('tenant_uuid', sa.String(64), index=True),
        sa.Column('customer_uuid', sa.String(64), index=True),
        sa.Column('type', sa.String(500)),
        sa.Column('category', sa.String(255), index=True),
        sa.Column('severity', sa.String(20), index=True),
        sa.Column('title', sa.String(500)),
        sa.Column('description', sa.Text()),
        sa.Column('resource_id', sa.String(64), index=True),
        sa.Column('resource_name', sa.String(255)),
        sa.Column('plan_name', sa.String(255)),
        sa.Column('created_at', sa.DateTime(timezone=True), index=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), index=True),
        sa.Column('raw', postgresql.JSONB()),
    )
    op.create_table(
        "acr_usages",
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('tenant_uuid', sa.String(64), nullable=False, index=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('usage_name', sa.String(120)),
        sa.Column('type', sa.String(20)),
        sa.Column('edition', sa.String(80)),
        sa.Column('value', sa.BigInteger()),
        sa.Column('unit', sa.String(20)),
        sa.Column('quota', sa.BigInteger()),
        sa.Column('range_start', sa.DateTime(timezone=True)),
    )
    op.create_table(
        "acr_sync_runs",
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('trigger', sa.String(20)),
        sa.Column('counts', postgresql.JSONB()),
        sa.Column('errors', postgresql.JSONB()),
        sa.Column('log', sa.Text()),
    )
    op.create_table(
        "acr_report_templates",
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('config', postgresql.JSONB(), nullable=False),
        sa.Column('created_by', sa.String(255)),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade():
    for t in reversed(TABLES):
        op.drop_table(t)
