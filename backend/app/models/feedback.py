import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, Identity
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.models.base import Base


class FeedbackReport(Base):
    """A bug report / suggestion sent from the floating red-panda button (routers/feedback.py)."""
    __tablename__ = "feedback_reports"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number = Column(Integer, Identity(start=1), nullable=False, unique=True)   # shown as #12
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_name = Column(String(100), nullable=True)
    user_email = Column(String(255), nullable=True)
    kind = Column(String(20), nullable=False)          # bug | suggestion | question
    severity = Column(String(20), nullable=False)      # low | normal | high | critical
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    steps = Column(Text, nullable=True)
    expected = Column(Text, nullable=True)
    actual = Column(Text, nullable=True)
    page_url = Column(Text, nullable=True)
    page_title = Column(String(300), nullable=True)
    user_agent = Column(Text, nullable=True)
    app_version = Column(String(30), nullable=True)
    diagnostics = Column(JSONB, nullable=True)         # screen, errors, failed API calls, recent pages
    status = Column(String(20), nullable=False, default="new")   # new | in_progress | done | rejected
    admin_note = Column(Text, nullable=True)
    email_status = Column(String(20), nullable=True)   # sent | failed | skipped
    email_error = Column(Text, nullable=True)
    # closing e-mail to the reporter ("fixed" / "implemented"), sent by Creator from /feedback
    reporter_notified_at = Column(DateTime, nullable=True)
    reporter_notified_by = Column(String(100), nullable=True)
    reporter_message = Column(Text, nullable=True)


class FeedbackAttachment(Base):
    __tablename__ = "feedback_attachments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id = Column(UUID(as_uuid=True), ForeignKey("feedback_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)     # original name (display only)
    stored_name = Column(String(100), nullable=False)  # <uuid>.<ext> inside data/feedback/<report_id>/
    mime_type = Column(String(50), nullable=False)
    size = Column(Integer, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
