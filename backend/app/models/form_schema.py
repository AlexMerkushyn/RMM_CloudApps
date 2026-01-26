import uuid
from sqlalchemy import Column, String, Integer, ForeignKey, UniqueConstraint, DateTime, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.models.base import Base

class FormSchema(Base):
    __tablename__ = "form_schemas"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True) # NULL for System Default
    schema_type = Column(String, nullable=False, default="TICKET") # e.g., TICKET_SUBMISSION, FEEDBACK
    
    json_schema = Column(JSONB, nullable=False)
    ui_schema = Column(JSONB, nullable=False, default={})
    excel_export_config = Column(JSONB, nullable=False, default=[]) # List of rules
    
    version = Column(Integer, default=1)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    company = relationship("app.models.company.Company")

    __table_args__ = (
        UniqueConstraint('company_id', 'schema_type', 'version', name='uq_company_schema_version'),
    )
