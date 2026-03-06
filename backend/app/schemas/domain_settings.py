from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel
from uuid import UUID


# Settings Schemas
class SettingsBase(BaseModel):
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    sender_email: Optional[str] = None
    email_template: Optional[str] = None
    notify_days_before: List[int] = [1, 2, 7]


class SettingsUpdate(SettingsBase):
    smtp_password: Optional[str] = None


class SettingsResponse(SettingsBase):
    id: UUID
    updated_at: datetime

    class Config:
        from_attributes = True
