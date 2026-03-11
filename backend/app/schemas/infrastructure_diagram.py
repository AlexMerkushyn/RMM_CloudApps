from pydantic import BaseModel
from typing import Any, List, Optional
from datetime import datetime
from uuid import UUID


class DiagramCreate(BaseModel):
    name: str
    company_id: UUID


class DiagramUpdate(BaseModel):
    name: Optional[str] = None
    nodes: Optional[Any] = None
    edges: Optional[Any] = None
    viewport: Optional[Any] = None


class DiagramRead(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    nodes: Any
    edges: Any
    viewport: Any
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DiagramListItem(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
