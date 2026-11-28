"""A user's own e-mail signature (owner 2026-11-28): text lines and an optional picture, added automatically to the e-mails the user
sends through the portal (a reply by e-mail and «עדכון ללקוח» in a ticket, «מייל לעובדים»). services/mail_signature.py."""
from sqlalchemy import Column, DateTime, ForeignKey, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import UUID

from app.models.base import Base


class UserMailSignature(Base):
    __tablename__ = "user_mail_signatures"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    text = Column(Text, nullable=False, default="", server_default="")
    image = Column(LargeBinary, nullable=True)                 # already resized by mail_signature.image_bytes (PNG / JPEG)
    image_mime = Column(String(20), nullable=True)
    image_place = Column(String(8), nullable=False, default="side", server_default="side")   # side | above | below
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
