import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Text, ARRAY
from sqlalchemy.dialects.postgresql import UUID
from app.models.base import Base


class DomainSettings(Base):
    __tablename__ = "domain_settings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    smtp_host = Column(String(255), nullable=True)
    smtp_port = Column(Integer, nullable=True)
    smtp_username = Column(String(255), nullable=True)
    smtp_password = Column(String(255), nullable=True)  # Encrypted
    sender_email = Column(String(255), nullable=True)
    email_template = Column(Text, nullable=True)
    notify_days_before = Column(ARRAY(Integer), default=lambda: [1, 2, 7])
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
