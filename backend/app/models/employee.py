from sqlalchemy import Column, String, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid
from .base import Base

class Employee(Base):
    __tablename__ = "employees"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)
    
    full_name = Column(String, index=True, nullable=False)
    email = Column(String, nullable=True)
    work_phone = Column(String, nullable=True)
    mobile_phone = Column(String, nullable=True)
    position = Column(String, nullable=True)
    username = Column(String, nullable=True)
    
    # Flexible field for any other data (Birthday, Office #, etc.)
    extra_data = Column(JSONB, default=dict)
    terminated_date = Column(DateTime(timezone=True), nullable=True)

    company = relationship("Company", back_populates="employees")
    
    @property
    def is_terminated(self):
        """Check if employee is terminated"""
        return self.terminated_date is not None
