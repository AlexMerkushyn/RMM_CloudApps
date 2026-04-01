from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any

class CompanyBase(BaseModel):
    name: str
    slug: str
    is_active: bool = True
    parent_id: Optional[UUID] = None
    employee_settings: Optional[Dict[str, Any]] = {}
    portfolio_data: Optional[Dict[str, Any]] = {}

class CompanyCreate(CompanyBase):
    pass

class CompanyUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    is_active: Optional[bool] = None
    parent_id: Optional[UUID] = None
    employee_settings: Optional[Dict[str, Any]] = None
    portfolio_data: Optional[Dict[str, Any]] = None

class CompanyRead(CompanyBase):
    id: UUID
    created_at: datetime
    
    model_config = ConfigDict(from_attributes=True)
