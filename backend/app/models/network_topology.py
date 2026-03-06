from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Float
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from app.models.base import Base

class NetworkTopology(Base):
    __tablename__ = "network_topologies"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    scan_date = Column(DateTime)
    subnet = Column(String(50))
    vlan = Column(String(50))

    company = relationship("Company", back_populates="network_topologies")
    devices = relationship("NetworkDevice", back_populates="topology", cascade="all, delete-orphan")
    links = relationship("NetworkLink", back_populates="topology", cascade="all, delete-orphan")


class NetworkDevice(Base):
    __tablename__ = "network_devices"

    id = Column(Integer, primary_key=True, index=True)
    topology_id = Column(Integer, ForeignKey("network_topologies.id", ondelete="CASCADE"), nullable=False, index=True)
    ip_address = Column(String(50))
    mac_address = Column(String(50))
    original_name = Column(String(255))
    display_name = Column(String(255))
    device_type = Column(String(50))  # e.g., Router, Switch, PC, Printer, Server, Unknown
    vendor = Column(String(255))
    vlan = Column(String(50))
    is_gateway = Column(Integer, default=0)  # 0 = false, 1 = true (using Integer for compatibility)
    
    position_x = Column(Float, nullable=True)
    position_y = Column(Float, nullable=True)

    topology = relationship("NetworkTopology", back_populates="devices")


class NetworkLink(Base):
    __tablename__ = "network_links"

    id = Column(Integer, primary_key=True, index=True)
    topology_id = Column(Integer, ForeignKey("network_topologies.id", ondelete="CASCADE"), nullable=False, index=True)
    source_ip = Column(String(50))
    target_ip = Column(String(50))
    link_type = Column(String(50)) # e.g. ethernet

    topology = relationship("NetworkTopology", back_populates="links")

class VlanColor(Base):
    __tablename__ = "vlan_colors"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    vlan_name = Column(String(50), nullable=False)
    color = Column(String(50), nullable=False)

    company = relationship("Company")
