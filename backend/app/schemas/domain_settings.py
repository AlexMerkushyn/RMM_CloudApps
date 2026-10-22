from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator
from uuid import UUID


class SettingsUpdate(BaseModel):
    smtp_source: Optional[str] = Field(default=None, pattern="^(module|system)$")
    smtp_host: Optional[str] = Field(default=None, max_length=255)
    smtp_port: Optional[int] = Field(default=None, ge=1, le=65535)
    smtp_username: Optional[str] = Field(default=None, max_length=255)
    # None = keep the stored password, "" = remove it
    smtp_password: Optional[str] = Field(default=None, max_length=500)
    sender_email: Optional[str] = Field(default=None, max_length=255)
    email_template: Optional[str] = Field(default=None, max_length=50_000)
    notify_days_before: Optional[List[int]] = None
    notify_types: Optional[dict[str, bool]] = None
    sources: Optional[dict[str, bool]] = None
    digest_enabled: Optional[bool] = None
    digest_hour: Optional[int] = Field(default=None, ge=0, le=23)
    auto_add: Optional[bool] = None
    auto_exclude: Optional[List[str]] = None

    @field_validator("auto_exclude")
    @classmethod
    def _exclude(cls, v):
        if v is None:
            return v
        out = []
        for x in v:
            x = str(x or "").strip().lower().removeprefix("*").removeprefix("http://").removeprefix("https://").strip("/")
            if x and x not in out:
                if len(x) > 100 or not all(ch.isalnum() or ch in ".-" for ch in x):
                    raise ValueError(f"ערך לא תקין: {x}")
                out.append(x)
        if len(out) > 200:
            raise ValueError("עד 200 ערכים")
        return out

    @field_validator("notify_days_before")
    @classmethod
    def _days(cls, v):
        if v is None:
            return v
        if len(v) > 12 or any(d < 0 or d > 365 for d in v):
            raise ValueError("ימי התראה: עד 12 ערכים בין 0 ל-365")
        return sorted(set(v), reverse=True)


class SettingsResponse(BaseModel):
    id: Optional[UUID] = None
    smtp_source: str = "module"
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    has_password: bool = False
    sender_email: Optional[str] = None
    email_template: Optional[str] = None
    default_template: str = ""
    notify_days_before: List[int] = [7, 2, 1]
    notify_types: dict[str, bool] = {}
    sources: dict[str, bool] = {}
    system_smtp_configured: bool = False
    updated_at: Optional[datetime] = None
    digest_enabled: bool = True
    digest_hour: int = 8
    digest_last_at: Optional[datetime] = None
    auto_add: bool = True
    auto_exclude: List[str] = []
