import uuid
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class KmsAttachment(Base):
    """File attachment for a KMS article (any MIME type allowed)."""
    __tablename__ = "kms_attachments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    article_id = Column(UUID(as_uuid=True), ForeignKey("kms_articles.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(500), nullable=False)           # Original file name shown to user
    stored_filename = Column(String(500), nullable=False, unique=True)  # Name on disk
    file_size = Column(Integer, nullable=False)              # Bytes
    mime_type = Column(String(255), nullable=False)
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    article = relationship("KmsArticle", back_populates="attachments")
    uploader = relationship("User", foreign_keys=[uploaded_by])
