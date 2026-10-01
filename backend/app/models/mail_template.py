from datetime import datetime

from sqlalchemy import Column, DateTime, LargeBinary, String, Text

from app.models.base import Base


class MailTemplate(Base):
    """
    An editable system e-mail (services/user_mail.py): `key` is user_welcome | password_reset.
    No row, or an empty subject / body = the built-in default text.
    """
    __tablename__ = "mail_templates"

    key = Column(String(40), primary_key=True)
    subject = Column(String(300), nullable=True)
    body = Column(Text, nullable=True)
    attachment_name = Column(String(200), nullable=True)
    attachment_mime = Column(String(120), nullable=True)
    attachment_data = Column(LargeBinary, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(150), nullable=True)
