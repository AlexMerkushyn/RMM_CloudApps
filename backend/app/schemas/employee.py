from pydantic import BaseModel, ConfigDict
from uuid import UUID
from typing import Optional, Dict, Any

class EmployeeBase(BaseModel):
    full_name: str
    email: Optional[str] = None
    work_phone: Optional[str] = None
    mobile_phone: Optional[str] = None
    position: Optional[str] = None
    username: Optional[str] = None
    extra_data: Optional[Dict[str, Any]] = {}

class EmployeeCreate(EmployeeBase):
    pass

class EmployeeUpdate(EmployeeBase):
    full_name: Optional[str] = None # Optional in update

class EmployeeRead(EmployeeBase):
    id: UUID
    company_id: UUID

    model_config = ConfigDict(from_attributes=True)
