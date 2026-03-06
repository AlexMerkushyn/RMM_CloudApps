import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Boolean, Enum, ForeignKey, Text, ARRAY
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import Base


class Domain(Base):
    __tablename__ = "domains"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    url = Column(String(255), unique=True, nullable=False, index=True)
    ssl_expiry_date = Column(DateTime, nullable=True)
    domain_expiry_date = Column(DateTime, nullable=True)
    registrar_name = Column(String(255), nullable=True)
    last_check_at = Column(DateTime, nullable=True)
    last_check_status = Column(
        Enum('success', 'error', 'pending', name='domain_check_status'), 
        default='pending'
    )
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    logs = relationship("DomainNotificationLog", back_populates="domain", cascade="all, delete-orphan")
