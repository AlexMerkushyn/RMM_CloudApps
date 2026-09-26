from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from typing import Any, Dict, Optional

class AuditLogRead(BaseModel):
    id: UUID
    timestamp: datetime
    user_id: Optional[UUID] = None
    user_name: Optional[str] = None
    action: str
    module: Optional[str] = None
    target_id: Optional[str] = None
    status: int
    ip_address: Optional[str] = None
    details: Optional[Dict[str, Any]] = None

    class Config:
        from_attributes = True
