import uuid
from sqlalchemy import Column, Integer, String, Boolean, DateTime, func, ForeignKey
from sqlalchemy.orm import relationship, backref
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.models.base import Base

class Company(Base):
    __tablename__ = "companies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, index=True)
    slug = Column(String(50), unique=True, nullable=False)
    
    # Self-referential hierarchy
    parent_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    children = relationship("Company", backref=backref('parent', remote_side=[id]))
    
    employees = relationship("Employee", back_populates="company", cascade="all, delete-orphan")
    network_topologies = relationship("NetworkTopology", back_populates="company", cascade="all, delete-orphan")
    infrastructure_diagrams = relationship("InfrastructureDiagram", back_populates="company", cascade="all, delete-orphan")
    employee_settings = Column(JSONB, default=dict) # { "labels": {...}, "hidden": [...] }
    portfolio_data = Column(JSONB, default=dict) # General info, locations, services
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    is_active = Column(Boolean, default=True)
