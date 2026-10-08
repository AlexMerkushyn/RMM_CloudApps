"""Employees ↔ Priority contacts sync: settings, companies, runs, pending deletions; employees.delete_due_at

Revision ID: a1c3e5g7i9k1
Revises: f9b1d3e5a7c9
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "a1c3e5g7i9k1"
down_revision = "f9b1d3e5a7c9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("delete_due_at", sa.DateTime(timezone=True)))
    op.create_index("ix_employees_delete_due_at", "employees", ["delete_due_at"])
    op.create_table(
        "priority_sync_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("options", JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_by", sa.String(255)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "priority_sync_companies",
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("last_status", sa.String(20)),
        sa.Column("last_error", sa.Text()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "priority_sync_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("custname", sa.String(40)),
        sa.Column("trigger", sa.String(20), nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("user_name", sa.String(255)),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("counts", JSONB()), sa.Column("rows", JSONB()), sa.Column("error", sa.Text()),
    )
    op.create_table(
        "priority_sync_deletions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("employee_id", UUID(as_uuid=True), index=True),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("email", sa.String(255)),
        sa.Column("custname", sa.String(40)), sa.Column("priority_key", JSONB()),
        sa.Column("mode", sa.String(20), nullable=False, server_default="delete"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending", index=True),
        sa.Column("requested_by", sa.String(255)),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("cancelled_by", sa.String(255)), sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("done_at", sa.DateTime(timezone=True)), sa.Column("result", sa.Text()),
    )


def downgrade():
    op.drop_table("priority_sync_deletions")
    op.drop_table("priority_sync_runs")
    op.drop_table("priority_sync_companies")
    op.drop_table("priority_sync_settings")
    op.drop_index("ix_employees_delete_due_at", "employees")
    op.drop_column("employees", "delete_due_at")
