from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from typing import Dict, Any, Optional

class TicketBase(BaseModel):
    ticket_type: str
    form_data: Dict[str, Any]

class TicketCreate(TicketBase):
    company_id: UUID

class TicketRead(TicketBase):
    id: UUID
    company_id: UUID
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
