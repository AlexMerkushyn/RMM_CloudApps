from pydantic import BaseModel, Field
from uuid import UUID
from typing import Dict, Any, Optional


class UserGroupCreate(BaseModel):
    # is_system / is_superuser are deliberately absent: only migrations set them
    name: str = Field(min_length=1, max_length=100)
    permissions: Dict[str, Any] = {}


class UserGroupUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    permissions: Optional[Dict[str, Any]] = None


class UserGroupResponse(BaseModel):
    id: UUID
    name: str
    is_system: bool = False
    is_superuser: bool = False
    permissions: Dict[str, Any] = {}
    user_count: int | None = None

    class Config:
        from_attributes = True
