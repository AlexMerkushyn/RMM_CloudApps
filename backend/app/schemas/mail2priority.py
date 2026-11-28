"""
app/schemas/mail2priority.py — Pydantic schemas of the Mail2Priority API (routers/mail2priority.py).

Split into:
  - SettingsIn:  what the frontend sends (passwords as plain text or "***")
  - SettingsOut: what is returned to the frontend (passwords are masked)

  - ProcessedEmailOut: a record of the processed-emails log

Routing business logic: docs/mail2priority/PLAN.md.
"""
import json
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator, model_validator


class SettingsIn(BaseModel):
    """
    Schema of the incoming POST /api/mail2priority/settings request.
    Passwords arrive as plain text and are encrypted before saving.
    If the user did not change a password, the frontend sends an empty string,
    and the old encrypted value is kept.
    """

    # ─── Priority API ─────────────────────────────────────────────────────────
    # The shared Priority connection has its own page since 2026-10-09 (routers/priority_connection.py):
    # None = keep (the Mail2Priority form no longer sends these)
    priority_base_url: str | None = Field(default=None, description="URL Priority ODATA API")
    priority_api_user: str | None = Field(default=None, description="Priority login")
    # Empty string = "keep the current password"
    priority_api_pass: str = Field(default="", description="Priority password (plain)")

    # ─── IMAP ─────────────────────────────────────────────────────────────────
    imap_server: str = Field(default="", description="IMAP server")
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_email: str = Field(default="", description="Email address to monitor")
    imap_password: str = Field(default="", description="IMAP password (plain)")
    imap_folder: str = Field(default="INBOX")
    scan_since: date | None = Field(default=None, description="Do not process emails before this date")

    # ─── Logic ────────────────────────────────────────────────────────────────
    # The fallback customer was REMOVED. If the email is not found in PHONEBOOK, no ticket is created.
    poll_interval_seconds: int = Field(default=60, ge=10, le=86400)
    is_mock_mode: bool | None = Field(default=None)     # None = keep (the shared Priority connection's MOCK)

    # ─── Attachments ──────────────────────────────────────────────────────────
    attachments_restrict_enabled: bool = Field(default=False)
    attachments_allowed_ext: str = Field(default="", max_length=2000)
    attachments_max_mb: int = Field(default=5, ge=1, le=100)

    # ─── Auto-reply ───────────────────────────────────────────────────────────
    autoreply_enabled: bool = Field(default=False)
    autoreply_from_name: str = Field(default="", max_length=100)
    autoreply_subject: str = Field(default="", max_length=300)
    autoreply_body: str = Field(default="", max_length=20000)
    autoreply_daily_limit: int = Field(default=3, ge=0, le=1000, description="Auto-replies per recipient per 24 h; 0 = no limit")
    smtp_server: str = Field(default="", description="Empty = same as IMAP")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: str = Field(default="starttls", pattern="^(starttls|ssl|none)$")
    smtp_user: str = Field(default="", description="Empty = same as IMAP")
    smtp_password: str = Field(default="", description="Empty = keep unchanged")

    # «שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28): one address or «@domain» per line; None = keep
    ignored_senders: str | None = Field(default=None, max_length=20000)

    @field_validator("ignored_senders")
    @classmethod
    def normalize_ignored(cls, v: str | None) -> str | None:
        if v is None:
            return None
        from app.services.mail2priority.ignore import parse
        rules, bad = parse(v)
        if bad:
            raise ValueError("כתובת לא תקינה ברשימת ההתעלמות: " + ", ".join(bad[:5]) + " — כתובת מלאה או ‎@domain‎")
        return "\n".join(rules)

    @model_validator(mode="after")
    def autoreply_text_required_when_enabled(self):
        if self.autoreply_enabled and not (self.autoreply_subject.strip() and self.autoreply_body.strip()):
            raise ValueError("יש למלא נושא ותוכן למענה האוטומטי")
        return self

    @field_validator("attachments_allowed_ext")
    @classmethod
    def normalize_extensions(cls, v: str) -> str:
        from app.services.mail2priority.mail_worker import parse_allowed_extensions
        return ", ".join(parse_allowed_extensions(v))

    @model_validator(mode="after")
    def extensions_required_when_enabled(self):
        if self.attachments_restrict_enabled and not self.attachments_allowed_ext:
            raise ValueError("יש לציין לפחות סיומת אחת של קבצים מותרים")
        return self

    @field_validator("priority_base_url")
    @classmethod
    def normalize_base_url(cls, v: str) -> str:
        """Ensures the URL ends with '/'."""
        v = v.strip()
        if v and not v.endswith("/"):
            v += "/"
        return v


