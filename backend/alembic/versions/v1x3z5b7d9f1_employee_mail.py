"""Mail to employees (owner 2026-10-27): saved templates, the files taken from the computer for them, and the first template —
the welcome mail with the service-site login details (docs/EMPLOYEE_MAIL.md).

Revision ID: v1x3z5b7d9f1
Revises: u0w2y4a6c8e0
Create Date: 2026-10-27
"""
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "v1x3z5b7d9f1"
down_revision = "u0w2y4a6c8e0"
branch_labels = None
depends_on = None

WELCOME_SUBJECT = "פרטי כניסה לאתר השירות של Cloudapps"
WELCOME_BODY = (
    "<p>שלום {name}</p>"
    "<p>להלן פרטי הכניסה לאתר השירות של חברת קומפיוסנטר Cloudapps</p>"
    '<p>לכניסה למערכת: <a href="https://scall.cloudapps.co.il">https://scall.cloudapps.co.il</a></p>'
    "<p>שם משתמש:<br>{mail}</p>"
    "<p>סיסמא:<br>{password}</p>"
    "<p>באתר השירות ניתן לפתוח קריאות שירות ולהתעדכן בקריאות פתוחות שלכם</p>"
    "<p>מצורפים למייל זה מדריך לשימוש באתר השירות ומדריך לפתיחת קריאת שירות באמצעות ה whatsapp</p>"
    "<p>לשירותכם<br>צוות Cloudapps</p>"
)


def upgrade() -> None:
    t = op.create_table(
        "employee_mail_templates",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False, server_default=""),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("attachments", JSONB, nullable=False, server_default="[]"),
        sa.Column("created_by", sa.String(150)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(150)), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "employee_mail_files",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("mime", sa.String(120)),
        sa.Column("size", sa.Integer, nullable=False, server_default="0"), sa.Column("data", sa.LargeBinary, nullable=False),
        sa.Column("created_by", sa.String(150)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.bulk_insert(t, [{"id": uuid.uuid4(), "name": "מייל קבלת פנים — פרטי כניסה לאתר השירות", "subject": WELCOME_SUBJECT, "body": WELCOME_BODY,
                        "attachments": [], "created_by": "system", "updated_by": "system"}])


def downgrade() -> None:
    op.drop_table("employee_mail_files")
    op.drop_table("employee_mail_templates")
