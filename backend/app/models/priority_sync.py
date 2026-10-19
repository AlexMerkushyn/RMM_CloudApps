"""
Employees ↔ Priority contacts sync (services/priority_sync/, docs/PRIORITY_SYNC.md).

priority_sync_settings   one row: the options (read only through priority_sync.settings.normalize)
priority_sync_companies  which companies sync, and their last run
priority_sync_runs       every run (also «בדיקה» dry runs): counts and what changed, per employee
priority_sync_deletions  employees deleted on the portal: pending N days (cancellable), then deleted in Priority
"""
import uuid

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class PrioritySyncSettings(Base):
    __tablename__ = "priority_sync_settings"

    id = Column(Integer, primary_key=True)
    options = Column(JSONB, nullable=False, default=dict)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PrioritySyncCompany(Base):
    __tablename__ = "priority_sync_companies"

    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String(20), nullable=True)            # ok | partial | error
    last_error = Column(Text, nullable=True)
    updated_by = Column(String(255), nullable=True)
    # our copy of the customer's contacts from the last read (never the site password) — the approval tabs and the link
    # suggestions read it instead of Priority (paid per call)
    contacts = Column(JSONB, nullable=True)
    contacts_at = Column(DateTime(timezone=True), nullable=True)


class PrioritySyncRun(Base):
    __tablename__ = "priority_sync_runs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    custname = Column(String(40), nullable=True)
    trigger = Column(String(20), nullable=False)               # schedule | manual | check (dry run)
    dry_run = Column(Boolean, nullable=False, default=False)
    user_name = Column(String(255), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(20), nullable=False, default="running")   # running | ok | partial | error
    counts = Column(JSONB, nullable=True)
    rows = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)


class PrioritySyncDeletion(Base):
    __tablename__ = "priority_sync_deletions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(UUID(as_uuid=True), nullable=True, index=True)     # the employee is removed when it is done
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    custname = Column(String(40), nullable=True)
    priority_key = Column(JSONB, nullable=True)                # {"NAME", "FIRM"} of the contact
    mode = Column(String(20), nullable=False, default="delete")   # delete | inactive (what happens in Priority)
    status = Column(String(20), nullable=False, default="pending", index=True)   # pending | done | cancelled | failed
    requested_by = Column(String(255), nullable=True)
    requested_at = Column(DateTime(timezone=True), server_default=func.now())
    due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    cancelled_by = Column(String(255), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    done_at = Column(DateTime(timezone=True), nullable=True)
    result = Column(Text, nullable=True)


class PriorityCustomerLink(Base):
    """A portal company ↔ its customer in Priority (company data sync, services/priority_sync/customers.py). The customer
    number itself lives on the company's «דף הבית» (portfolio_home.custname_of); here: the values both sides had after the
    last run (per column) — reset when the number changes."""
    __tablename__ = "priority_customer_links"

    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    custname = Column(String(40), nullable=False)
    snapshot = Column(JSONB, nullable=False, default=dict)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String(20), nullable=True)
    last_error = Column(Text, nullable=True)


class PriorityCustomer(Base):
    """Our copy of the Priority customers (one GET of every customer per refresh — the API is paid per call): the picker,
    the import wizard and the company data sync read it instead of Priority (services/priority_sync/customers.py)."""
    __tablename__ = "priority_customers"

    custname = Column(String(40), primary_key=True)
    custdes = Column(String(255), nullable=False, default="")
    statdes = Column(String(60), nullable=True)
    inactive = Column(Boolean, nullable=False, default=False)
    mcustname = Column(String(40), nullable=True, index=True)     # «לקוח מרכז» — the parent customer in Priority
    data = Column(JSONB, nullable=False, default=dict)            # the columns read (mapping + basics)
    fetched_at = Column(DateTime(timezone=True), nullable=False)
