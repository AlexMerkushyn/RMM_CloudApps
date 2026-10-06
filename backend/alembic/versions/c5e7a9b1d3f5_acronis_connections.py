"""Acronis: several connections (acronis_settings rows with a name; connection_id on the synced tables)

Revision ID: c5e7a9b1d3f5
Revises: b4d6f8a0c2e4
Create Date: 2026-10-06
"""
import sqlalchemy as sa
from alembic import op

revision = "c5e7a9b1d3f5"
down_revision = "b4d6f8a0c2e4"
branch_labels = None
depends_on = None

TABLES = ("acronis_requests", "acr_tenants", "acr_devices", "acr_vaults", "acr_archives", "acr_alerts", "acr_usages", "acr_sync_runs")


def upgrade():
    op.add_column("acronis_settings", sa.Column("name", sa.String(120)))
    op.execute("CREATE SEQUENCE IF NOT EXISTS acronis_settings_id_seq OWNED BY acronis_settings.id")
    op.execute("SELECT setval('acronis_settings_id_seq', GREATEST((SELECT COALESCE(MAX(id), 0) FROM acronis_settings), 1))")
    op.execute("ALTER TABLE acronis_settings ALTER COLUMN id SET DEFAULT nextval('acronis_settings_id_seq')")
    op.execute("UPDATE acronis_settings SET name = COALESCE(tenant_name, 'Acronis') WHERE name IS NULL")
    for t in TABLES:
        op.add_column(t, sa.Column("connection_id", sa.Integer()))
        op.create_index(f"ix_{t}_connection_id", t, ["connection_id"])
        op.execute(f"UPDATE {t} SET connection_id = (SELECT MIN(id) FROM acronis_settings)")


def downgrade():
    for t in TABLES:
        op.drop_index(f"ix_{t}_connection_id", t)
        op.drop_column(t, "connection_id")
    op.execute("ALTER TABLE acronis_settings ALTER COLUMN id DROP DEFAULT")
    op.drop_column("acronis_settings", "name")
