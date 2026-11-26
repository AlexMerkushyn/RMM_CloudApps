from sqlalchemy import BigInteger, LargeBinary, Boolean, Column, String, ForeignKey, DateTime, Text, UniqueConstraint, func
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid
from typing import Optional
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
    # Priority (services/priority_sync/): the contact in CUSTOMERS(custname)/CUSTPERSONNEL_SUBFORM — {custname, NAME, FIRM, addr?, id?}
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
    # «הוסתר» (owner 2026-10-19): deleted on the portal = hidden for good, kept with its ids so no sync (M365, AD, Priority)
    # brings the person back; listed in «מוסתרים» on «עובדים» (restore there). hidden_reason: deleted | merged | …
    hidden_at = Column(DateTime(timezone=True), nullable=True, index=True)
    hidden_by = Column(String(255), nullable=True)
    hidden_reason = Column(String(40), nullable=True)
    # values a person turned down for a field (a merge): {field key: {source: value}} — that source does not bring it again
    decisions = Column(JSONB, nullable=True)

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
    def priority_blocked(self) -> list:
        """What waits but will not go, and why (services/employee_identity.outbox)."""
        from app.services.employee_identity import outbox
        return [x for x in outbox(self) if x.get("blocked")]

    @property
    def priority_error(self) -> Optional[dict]:
        """The last refusal of Priority for this employee ({at, text}) — until the next success."""
        return (self.priority_fields or {}).get("_error")

    @property
    def link_suggestions(self) -> int:
        return int(getattr(self, "_suggestions", 0) or 0)

    @property
    def has_site_password(self) -> bool:
        return bool(self.site_password_enc)

    @property
    def is_terminated(self):
        """Check if employee is terminated"""
        return self.terminated_date is not None


class EmployeeLinkSuggestion(Base):
    """«הצעת קישור» (owner 2026-10-19): two rows (kind «employee»: `other_id` — the row a source brought — and `employee_id`)
    or an employee and a Priority contact (kind «contact»: `contact` = the contact's values, never the site password) that
    look like the same person by e-mail → phone → name. Nothing is linked by itself: a person merges them (choosing every
    differing value) or rejects — a rejected pair is never suggested again."""
    __tablename__ = "employee_link_suggestions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(16), nullable=False)
    employee_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    other_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    contact = Column(JSONB, nullable=True)
    values = Column(JSONB, nullable=True)        # kind «import»: the Excel row's values (2026-10-20)
    matched_by = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default="open", server_default="open", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decided_by = Column(String(255), nullable=True)


class EmployeeHistory(Base):
    """What changed in an employee, when, by whom and from where (owner 2026-10-20; services/employee_history.py)."""
    __tablename__ = "employee_history"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    source = Column(String(16), nullable=False)
    actor = Column(String(255), nullable=True)
    action = Column(String(24), nullable=False)
    changes = Column(JSONB, nullable=True)
    note = Column(Text, nullable=True)


class EmployeeDevice(Base):
    """An employee ↔ a ScreenConnect computer (owner 2026-11-26). Shared computers have a row per employee; nothing is written
    to ScreenConnect (services/employee_devices.py)."""
    __tablename__ = "employee_devices"
    __table_args__ = (UniqueConstraint("employee_id", "sc_session_id", name="uq_employee_device"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    sc_session_id = Column(String(36), nullable=False, index=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DevicePair(Base):
    """A ScreenConnect computer ↔ the Acronis machine of the same computer, one to one (owner 2026-11-26)."""
    __tablename__ = "device_pairs"

    sc_session_id = Column(String(36), primary_key=True)
    acr_resource_id = Column(String(64), nullable=False, unique=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
