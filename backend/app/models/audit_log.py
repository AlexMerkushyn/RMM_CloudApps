from sqlalchemy import Column, String, DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid
from datetime import datetime, timezone
from app.models.base import Base

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    user_name = Column(String, nullable=True, index=True)
    action = Column(String, nullable=False, index=True)
    module = Column(String, nullable=True, index=True)
    target_id = Column(String, nullable=True)
    status = Column(Integer, nullable=False, index=True) # 200, 403, 401
    ip_address = Column(String, nullable=True)
    details = Column(JSONB, nullable=True)  # e.g. {"before": {...}, "after": {...}} for user/group changes

    def __repr__(self):
        return f"<AuditLog(user={self.user_name}, action={self.action}, status={self.status})>"