class SettingsOut(BaseModel):
    """
    Schema of the outgoing GET /api/mail2priority/settings response.
    Passwords are NEVER returned in plain text.
    The *_is_set flag shows whether a password is set.
    """

    priority_base_url: str
    priority_api_user: str
    priority_api_pass_is_set: bool  # True if the password is saved in the DB

    imap_server: str
    imap_port: int
    imap_email: str
    imap_password_is_set: bool  # True if the password is saved in the DB
    imap_folder: str
    scan_since: date | None

    poll_interval_seconds: int
    is_mock_mode: bool
    attachments_restrict_enabled: bool
    attachments_allowed_ext: str
    attachments_max_mb: int

    autoreply_enabled: bool
    autoreply_from_name: str
    autoreply_subject: str
    autoreply_body: str
    autoreply_daily_limit: int
    autoreply_attachment_name: str | None
    autoreply_attachment_size: int
    smtp_server: str
    smtp_port: int
    smtp_security: str
    smtp_user: str
    smtp_password_is_set: bool
    ignored_senders: str = ""

    model_config = {"from_attributes": True}


class WorkerStatusOut(BaseModel):
    """Status and log of the last worker run."""

    is_running: bool
    last_run_at: str | None
    last_run_status: str | None  # "success" | "partial" | "error" | None
    last_run_log: str | None
    processed_count: int
    error_count: int
    is_mock_mode: bool = True   # for the MOCK / LIVE badge (the original read it from /api/settings)
    scanning_enabled: bool = True
    scanning_paused_at: datetime | None = None
    scanning_paused_by: str | None = None


class ChooseCustomerIn(BaseModel):
    """Company chosen by the technician for a Many Companies email."""

    custname: str = Field(min_length=1, max_length=16)


class ProcessedEmailOut(BaseModel):
    """A record of the processed-emails log."""

    id: int
    message_id: str
    sender: str
    subject: str
    status: str
    action: str | None
    ticket_no: str | None
    custname: str | None
    attempts: int
    error: str | None
    is_form: bool
    form_source: str | None
    candidates: list[dict] | None = None
    chosen_custname: str | None = None
    autoreply_status: str | None = None
    autoreply_to: str | None = None
    autoreply_note: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    @field_validator("candidates", mode="before")
    @classmethod
    def parse_candidates(cls, v):
        """The list is stored in the DB as a JSON string."""
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return None
        return v


class AutoReplyTestIn(BaseModel):
    to: str = Field(..., max_length=320)


class ImportIn(BaseModel):
    token: str


# ─── Connection tests of the settings page: typed values, an empty password = the stored one ───
class PriorityTestIn(BaseModel):
    priority_base_url: str = Field(default="", max_length=500)
    priority_api_user: str = Field(default="", max_length=200)
    priority_api_pass: str = Field(default="", max_length=500)


class ImapTestIn(BaseModel):
    imap_server: str = Field(default="", max_length=255)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_email: str = Field(default="", max_length=320)
    imap_password: str = Field(default="", max_length=500)
    imap_folder: str = Field(default="INBOX", max_length=255)
    scan_since: date | None = None


class SmtpTestIn(ImapTestIn):
    smtp_server: str = Field(default="", max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: str = Field(default="starttls", pattern="^(starttls|ssl|none)$")
    smtp_user: str = Field(default="", max_length=320)
    smtp_password: str = Field(default="", max_length=500)
    autoreply_from_name: str = Field(default="", max_length=100)


class CheckOut(BaseModel):
    ok: bool
    message: str
    details: list[str] = []
