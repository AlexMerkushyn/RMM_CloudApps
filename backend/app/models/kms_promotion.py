"""
Internal knowledge base (docs/INTERNAL_KMS.md): a request to move a personal article to the general zone, decided by a
user with kms.approve; and the favorites of each user.
"""
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID

from app.models.base import Base


class KmsPromotion(Base):
    __tablename__ = "kms_promotions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    article_id = Column(UUID(as_uuid=True), ForeignKey("kms_articles.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    requested_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    note = Column(Text, nullable=True)                      # why / for whom (the requester)
    target_folder_id = Column(UUID(as_uuid=True), ForeignKey("kms_folders.id", ondelete="SET NULL"), nullable=True)
    keep_copy = Column(Boolean, nullable=False, default=True)   # keep the personal article after the approval
    status = Column(String(12), nullable=False, default="pending", index=True)   # pending | approved | rejected | cancelled
    decided_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decision_note = Column(Text, nullable=True)
    result_article_id = Column(UUID(as_uuid=True), ForeignKey("kms_articles.id", ondelete="SET NULL"), nullable=True)


class KmsFavorite(Base):
    __tablename__ = "kms_favorites"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    article_id = Column(UUID(as_uuid=True), ForeignKey("kms_articles.id", ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
