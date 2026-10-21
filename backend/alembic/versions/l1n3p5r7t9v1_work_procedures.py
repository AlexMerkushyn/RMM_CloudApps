"""«נהלי עבודה» of a company (owner 2026-10-21): work_procedures (three levels, rich text, optional read confirmation with a
quiz) and work_procedure_confirmations; the permission portfolio.work_procedures is given to the groups with the same level
on portfolio.kb (Creator always).

Revision ID: l1n3p5r7t9v1
Revises: k9m1o3q5s7u9
Create Date: 2026-10-21
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "l1n3p5r7t9v1"
down_revision = "k9m1o3q5s7u9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_procedures",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("level", sa.String(12), nullable=False, server_default="other"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("content", sa.Text, nullable=False, server_default=""),
        sa.Column("order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("confirm_due_at", sa.Date, nullable=True),
        sa.Column("confirm_quiz", JSONB, nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "work_procedure_confirmations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("procedure_id", UUID(as_uuid=True), sa.ForeignKey("work_procedures.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("assigned_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quiz_attempts", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("procedure_id", "user_id", name="uq_work_procedure_confirmation"),
    )
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if perms.get("portfolio.work_procedures", "none") == "none" and perms.get("portfolio.kb") in ("read", "write"):
            perms["portfolio.work_procedures"] = perms["portfolio.kb"]
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade() -> None:
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if perms.pop("portfolio.work_procedures", None) is not None:
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})
    op.drop_table("work_procedure_confirmations")
    op.drop_table("work_procedures")
