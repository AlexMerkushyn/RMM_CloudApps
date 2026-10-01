from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any, List


class CompanyBase(BaseModel):
    name: str = Field(..., max_length=255)
    slug: str = Field("", max_length=50)    # empty on create = generated from the name
    is_active: bool = True
    parent_id: Optional[UUID] = None
    employee_settings: Optional[Dict[str, Any]] = {}
    portfolio_data: Optional[Dict[str, Any]] = {}


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    slug: Optional[str] = Field(None, max_length=50)
    is_active: Optional[bool] = None
    parent_id: Optional[UUID] = None
    employee_settings: Optional[Dict[str, Any]] = None
    portfolio_data: Optional[Dict[str, Any]] = None


class CompanyRead(CompanyBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompanyUsage(BaseModel):
    """What a delete removes (the «delete company» warning)."""
    employees: int = 0
    tickets: int = 0
    forms: int = 0
    articles: int = 0
    kb_folders: int = 0
    notes: int = 0
    topologies: int = 0
    diagrams: int = 0
    smtp: int = 0
    children: int = 0


class CompanyStats(BaseModel):
    company_id: UUID
    employees: int = 0
    articles: int = 0
    tickets: int = 0


class CompanyImportRow(BaseModel):
    row: int
    name: str
    slug: str
    status: str            # created | skipped | error
    message: Optional[str] = None


class CompanyImportResult(BaseModel):
    imported: int
    skipped: int
    errors: int
    rows: List[CompanyImportRow]
    message: str
