"""notes board: three colors only — the site's green / yellow / red (owner's rule 2026-10-09); old colors → the nearest

Revision ID: i0k2m4o6q8s0
Revises: h9j1l3n5p7r9
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op

revision = "i0k2m4o6q8s0"
down_revision = "h9j1l3n5p7r9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE company_notes SET color = '#69F0AE' WHERE lower(color) IN ('#ccff90', '#69f0ae')")
    op.execute("UPDATE company_notes SET color = '#FF8A80' WHERE lower(color) IN ('#ff80ab', '#ff8a80')")
    op.execute("UPDATE company_notes SET color = '#FFD54F' WHERE color IS NULL OR lower(color) NOT IN ('#69f0ae', '#ff8a80')")


def downgrade() -> None:
    pass        # the old colors are not restored (the mapping is many-to-one)
