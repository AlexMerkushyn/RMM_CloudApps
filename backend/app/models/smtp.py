import uuid
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, LargeBinary, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import Base


class SmtpConfig(Base):
    """
    Outgoing mail of the portal (services/system_mail.py, «ניהול» → «דואר יוצא»).
    company_id NULL = the system server, used by every service without its own SMTP.
    A company row: `recipients` of its ticket notifications and, optionally (host set), its own server.
    """
    __tablename__ = "smtp_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True)
    host = Column(String, nullable=True)
    port = Column(Integer, nullable=True)
    username = Column(String, nullable=True)            # empty = relay without login
    password_enc = Column(LargeBinary, nullable=True)   # Fernet (core.security), never returned
    use_tls = Column(Boolean, default=True)             # legacy; `security` decides
    security = Column(String(10), nullable=True)        # starttls | ssl | none
    verify_certs = Column(Boolean, default=True)
    sender_email = Column(String, nullable=True)
    sender_name = Column(String(120), nullable=True)
    recipients = Column(Text, nullable=True)            # comma separated (ticket notifications)

    company = relationship("app.models.company.Company")
