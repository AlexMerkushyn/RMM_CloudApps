"""
«ספריית מסמכים» — documents the team uploads and keeps (owner 2026-10-27, docs/DOCUMENTS.md).

A document is editable text (HTML, edited in the portal like an article) and, when it came from a file, that original file.
Folders form a tree like «מאגר מידע». Documents can be attached to e-mails (employees' mails, services/documents.attachment).
"""
import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import deferred
from sqlalchemy.sql import func

from app.models.base import Base


class DocFolder(Base):
    __tablename__ = "doc_folders"
    __table_args__ = (CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_doc_folders_not_own_parent"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    parent_id = Column(UUID(as_uuid=True), ForeignKey("doc_folders.id", ondelete="CASCADE"), nullable=True)
    order = Column(Integer, default=0)
    is_pinned = Column(Boolean, default=False)
    color = Column(String(20), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class DocFile(Base):
    __tablename__ = "doc_files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    folder_id = Column(UUID(as_uuid=True), ForeignKey("doc_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False, default="", server_default="")     # the editable text (article HTML)
    kind = Column(String(10), nullable=False, default="doc", server_default="doc")   # doc = editable text; file = the original only
    orig_name = Column(String(255), nullable=True)
    orig_mime = Column(String(120), nullable=True)
    orig_size = Column(Integer, nullable=True)
    orig_data = deferred(Column(LargeBinary, nullable=True))                   # the uploaded file, as it came
    orig_stale = Column(Boolean, nullable=False, default=False, server_default="false")   # the text was edited after the upload
    order = Column(Integer, default=0)
    is_pinned = Column(Boolean, default=False)
    created_by = Column(String(150), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_by = Column(String(150), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
