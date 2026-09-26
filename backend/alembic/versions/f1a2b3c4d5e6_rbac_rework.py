"""RBAC rework: flat permission catalog, superuser flag, token versions, audit details

- user_groups.permissions: legacy tree -> flat {key: level} (old value kept in legacy_permissions)
- user_groups.is_superuser (Creator), system group "ללא הרשאות" for users without a group
- users.group_id NOT NULL, users.token_version, lower-case usernames/emails (case-insensitive unique)
- audit_logs.details
- FKs from audit_logs / company_notes / article_attachments to users: ON DELETE SET NULL

Revision ID: f1a2b3c4d5e6
Revises: e9e815634f18
Create Date: 2026-09-26
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f1a2b3c4d5e6"
down_revision = "e9e815634f18"
branch_labels = None
depends_on = None

NO_ACCESS_GROUP = "ללא הרשאות"

# Frozen copy of the catalog as of this migration (app/core/permissions.py may change later)
_LEVELS = {"none": 0, "read": 1, "write": 2}
_KEYS = {
    # key: (legacy path or None, allowed levels)
    "companies": ("management", ("none", "read", "write")),
    "portfolio.home": ("portfolio.home", ("none", "read", "write")),
    "portfolio.employees": ("portfolio.employees", ("none", "read", "write")),
    "portfolio.kb": ("portfolio.kb", ("none", "read", "write")),
    "portfolio.notes": ("portfolio", ("none", "read", "write")),
    "portfolio.network_map": ("portfolio.network_map", ("none", "read", "write")),
    "portfolio.diagram": ("portfolio.diagram", ("none", "read", "write")),
    "tickets.submit": ("open_ticket", ("none", "read", "write")),
    "tickets.forms": ("management", ("none", "write")),
    "domains": ("domain_tracking", ("none", "read", "write")),
    "kms.general": ("internal_kms", ("none", "read", "write")),
    "users": ("users", ("none", "read", "write")),
    "users.groups": (None, ("none", "read", "write")),     # was implied by management:write; now explicit
    "users.audit": ("users", ("none", "read")),
    "system.smtp": ("management", ("none", "read", "write")),
    "system.modules": (None, ("none", "write")),           # same
    "system.backup": ("management", ("none", "read", "write")),
}


def _legacy_resolve(permissions, path):
    current = permissions
    found = "none"
    if isinstance(current, dict):
        found = current.get("_access", "none")
    elif isinstance(current, str):
        found = current
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            value = current.get("_access") if isinstance(current, dict) else current
            if isinstance(value, str) and value != "inherit":
                found = value
        else:
            break
    return found if found in _LEVELS else "none"


def _convert(legacy):
    out = {}
    for key, (source, allowed) in _KEYS.items():
        level = _legacy_resolve(legacy or {}, source) if source else "none"
        if key == "users.audit":
            level = "read" if level == "write" else "none"   # the audit log required users:write
        if level not in allowed:
            level = "write" if level == "write" and "write" in allowed else "none"
        out[key] = level
    return out


def upgrade():
    conn = op.get_bind()

    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("user_groups", sa.Column("is_superuser", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("user_groups", sa.Column("legacy_permissions", postgresql.JSONB(), nullable=True))
    op.add_column("audit_logs", sa.Column("details", postgresql.JSONB(), nullable=True))

    # Permissions: tree -> flat catalog
    for gid, name, perms in conn.execute(sa.text("SELECT id, name, permissions FROM user_groups")).fetchall():
        conn.execute(
            sa.text("UPDATE user_groups SET legacy_permissions = CAST(:old AS jsonb), permissions = CAST(:new AS jsonb) WHERE id = :id"),
            {"old": json.dumps(perms or {}), "new": json.dumps(_convert(perms)), "id": gid},
        )
    conn.execute(sa.text("UPDATE user_groups SET is_superuser = true, is_system = true WHERE name = 'Creator'"))

    # Users without a group get an explicit "no access" group; group becomes mandatory
    no_access = conn.execute(sa.text("SELECT id FROM user_groups WHERE name = :n"), {"n": NO_ACCESS_GROUP}).scalar()
    if not no_access:
        no_access = uuid.uuid4()
        conn.execute(
            sa.text("INSERT INTO user_groups (id, name, is_system, is_superuser, permissions) "
                    "VALUES (:id, :n, true, false, CAST(:p AS jsonb))"),
            {"id": no_access, "n": NO_ACCESS_GROUP, "p": json.dumps({k: "none" for k in _KEYS})},
        )
    conn.execute(sa.text("UPDATE users SET group_id = :g WHERE group_id IS NULL"), {"g": no_access})
    op.alter_column("users", "group_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    # Case-insensitive usernames and emails
    for column in ("username", "email"):
        dup = conn.execute(sa.text(
            f"SELECT lower({column}) FROM users GROUP BY lower({column}) HAVING count(*) > 1"
        )).fetchall()
        if dup:
            raise RuntimeError(f"Users differ only by case in {column}: {[d[0] for d in dup]}. Rename them first.")
        conn.execute(sa.text(f"UPDATE users SET {column} = lower(trim({column}))"))
    op.create_index("ix_users_username_lower", "users", [sa.text("lower(username)")], unique=True)
    op.create_index("ix_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    # Deleting a user must not fail on (or delete) their history
    for table, column in (("audit_logs", "user_id"), ("company_notes", "created_by"), ("article_attachments", "uploaded_by")):
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")
        op.create_foreign_key(f"{table}_{column}_fkey", table, "users", [column], ["id"], ondelete="SET NULL")


def downgrade():
    conn = op.get_bind()
    for table, column in (("audit_logs", "user_id"), ("company_notes", "created_by"), ("article_attachments", "uploaded_by")):
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")
        op.create_foreign_key(f"{table}_{column}_fkey", table, "users", [column], ["id"])
    op.drop_index("ix_users_email_lower", table_name="users")
    op.drop_index("ix_users_username_lower", table_name="users")
    op.alter_column("users", "group_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    conn.execute(sa.text("UPDATE user_groups SET permissions = legacy_permissions WHERE legacy_permissions IS NOT NULL"))
    op.drop_column("audit_logs", "details")
    op.drop_column("user_groups", "legacy_permissions")
    op.drop_column("user_groups", "is_superuser")
    op.drop_column("users", "token_version")
