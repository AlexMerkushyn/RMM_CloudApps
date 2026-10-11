import uuid
from datetime import datetime
from sqlalchemy import Column, String, ForeignKey, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import Base


class DomainNotificationLog(Base):
    __tablename__ = "domain_notification_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    domain_id = Column(UUID(as_uuid=True), ForeignKey("domains.id", ondelete="CASCADE"), nullable=True)   # None = the daily digest
    recipient_email = Column(String(255), nullable=False)
    notification_type = Column(String(50))  # 'ssl_expiry' or 'domain_expiry'
    sent_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String(20))  # 'sent' or 'failed'

    domain = relationship("Domain", back_populates="logs")
