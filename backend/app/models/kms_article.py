import uuid
from sqlalchemy import Column, Date, String, Text, DateTime, ForeignKey, Boolean, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB, TSVECTOR
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class KmsArticle(Base):
    __tablename__ = "kms_articles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 'personal' or 'general'
    zone = Column(String(10), nullable=False, index=True)
    # Owner (for personal zone — only this user has access)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    folder_id = Column(UUID(as_uuid=True), ForeignKey("kms_folders.id", ondelete="SET NULL"), nullable=True)

    title = Column(String, nullable=False)
    content = Column(Text, nullable=True)     # Rich-text HTML (sanitized via bleach)
    tags = Column(JSONB, default=list)
    is_pinned = Column(Boolean, default=False)
    order = Column(Integer, default=0)

    # Compliance: mandatory read confirmation
    requires_read_confirmation = Column(Boolean, default=False)
    confirm_due_at = Column(Date, nullable=True)            # answer until (reminders before / after it)
    # optional quiz before approving: [{"q", "options": [..], "correct": i}] (routers/internal_kms.normalize_quiz)
    confirm_quiz = Column(JSONB, nullable=True)

    # What it is (docs/INTERNAL_KMS.md): article | howto | script | code; language of a script / code snippet
    kind = Column(String(20), nullable=False, default="article", server_default="article")
    language = Column(String(30), nullable=True)
    # the personal article a general one was approved from, or the general one a personal copy was made from
    origin_article_id = Column(UUID(as_uuid=True), nullable=True)
    updated_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Audit
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Soft Delete: NULL = active, NOT NULL = in trash
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # Full-text search vector (maintained by DB trigger — see migration)
    search_vector = Column(TSVECTOR)

    # Relationships
    folder = relationship("KmsFolder", back_populates="articles")
    owner = relationship("User", foreign_keys=[owner_id])
    creator = relationship("User", foreign_keys=[created_by])
    editor = relationship("User", foreign_keys=[updated_by])
    versions = relationship("KmsArticleVersion", back_populates="article", cascade="all, delete-orphan")
    attachments = relationship("KmsAttachment", back_populates="article", cascade="all, delete-orphan")
    read_confirmations = relationship("KmsReadConfirmation", back_populates="article", cascade="all, delete-orphan")
