"""
«נהלי עבודה» of a company (owner 2026-10-21; routers/work_procedures.py, docs/WORK_PROCEDURES.md): procedures in three levels
— critical (red), important (yellow), other (green) — with rich text, and an optional «read, understand and approve»
request to chosen users, with an optional quiz (the same rules as «מאגר מידע פנימי»).
"""
import uuid

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base

LEVELS = ("critical", "important", "other")


class WorkProcedure(Base):
    __tablename__ = "work_procedures"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    level = Column(String(12), nullable=False, default="other")
    title = Column(String(300), nullable=False)
    content = Column(Text, nullable=False, default="")
    order = Column(Integer, nullable=False, default=0)
    confirm_due_at = Column(Date, nullable=True)                 # «לאשר עד»
    confirm_quiz = Column(JSONB, nullable=True)                  # [{q, options, correct}] — never sent to who takes it
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class WorkProcedureConfirmation(Base):
    """Who was asked to read a procedure and what they answered: pending | confirmed | question."""
    __tablename__ = "work_procedure_confirmations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    procedure_id = Column(UUID(as_uuid=True), ForeignKey("work_procedures.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at = Column(DateTime(timezone=True), server_default=func.now())
    status = Column(String(12), nullable=False, default="pending", server_default="pending")
    comment = Column(Text, nullable=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    reminded_at = Column(DateTime(timezone=True), nullable=True)
    quiz_attempts = Column(Integer, nullable=False, default=0, server_default="0")
