from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel
from uuid import UUID


# Domain Schemas
class DomainBase(BaseModel):
    url: str


class DomainCreate(BaseModel):
    urls: List[str]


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
