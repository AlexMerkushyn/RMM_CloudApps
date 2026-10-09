import uuid
from sqlalchemy import Column, String, ForeignKey, Boolean, Integer, DateTime, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base

class KnowledgeFolder(Base):
    __tablename__ = "kb_folders"
    __table_args__ = (CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_kb_folders_not_own_parent"),)   # migration n5p7r9t1v3x5

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    parent_id = Column(UUID(as_uuid=True), ForeignKey("kb_folders.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    is_pinned = Column(Boolean, default=False)
    color = Column(String(20), nullable=True)   # key of the sidebar palette (FOLDER_COLORS), empty = default
    order = Column(Integer, default=0)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    parent = relationship("KnowledgeFolder", remote_side=[id], backref="children")
    articles = relationship("KnowledgeArticle", back_populates="folder")
