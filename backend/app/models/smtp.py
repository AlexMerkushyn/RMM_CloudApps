import uuid
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, LargeBinary, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import Base

class SmtpConfig(Base):
    __tablename__ = "smtp_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True) # NULL for global Default
    host = Column(String, nullable=False)
    port = Column(Integer, nullable=False)
    username = Column(String, nullable=False)
    password_enc = Column(LargeBinary, nullable=False)
    use_tls = Column(Boolean, default=True)
    verify_certs = Column(Boolean, default=True)
    sender_email = Column(String, nullable=False)
    recipients = Column(Text, nullable=True) # Comma separated list

    company = relationship("app.models.company.Company")
