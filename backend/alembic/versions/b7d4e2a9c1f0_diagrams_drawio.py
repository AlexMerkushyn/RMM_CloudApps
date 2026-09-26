"""Diagrams: switch from React Flow JSON to draw.io XML, add versions and previews

- infrastructure_diagrams: + xml, preview_svg, version, updated_by, legacy_json; existing diagrams are
  converted (app/utils/diagram_convert.reactflow_to_mxfile) and the old graph kept in legacy_json;
  nodes/edges/viewport columns are dropped
- infrastructure_diagram_versions: snapshots of previous content

Revision ID: b7d4e2a9c1f0
Revises: f1a2b3c4d5e6
Create Date: 2026-09-26
"""
import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b7d4e2a9c1f0"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade():
    # Imported here: the converter maps the old editor's icon keys to draw.io shapes
    from app.utils.diagram_convert import EMPTY_XML, reactflow_to_mxfile, validate_xml

    conn = op.get_bind()
    op.add_column("infrastructure_diagrams", sa.Column("xml", sa.Text(), nullable=True))
    op.add_column("infrastructure_diagrams", sa.Column("preview_svg", sa.Text(), nullable=True))
    op.add_column("infrastructure_diagrams", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("infrastructure_diagrams", sa.Column(
        "updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("infrastructure_diagrams", sa.Column("legacy_json", postgresql.JSONB(), nullable=True))

    rows = conn.execute(sa.text("SELECT id, name, nodes, edges, viewport FROM infrastructure_diagrams")).fetchall()
    for r in rows:
        xml = reactflow_to_mxfile(r.nodes, r.edges, r.name) if (r.nodes or r.edges) else EMPTY_XML
        validate_xml(xml)
        conn.execute(
            sa.text("UPDATE infrastructure_diagrams SET xml = :xml, legacy_json = CAST(:legacy AS jsonb) WHERE id = :id"),
            {"xml": xml, "legacy": json.dumps({"nodes": r.nodes, "edges": r.edges, "viewport": r.viewport}), "id": r.id},
        )
    op.alter_column("infrastructure_diagrams", "xml", nullable=False)
    op.drop_column("infrastructure_diagrams", "nodes")
    op.drop_column("infrastructure_diagrams", "edges")
    op.drop_column("infrastructure_diagrams", "viewport")

    op.create_table(
        "infrastructure_diagram_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("diagram_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("infrastructure_diagrams.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("xml", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False, server_default="edit"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    conn = op.get_bind()
    op.drop_table("infrastructure_diagram_versions")
    op.add_column("infrastructure_diagrams", sa.Column("nodes", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("infrastructure_diagrams", sa.Column("edges", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("infrastructure_diagrams", sa.Column(
        "viewport", postgresql.JSONB(), nullable=False, server_default='{"x": 0, "y": 0, "zoom": 1}'))
    # Diagrams created or edited after the upgrade exist only as draw.io XML and come back empty
    conn.execute(sa.text(
        "UPDATE infrastructure_diagrams SET nodes = COALESCE(legacy_json->'nodes', '[]'), "
        "edges = COALESCE(legacy_json->'edges', '[]'), "
        "viewport = COALESCE(legacy_json->'viewport', '{\"x\": 0, \"y\": 0, \"zoom\": 1}') WHERE legacy_json IS NOT NULL"
    ))
    for col in ("legacy_json", "updated_by", "version", "preview_svg", "xml"):
        op.drop_column("infrastructure_diagrams", col)
