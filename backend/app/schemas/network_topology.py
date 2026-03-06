from pydantic import BaseModel, IPvAnyAddress
from typing import List, Optional
from datetime import datetime
from uuid import UUID

class NetworkDeviceBase(BaseModel):
    ip_address: Optional[str] = None
    mac_address: Optional[str] = None
    original_name: Optional[str] = None
    display_name: Optional[str] = None
    device_type: Optional[str] = None
    vendor: Optional[str] = None
    vlan: Optional[str] = None
    is_gateway: Optional[bool] = False
    position_x: Optional[float] = None
    position_y: Optional[float] = None

class NetworkDeviceCreate(NetworkDeviceBase):
    pass

class NetworkDeviceUpdate(BaseModel):
    display_name: Optional[str] = None
    device_type: Optional[str] = None
    ip_address: Optional[str] = None
    mac_address: Optional[str] = None
    vendor: Optional[str] = None
    vlan: Optional[str] = None
    is_gateway: Optional[bool] = None
    position_x: Optional[float] = None
    position_y: Optional[float] = None

class BulkUpdateDevicesRequest(BaseModel):
    device_ids: List[int]
    device_type: Optional[str] = None
    vendor: Optional[str] = None
    vlan: Optional[str] = None

class BulkDeleteDevicesRequest(BaseModel):
    device_ids: List[int]

class BulkCreateLinksRequest(BaseModel):
    source_ids: List[int]
    target_id: int
    link_type: str = 'physical'

class NetworkDeviceRead(NetworkDeviceBase):
    id: int
    topology_id: int

    class Config:
        orm_mode = True
        from_attributes = True

class NetworkLinkBase(BaseModel):
    source_ip: Optional[str] = None
    target_ip: Optional[str] = None
    link_type: Optional[str] = None

class NetworkLinkCreate(NetworkLinkBase):
    pass

class NetworkLinkUpdate(BaseModel):
    link_type: Optional[str] = None

class NetworkLinkRead(NetworkLinkBase):
    id: int
    topology_id: int

    class Config:
        orm_mode = True
        from_attributes = True


class VlanColorBase(BaseModel):
    vlan_name: str
    color: str

class VlanColorCreate(VlanColorBase):
    pass

class VlanColorRead(VlanColorBase):
    id: int
    company_id: UUID

    class Config:
        orm_mode = True
        from_attributes = True

class NetworkTopologyBase(BaseModel):
    scan_date: Optional[datetime] = None
    subnet: Optional[str] = None
    vlan: Optional[str] = None

class NetworkTopologyCreate(NetworkTopologyBase):
    pass

class NetworkTopologyRead(NetworkTopologyBase):
    id: int
    company_id: UUID
    devices: List[NetworkDeviceRead] = []
    links: List[NetworkLinkRead] = []
    vlan_colors: List[VlanColorRead] = []

    class Config:
        orm_mode = True
        from_attributes = True

# Request schema for the agent upload
class ScannerNode(BaseModel):
    ip: str
    mac: str
    name: str
    type: str
    vendor: str
    vlan: Optional[str] = None

class ScannerLink(BaseModel):
    source: str
    target: str
    type: str

class ScannerMetadata(BaseModel):
    scan_date: datetime
    subnet: str
    vlan: Optional[str] = None

class ScannerUploadRequest(BaseModel):
    metadata: ScannerMetadata
    nodes: List[ScannerNode]
    links: List[ScannerLink]
