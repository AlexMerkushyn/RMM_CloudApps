import uuid
from sqlalchemy import Column, String, ForeignKey, Boolean, Integer, DateTime, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class KmsFolder(Base):
    __tablename__ = "kms_folders"
    __table_args__ = (CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_kms_folders_not_own_parent"),)   # migration n5p7r9t1v3x5

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    # 'personal' or 'general'
    zone = Column(String(10), nullable=False, index=True)
    # For personal zone — folder belongs to this user only
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    parent_id = Column(UUID(as_uuid=True), ForeignKey("kms_folders.id", ondelete="CASCADE"), nullable=True)
    order = Column(Integer, default=0)
    is_pinned = Column(Boolean, default=False)
    color = Column(String(20), nullable=True)   # key of the sidebar palette (FOLDER_COLORS), empty = default
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Self-referential relationship for nested folders
    parent = relationship("KmsFolder", remote_side=[id], backref="children")
    # Articles inside this folder
    articles = relationship("KmsArticle", back_populates="folder")
