"""
Mail2Priority (docs/mail2priority/PLAN.md): IMAP mailbox → Priority service calls.

Mail2PrioritySettings holds one row (id=1). Passwords are Fernet-encrypted with the portal key
(app.core.security.encrypt_password) and never returned by the API.

Mail2PriorityEmail is the log of processed emails (deduplication by Message-ID).
Column types are portable on purpose: the routing tests run the worker against in-memory SQLite.
"""
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, Integer, LargeBinary, String, Text

from app.models.base import Base
from app.services.mail2priority.auto_reply import DEFAULT_BODY as AUTOREPLY_DEFAULT_BODY
from app.services.mail2priority.auto_reply import DEFAULT_SUBJECT as AUTOREPLY_DEFAULT_SUBJECT


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


DEFAULT_ALLOWED_EXTENSIONS = (
    "pdf, doc, docx, xls, xlsx, csv, txt, ppt, pptx, jpg, jpeg, png, gif, bmp, tif, tiff, heic, "
    "zip, rar, 7z, eml, msg"
)


class Mail2PrioritySettings(Base):
    __tablename__ = "m2p_settings"

    id = Column(Integer, primary_key=True, default=1)

    # Priority OData API, base URL like https://host/ODATA/Priority/tabula.ini/compuc/
    priority_base_url = Column(String, default="", nullable=False)
    priority_api_user = Column(String, default="", nullable=False)
    priority_api_pass_enc = Column(LargeBinary, nullable=True)

    # IMAP mailbox
    imap_server = Column(String, default="", nullable=False)
    imap_port = Column(Integer, default=993, nullable=False)
    imap_email = Column(String, default="", nullable=False)
    imap_password_enc = Column(LargeBinary, nullable=True)
    imap_folder = Column(String, default="INBOX", nullable=False)
    # Emails received before this date are not processed (no tickets for the whole mailbox history)
    scan_since = Column(Date, nullable=True)

    poll_interval_seconds = Column(Integer, default=60, nullable=False)

    # Attach only files with these extensions (comma-separated, no dot) when the restriction is on
    attachments_restrict_enabled = Column(Boolean, default=False, nullable=False)
    attachments_allowed_ext = Column(String, default=DEFAULT_ALLOWED_EXTENSIONS, nullable=False)
    attachments_max_mb = Column(Integer, default=5, nullable=False)

    # Auto-reply to the customer after a new ticket
    autoreply_enabled = Column(Boolean, default=False, nullable=False)
    autoreply_from_name = Column(String, default="", nullable=False)
    autoreply_subject = Column(String, default=AUTOREPLY_DEFAULT_SUBJECT, nullable=False)
    autoreply_body = Column(Text, default=AUTOREPLY_DEFAULT_BODY, nullable=False)
    autoreply_attachment_name = Column(String, nullable=True)
    autoreply_attachment_data = Column(LargeBinary, nullable=True)
    autoreply_daily_limit = Column(Integer, default=3, server_default="3", nullable=False)   # per recipient per 24 h; 0 = no limit

    # SMTP for the auto-reply; empty server/user/password = same as IMAP (the same Exchange mailbox)
    smtp_server = Column(String, default="", nullable=False)
    smtp_port = Column(Integer, default=587, nullable=False)
    smtp_security = Column(String, default="starttls", nullable=False)   # starttls | ssl | none
    smtp_user = Column(String, default="", nullable=False)
    smtp_password_enc = Column(LargeBinary, nullable=True)

    # «שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28): one address or «@domain» per line — never a new ticket (ignore.py)
    ignored_senders = Column(Text, default="", server_default="", nullable=False)

    # MOCK: no requests to Priority, the payload is logged and SC99999999 is returned
    is_mock_mode = Column(Boolean, default=True, nullable=False)

    # Scanning paused from the panel (not in the original): no scheduled or manual passes until resumed
    scanning_enabled = Column(Boolean, default=True, nullable=False)
    scanning_paused_at = Column(DateTime, nullable=True)
    scanning_paused_by = Column(String(150), nullable=True)

    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class Mail2PriorityEmail(Base):
    """
    status: pending | priority_done (Priority step done, IMAP move not yet; ticket_created is the
    legacy name) | done.
    action: ticket_created | reply_added | no_client | many_companies | error | skipped | not_found
    candidates: JSON list [{"custname", "custdes", "contact"}] for a Many Companies choice;
    chosen_custname: the company a technician picked for THIS email only.
    uid/uidvalidity/folder: emails with a known UID and status=done are not downloaded again.
    """
    __tablename__ = "m2p_processed_emails"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(String(512), unique=True, index=True, nullable=False)
    sender = Column(String(320), default="")
    subject = Column(Text, default="")
    status = Column(String(20), default="pending")
    action = Column(String(20), nullable=True)
    ticket_no = Column(String(16), nullable=True)
    custname = Column(String(16), nullable=True)
    attempts = Column(Integer, default=0)
    # UTC time of the first ticket POST: finds a ticket whose response was lost (find_recent_ticket)
    create_attempted_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    is_form = Column(Boolean, default=False)
    form_source = Column(String(20), nullable=True)   # wix | shidurit
    candidates = Column(Text, nullable=True)
    chosen_custname = Column(String(16), nullable=True)
    autoreply_status = Column(String(10), nullable=True)   # sent | skipped | error | mock
    autoreply_to = Column(String(320), nullable=True)
    autoreply_at = Column(DateTime, nullable=True)
    autoreply_note = Column(Text, nullable=True)
    folder = Column(String(255), nullable=True)
    uidvalidity = Column(BigInteger, nullable=True)   # IMAP UIDs are unsigned 32-bit
    uid = Column(BigInteger, nullable=True, index=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, index=True)
