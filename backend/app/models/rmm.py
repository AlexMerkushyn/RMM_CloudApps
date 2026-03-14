from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base

class RMMDevice(Base):
    __tablename__ = "rmm_devices"

    id = Column(String, primary_key=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    hostname = Column(String, nullable=False)
    os_info = Column(String)
    ip_address = Column(String)
    mac_address = Column(String)
    agent_version = Column(String)
    status = Column(String, default="offline")
    last_seen = Column(DateTime, default=datetime.utcnow)
    
    company = relationship("Company")


class SystemMetric(Base):
    __tablename__ = "rmm_system_metrics"
    # Note: For TimescaleDB, we shouldn't use a standard primary key that isn't the timestamp
    # if we want to partition by time. But for SQLAlchemy compatibility, we can define a composite PK or no PK.
    # We'll use a composite primary key of time + device_id.
    
    time = Column(DateTime, primary_key=True, default=datetime.utcnow, nullable=False)
    device_id = Column(String, ForeignKey("rmm_devices.id", ondelete="CASCADE"), primary_key=True, nullable=False)
    
    cpu_percent = Column(Float)
    ram_total_mb = Column(Float)
    ram_used_mb = Column(Float)
    disk_total_gb = Column(Float)
    disk_used_gb = Column(Float)
    bytes_sent = Column(Float)
    bytes_recv = Column(Float)
    
    device = relationship("RMMDevice")
