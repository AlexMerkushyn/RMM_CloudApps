import uuid
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class KmsReadConfirmation(Base):
    """
    Compliance table: tracks who has been assigned to read an article
    and whether they have confirmed it.
    """
    __tablename__ = "kms_read_confirmations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    article_id = Column(UUID(as_uuid=True), ForeignKey("kms_articles.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at = Column(DateTime(timezone=True), server_default=func.now())
    # NULL = not yet confirmed, NOT NULL = confirmed
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    # the answer (docs/INTERNAL_KMS.md § Подтверждение): pending | confirmed («read, understood and approve») | question
    status = Column(String(12), nullable=False, default="pending", server_default="pending")
    comment = Column(Text, nullable=True)                  # the question / remark of the user
    responded_at = Column(DateTime(timezone=True), nullable=True)
    reminded_at = Column(DateTime(timezone=True), nullable=True)   # the last reminder e-mail (button or the daily task)
    quiz_attempts = Column(Integer, nullable=False, default=0, server_default="0")   # submits of the quiz (when the article has one)

    __table_args__ = (
        UniqueConstraint("article_id", "user_id", name="uq_kms_read_confirmation"),
    )

    # Relationships
    article = relationship("KmsArticle", back_populates="read_confirmations")
    user = relationship("User", foreign_keys=[user_id])
    assigner = relationship("User", foreign_keys=[assigned_by])
