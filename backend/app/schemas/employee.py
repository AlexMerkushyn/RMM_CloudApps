from pydantic import BaseModel, ConfigDict, model_validator
from uuid import UUID
from typing import Optional, Dict, Any, List
from datetime import datetime

class EmployeeBase(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    work_phone: Optional[str] = None
    mobile_phone: Optional[str] = None
    position: Optional[str] = None
    username: Optional[str] = None
    extra_data: Optional[Dict[str, Any]] = {}
    terminated_date: Optional[datetime] = None

class EmployeeCreate(EmployeeBase):
    @model_validator(mode='after')
    def check_at_least_one_field(self):
        """Ensure at least one field is provided"""
        fields = [
            self.full_name, self.email, self.work_phone,
            self.mobile_phone, self.position, self.username
        ]
        if not any(fields) and not self.extra_data:
            raise ValueError('At least one field must be provided')
        return self

class EmployeeUpdate(EmployeeBase):
    pass

class EmployeeRead(EmployeeBase):
    id: UUID
    company_id: UUID
    full_name: str  # Ensure full_name is always present in response
    delete_due_at: Optional[datetime] = None        # waiting for deletion (services/priority_sync/deletions.py)
    priority_linked: bool = False                   # has a contact in Priority
    source: Optional[str] = None
    m365_pending: Optional[Dict[str, Any]] = None   # waits for the approval to go to Priority
    proposed: Optional[Dict[str, Any]] = None       # changes waiting for «עדכון ב-Priority» {column: {new, src, at, dismissed?}}
    has_site_password: bool = False                 # «סיסמה לאתר» is kept (the value only via GET …/password)
    priority_changes: List[str] = []                # what waits for «סנכרון ... ל-Priority»: fields / approved / new / password / status
    site_password_dirty: bool = False               # a new password not yet sent to Priority
    priority_blocked: List[Dict[str, Any]] = []     # waits but will not go, and why: [{kind, blocked, columns?}] (owner 2026-10-19)
    priority_error: Optional[Dict[str, Any]] = None # the last refusal of Priority {at, text}
    link_suggestions: int = 0                       # open «הצעות קישור» of this employee
    hidden_at: Optional[datetime] = None            # «הוסתר» (deleted) — only in scope=hidden
    hidden_by: Optional[str] = None
    hidden_reason: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class EmployeeBulkDelete(BaseModel):
    ids: List[UUID]
