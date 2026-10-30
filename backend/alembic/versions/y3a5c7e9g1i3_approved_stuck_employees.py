"""employees that M365 / AD brought, were added to «עובדים» while the company had no Priority and then lost their place when the
company was connected to Priority (the local approval cleared the mark, the tab could not offer them, «עובדים» hides them):
mark them approved — they are back on «עובדים» waiting for «עדכון ב-Priority» (nothing is sent by this migration).

Revision ID: y3a5c7e9g1i3
Revises: x2z4b6d8f0h2
"""
import sqlalchemy as sa
from alembic import op

revision = "y3a5c7e9g1i3"
down_revision = "x2z4b6d8f0h2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    rows = op.get_bind().execute(sa.text(
        "UPDATE employees SET m365_pending = jsonb_build_object('approved', jsonb_build_object('by', 'תיקון מערכת', "
        "'at', to_char(now() AT TIME ZONE 'utc', 'YYYY-MM-DD\"T\"HH24:MI:SS\"+00:00\"'))) "
        "WHERE source IN ('m365', 'ad') AND m365_pending IS NULL AND COALESCE(priority_key->>'NAME', '') = '' "
        "AND terminated_date IS NULL AND hidden_at IS NULL AND delete_due_at IS NULL RETURNING id")).fetchall()
    print(f"employees: {len(rows)} imported people without a Priority contact and without a mark marked «approved» (back on «עובדים»)")


def downgrade() -> None:
    pass        # the mark is harmless
