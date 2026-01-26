from pydantic import BaseModel, ConfigDict
from uuid import UUID
from typing import Optional, Dict, Any, List
from datetime import datetime

class FormSchemaBase(BaseModel):
    schema_type: str = "TICKET"
    json_schema: Dict[str, Any]
    ui_schema: Dict[str, Any] = {}
    excel_export_config: List[Dict[str, Any]] = []
    version: int = 1

class FormSchemaCreate(FormSchemaBase):
    pass

class FormSchemaRead(FormSchemaBase):
    id: UUID
    company_id: Optional[UUID]
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class FormSchemaCopy(BaseModel):
    source_company_id: UUID
    schema_type: str = "TICKET"
