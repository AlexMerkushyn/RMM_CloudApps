from pydantic import BaseModel
from uuid import UUID
from typing import Dict, Any, Optional

class UserGroupBase(BaseModel):
    name: str
    is_system: bool = False
    permissions: Dict[str, Any] = {}

class UserGroupCreate(UserGroupBase):
    pass

class UserGroupUpdate(BaseModel):
    name: Optional[str] = None
    permissions: Optional[Dict[str, Any]] = None

class UserGroupResponse(UserGroupBase):
    id: UUID

    class Config:
        from_attributes = True
