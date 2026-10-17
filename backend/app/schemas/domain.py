from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field, model_validator
from uuid import UUID


# Domain Schemas
class DomainBase(BaseModel):
    url: str


class DomainCreate(BaseModel):
    urls: List[str] = Field(max_length=2000)


class DomainUpdate(BaseModel):
    url: Optional[str] = None


class DomainResponse(DomainBase):
    id: UUID
    ssl_expiry_date: Optional[datetime] = None
    domain_expiry_date: Optional[datetime] = None
    registrar_name: Optional[str] = None
    last_check_at: Optional[datetime] = None
    last_check_status: str
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    ssl_host: Optional[str] = None
    ssl_status: Optional[str] = None
    ssl_issuer: Optional[str] = None
    ssl_checked_at: Optional[datetime] = None
    registration_checked_at: Optional[datetime] = None
    registrant_name: Optional[str] = None
    dns_provider: Optional[str] = None
    mail_provider: Optional[str] = None
    health: Optional[str] = None
    health_counts: Optional[dict] = None
    last_scan_at: Optional[datetime] = None
    scan_status: str = "idle"
    scan_error: Optional[str] = None
    score: Optional[int] = None
    top_issue: Optional[str] = None
    summary: Optional[dict] = None
    company_id: Optional[UUID] = None
    company: Optional[str] = None
    company_suggestion: Optional[dict] = None
    finding_overrides: Optional[dict] = None    # a person's word on findings (services/domain_overrides.py)
    mail_mutes: Optional[dict] = None           # e-mails not to send

    class Config:
        from_attributes = True


class SkippedDomain(BaseModel):
    url: str
    reason: str


class DomainCreateResult(BaseModel):
    created: List[DomainResponse]
    skipped: List[SkippedDomain]


class ScanSummary(BaseModel):
    id: UUID
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    trigger: str
    health: Optional[str] = None
    counts: Optional[dict] = None
    error: Optional[str] = None

    class Config:
        from_attributes = True


class ScanDetail(ScanSummary):
    result: Optional[dict] = None


class ChangeResponse(BaseModel):
    id: UUID
    domain_id: UUID
    scan_id: Optional[UUID] = None
    detected_at: datetime
    category: str
    kind: str
    subject: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    severity: str
    notified: bool
    domain_url: Optional[str] = None
    mute_key: Optional[str] = None          # «ביטול התראה» for this record (services/domain_overrides.change_key)

    @model_validator(mode="after")
    def _key(self):
        from app.services.domain_overrides import change_key
        self.mute_key = change_key(self.category, self.subject or "")
        return self

    class Config:
        from_attributes = True


class NotificationLogResponse(BaseModel):
    id: UUID
    recipient_email: str
    notification_type: Optional[str] = None
    sent_at: Optional[datetime] = None
    status: Optional[str] = None

    class Config:
        from_attributes = True


# Recipient Schemas
class RecipientBase(BaseModel):
    email: str


class RecipientCreate(RecipientBase):
    pass


class RecipientResponse(RecipientBase):
    id: UUID
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# Integration Schemas
class IntegrationCreate(BaseModel):
    provider: str
    name: str = Field(min_length=1, max_length=100)
    secret: str = Field(min_length=1, max_length=2000)
    enabled: bool = True
    config: dict[str, Any] = {}


class IntegrationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    secret: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    enabled: Optional[bool] = None
    config: Optional[dict[str, Any]] = None


class IntegrationResponse(BaseModel):
    id: UUID
    provider: str
    name: str
    enabled: bool
    has_secret: bool
    config: dict
    last_test_at: Optional[datetime] = None
    last_test_ok: Optional[bool] = None
    last_test_message: Optional[str] = None


class CloudflareImport(BaseModel):
    integration_id: UUID
    zones: List[str] = Field(max_length=2000)
