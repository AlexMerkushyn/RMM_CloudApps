"""
Mail to employees (owner 2026-10-27, docs/EMPLOYEE_MAIL.md): saved templates and the files uploaded from the computer for them.
"""
import uuid

from sqlalchemy import Column, DateTime, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import deferred
from sqlalchemy.sql import func

from app.models.base import Base


class EmployeeMailTemplate(Base):
    __tablename__ = "employee_mail_templates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(120), nullable=False)
    subject = Column(String(300), nullable=False, default="", server_default="")
    body = Column(Text, nullable=False, default="", server_default="")                    # HTML with {fields}
    attachments = Column(JSONB, nullable=False, default=list, server_default="[]")        # [{type: doc|file, id}]
    created_by = Column(String(150), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_by = Column(String(150), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now())


class EmployeeMailFile(Base):
    """A file taken from the computer for a mail or a template (kept while a template uses it; orphans are removed)."""
    __tablename__ = "employee_mail_files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    mime = Column(String(120), nullable=True)
    size = Column(Integer, nullable=False, default=0)
    data = deferred(Column(LargeBinary, nullable=False))
    created_by = Column(String(150), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
