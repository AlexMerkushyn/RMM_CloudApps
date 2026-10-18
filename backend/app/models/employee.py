from sqlalchemy import LargeBinary, Boolean, Column, String, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid
from .base import Base

class Employee(Base):
    __tablename__ = "employees"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)
    
    full_name = Column(String, index=True, nullable=False)
    email = Column(String, nullable=True)
    work_phone = Column(String, nullable=True)
    mobile_phone = Column(String, nullable=True)
    position = Column(String, nullable=True)
    username = Column(String, nullable=True)
    
    # Flexible field for any other data (Birthday, Office #, etc.)
    extra_data = Column(JSONB, default=dict)
    terminated_date = Column(DateTime(timezone=True), nullable=True)

    # Microsoft 365 (services/m365/employees_sync.py): where the row comes from and its user there
    source = Column(String(16), nullable=True)                 # None (manual) | excel | m365 | ad | priority — who owns the row
    external_id = Column(String(64), nullable=True, index=True)   # the owner's id (M365 object id / AD objectGUID) — legacy
    # one person = one row, whatever brought it (services/employee_identity.py, 2026-10-13): both systems' ids
    m365_id = Column(String(64), nullable=True, index=True)       # Microsoft 365 user object id
    ad_guid = Column(String(64), nullable=True, index=True)       # Active Directory objectGUID (lower-case, hyphens)
    synced_at = Column(DateTime(timezone=True), nullable=True)
    # Priority (services/m365/priority_push.py): the contact in CUSTOMERS(custname)/CUSTPERSONNEL_SUBFORM
    priority_key = Column(JSONB, nullable=True)                # {"custname", "NAME", "FIRM"}
    priority_fields = Column(JSONB, nullable=True)             # the values last sent (what changed since)
    priority_synced_at = Column(DateTime(timezone=True), nullable=True)
    # deleted on the portal and waiting (services/priority_sync/deletions.py): removed at this time unless cancelled
    delete_due_at = Column(DateTime(timezone=True), nullable=True, index=True)
    # Microsoft 365 → the portal at once, → Priority only after an approval (services/priority_sync/approval.py):
    # {"new": true} (not in Priority yet) / {"fields": [Priority columns M365 changed], "status": true}; None = nothing waits
    m365_pending = Column(JSONB, nullable=True)
    # Priority is the main list (owner 2026-10-13): what M365 / AD / Excel / a person changes on a Priority-linked employee
    # waits here — {column: {"new", "src", "at", "dismissed"?}} — the fields keep Priority's values until «עדכון ב-Priority»
    # (services/employee_proposals.py)
    proposed = Column(JSONB, nullable=True)
    # «סיסמה לאתר» (EPIL_SITEPASS, services/site_password.py): Fernet; dirty = changed on the portal, not in Priority yet
    site_password_enc = Column(LargeBinary, nullable=True)
    site_password_at = Column(DateTime(timezone=True), nullable=True)
    site_password_dirty = Column(Boolean, nullable=False, default=False, server_default="false")

    company = relationship("Company", back_populates="employees")
    
    @property
    def priority_linked(self) -> bool:
        return bool((self.priority_key or {}).get("NAME"))

    @property
    def priority_changes(self) -> list:
        """What waits for «סנכרון ... ל-Priority» (services/employee_identity.priority_changes)."""
        from app.services.employee_identity import priority_changes
        return priority_changes(self)

    @property
    def has_site_password(self) -> bool:
        return bool(self.site_password_enc)

    @property
    def is_terminated(self):
        """Check if employee is terminated"""
        return self.terminated_date is not None
