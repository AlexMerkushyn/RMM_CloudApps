"""Folder trees without loops (2026-10-09): folders saved before the parent check (`knowledge._check_parent`) could be their
own parent (two «test» folders of one company on production) — deleting them failed with CircularDependencyError.
Every loop in kb_folders / kms_folders is cut (the folder where it closes goes to the top level) and a folder may no
longer be its own parent (CHECK).

Revision ID: n5p7r9t1v3x5
Revises: m4o6q8s0u2w4
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op

revision = "n5p7r9t1v3x5"
down_revision = "m4o6q8s0u2w4"
branch_labels = None
depends_on = None

TABLES = ("kb_folders", "kms_folders")


def _cut_loops(conn, table: str) -> None:
    parents = {fid: pid for fid, pid in conn.execute(sa.text(f"SELECT id, parent_id FROM {table}")).all()}
    done: set = set()
    for start in parents:
        path, node = [], start
        while node is not None and node not in done and node not in path:
            path.append(node)
            node = parents.get(node)
        if node is not None and node in path:          # the chain closed on itself: the last folder before the loop's start
            last = path[-1]
            conn.execute(sa.text(f"UPDATE {table} SET parent_id = NULL WHERE id = :id"), {"id": last})
            parents[last] = None
        done.update(path)


def upgrade() -> None:
    conn = op.get_bind()
    for t in TABLES:
        _cut_loops(conn, t)
        op.create_check_constraint(f"ck_{t}_not_own_parent", t, "parent_id IS NULL OR parent_id <> id")


def downgrade() -> None:
    for t in TABLES:
        op.drop_constraint(f"ck_{t}_not_own_parent", t, type_="check")
