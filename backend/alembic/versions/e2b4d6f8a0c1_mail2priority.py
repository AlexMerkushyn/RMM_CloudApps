"""Mail2Priority module: settings row and the processed-emails journal

Revision ID: e2b4d6f8a0c1
Revises: d1a3c5e7f9b2
Create Date: 2026-09-29
"""
from alembic import op
import sqlalchemy as sa

revision = "e2b4d6f8a0c1"
down_revision = "d1a3c5e7f9b2"
branch_labels = None
depends_on = None

DEFAULT_EXT = ("pdf, doc, docx, xls, xlsx, csv, txt, ppt, pptx, jpg, jpeg, png, gif, bmp, tif, tiff, heic, "
               "zip, rar, 7z, eml, msg")


def upgrade():
    op.create_table(
        "m2p_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("priority_base_url", sa.String(), nullable=False, server_default=""),
        sa.Column("priority_api_user", sa.String(), nullable=False, server_default=""),
        sa.Column("priority_api_pass_enc", sa.LargeBinary(), nullable=True),
        sa.Column("imap_server", sa.String(), nullable=False, server_default=""),
        sa.Column("imap_port", sa.Integer(), nullable=False, server_default="993"),
        sa.Column("imap_email", sa.String(), nullable=False, server_default=""),
        sa.Column("imap_password_enc", sa.LargeBinary(), nullable=True),
        sa.Column("imap_folder", sa.String(), nullable=False, server_default="INBOX"),
        sa.Column("scan_since", sa.Date(), nullable=True),
        sa.Column("poll_interval_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("attachments_restrict_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("attachments_allowed_ext", sa.String(), nullable=False, server_default=DEFAULT_EXT),
        sa.Column("attachments_max_mb", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("autoreply_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("autoreply_from_name", sa.String(), nullable=False, server_default=""),
        sa.Column("autoreply_subject", sa.String(), nullable=False, server_default=""),
        sa.Column("autoreply_body", sa.Text(), nullable=False, server_default=""),
        sa.Column("autoreply_attachment_name", sa.String(), nullable=True),
        sa.Column("autoreply_attachment_data", sa.LargeBinary(), nullable=True),
        sa.Column("smtp_server", sa.String(), nullable=False, server_default=""),
        sa.Column("smtp_port", sa.Integer(), nullable=False, server_default="587"),
        sa.Column("smtp_security", sa.String(), nullable=False, server_default="starttls"),
        sa.Column("smtp_user", sa.String(), nullable=False, server_default=""),
        sa.Column("smtp_password_enc", sa.LargeBinary(), nullable=True),
        sa.Column("is_mock_mode", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "m2p_processed_emails",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("message_id", sa.String(512), nullable=False),
        sa.Column("sender", sa.String(320), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("action", sa.String(20), nullable=True),
        sa.Column("ticket_no", sa.String(16), nullable=True),
        sa.Column("custname", sa.String(16), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=True),
        sa.Column("create_attempted_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("is_form", sa.Boolean(), nullable=True),
        sa.Column("form_source", sa.String(20), nullable=True),
        sa.Column("candidates", sa.Text(), nullable=True),
        sa.Column("chosen_custname", sa.String(16), nullable=True),
        sa.Column("autoreply_status", sa.String(10), nullable=True),
        sa.Column("autoreply_to", sa.String(320), nullable=True),
        sa.Column("autoreply_at", sa.DateTime(), nullable=True),
        sa.Column("autoreply_note", sa.Text(), nullable=True),
        sa.Column("folder", sa.String(255), nullable=True),
        sa.Column("uidvalidity", sa.BigInteger(), nullable=True),
        sa.Column("uid", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_m2p_processed_emails_message_id", "m2p_processed_emails", ["message_id"], unique=True)
    op.create_index("ix_m2p_processed_emails_uid", "m2p_processed_emails", ["uid"])
    op.create_index("ix_m2p_processed_emails_updated_at", "m2p_processed_emails", ["updated_at"])


def downgrade():
    op.drop_table("m2p_processed_emails")
    op.drop_table("m2p_settings")
