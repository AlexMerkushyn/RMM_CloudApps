"""System SMTP and per-company ticket mail («ניהול» → «דואר יוצא», services/system_mail.py)."""
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

Security = Literal["starttls", "ssl", "none"]


class SmtpServerIn(BaseModel):
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(587, ge=1, le=65535)
    security: Security = "starttls"
    username: Optional[str] = Field(None, max_length=255)
    password: Optional[str] = Field(None, max_length=500)   # empty = keep the stored one
    clear_password: bool = False                            # relay without login
    verify_certs: bool = True
    sender_email: EmailStr
    sender_name: Optional[str] = Field(None, max_length=120)
    recipients: Optional[str] = Field(None, max_length=2000)


class SmtpServerOut(BaseModel):
    configured: bool
    id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    host: Optional[str] = None
    port: Optional[int] = None
    security: Security = "starttls"
    username: Optional[str] = None
    is_password_set: bool = False
    verify_certs: bool = True
    sender_email: Optional[str] = None
    sender_name: Optional[str] = None
    recipients: Optional[str] = None


class SmtpTestIn(BaseModel):
    """A test with the values typed in the form (not saved yet); the stored password is used when empty."""
    server: Optional[SmtpServerIn] = None
    to: Optional[EmailStr] = None   # default: the current user's address


class MailUsage(BaseModel):
    key: str
    label: str
    source: str


class MailOverview(BaseModel):
    system: SmtpServerOut
    usage: List[MailUsage]
