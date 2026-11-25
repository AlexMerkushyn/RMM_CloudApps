"""«קריאות שירות» (owner 2026-11-25): the lab's steps — «התקבל» → «הכנה / תיקון» → (optionally «ממתין לחלקים / ספק» or
«מעבדה חיצונית») → «מוכן להחזרה». «בתיקון» (repair) is gone: its open jobs continue in «הכנה / תיקון» (diagnosis).
Only data — the step is a String(16); the labels live in settings.LAB_STEPS.

Revision ID: p3s5u7w9y1a3
Revises: n2q4s6u8w0y2
Create Date: 2026-11-25
"""
from alembic import op

revision = "p3s5u7w9y1a3"
down_revision = "n2q4s6u8w0y2"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE svc_lab_jobs SET step = 'diagnosis' WHERE step = 'repair'")


def downgrade():
    # «מעבדה חיצונית» did not exist before — such jobs go back to «בתיקון»
    op.execute("UPDATE svc_lab_jobs SET step = 'repair' WHERE step = 'external'")
