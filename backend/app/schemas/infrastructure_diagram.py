from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from uuid import UUID


class DiagramCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    company_id: UUID
    # Optional initial document (import of a .drawio file); empty diagram otherwise
    xml: Optional[str] = None


class DiagramUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    xml: Optional[str] = None
    preview_svg: Optional[str] = None
    # Required with `xml`: the version the client edited; a mismatch returns 409
    base_version: Optional[int] = None


class DiagramRead(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    xml: str
    version: int
    has_preview: bool = False
    updated_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DiagramListItem(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    version: int
    has_preview: bool
    updated_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DiagramSaveResult(BaseModel):
    id: UUID
    name: str
    version: int
    updated_at: datetime


class DiagramVersionItem(BaseModel):
    id: UUID
    version: int
    name: str
    reason: str
    created_by_name: Optional[str] = None
    created_at: datetime


class DiagramVersionRead(DiagramVersionItem):
    xml: str
