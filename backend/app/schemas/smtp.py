from pydantic import BaseModel, ConfigDict, EmailStr
from uuid import UUID
from typing import Optional

class SmtpConfigBase(BaseModel):
    host: str
    port: int
    username: str
    use_tls: bool = True
    verify_certs: bool = True
    sender_email: EmailStr
    recipients: Optional[str] = None

class SmtpConfigCreate(SmtpConfigBase):
    password: str 

class SmtpConfigUpdate(BaseModel):
    host: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None # Optional update
    use_tls: Optional[bool] = None
    verify_certs: Optional[bool] = None
    sender_email: Optional[EmailStr] = None
    recipients: Optional[str] = None

class SmtpConfigRead(SmtpConfigBase):
    id: UUID
    company_id: Optional[UUID]
    is_password_set: bool = True # Flag to indicate password exists without showing it

    model_config = ConfigDict(from_attributes=True)
