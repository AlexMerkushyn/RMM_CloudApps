from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from uuid import UUID
from datetime import datetime
import json
import re
import csv
from bs4 import BeautifulSoup
import traceback

from app.db.session import get_db
from app.models.company import Company
from app.models.network_topology import NetworkTopology, NetworkDevice, NetworkLink, VlanColor
from app.schemas.network_topology import (
    ScannerUploadRequest, NetworkTopologyRead, NetworkDeviceUpdate, 
    NetworkDeviceRead, NetworkDeviceBase, NetworkLinkRead, 
    NetworkLinkBase, NetworkLinkUpdate, VlanColorCreate, VlanColorRead,
    BulkUpdateDevicesRequest, BulkDeleteDevicesRequest, BulkCreateLinksRequest
)

router = APIRouter()

@router.patch("/company/{company_id}/devices/bulk-update")
async def bulk_update_devices(company_id: UUID, data: BulkUpdateDevicesRequest, db: AsyncSession = Depends(get_db)):
    try:
        stmt = select(NetworkDevice).where(NetworkDevice.id.in_(data.device_ids))
        result = await db.execute(stmt)
        devices = result.scalars().all()
        
        for device in devices:
            if data.device_type:
                device.device_type = data.device_type
            if data.vendor:
                device.vendor = data.vendor
            if data.vlan:
                device.vlan = data.vlan
        
        await db.commit()
        return {"status": "ok", "updated_count": len(devices)}
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/company/{company_id}/devices/bulk-delete")
async def bulk_delete_devices(company_id: UUID, data: BulkDeleteDevicesRequest, db: AsyncSession = Depends(get_db)):
    try:
        # Get IPs to clean up links too if needed (optional but cleaner)
        stmt_devs = select(NetworkDevice).where(NetworkDevice.id.in_(data.device_ids))
        res_devs = await db.execute(stmt_devs)
        devices = res_devs.scalars().all()
        device_ips = [d.ip_address for d in devices if d.ip_address]

        # Delete devices
        for device in devices:
            await db.delete(device)
            
        # Optional: delete links involving these devices
        if device_ips:
            stmt_links = select(NetworkLink).where(
                (NetworkLink.source_ip.in_(device_ips)) | (NetworkLink.target_ip.in_(device_ips))
            )
            res_links = await db.execute(stmt_links)
            for link in res_links.scalars().all():
                await db.delete(link)

        await db.commit()
        return {"status": "ok", "deleted_count": len(devices)}
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/company/{company_id}/links/bulk-create")
async def bulk_create_links(company_id: UUID, data: BulkCreateLinksRequest, db: AsyncSession = Depends(get_db)):
    try:
        # Find topology
        stmt_top = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
        res_top = await db.execute(stmt_top)
        topology = res_top.scalars().first()
        if not topology:
            raise HTTPException(status_code=404, detail="Topology not found")

        # Find devices to get their IPs
        all_ids = data.source_ids + [data.target_id]
        stmt_devs = select(NetworkDevice).where(NetworkDevice.id.in_(all_ids))
        res_devs = await db.execute(stmt_devs)
        devices_map = {d.id: d.ip_address for d in res_devs.scalars().all()}

        target_ip = devices_map.get(data.target_id)
        if not target_ip:
            raise HTTPException(status_code=400, detail="Target device not found or has no IP")

        created_count = 0
        for source_id in data.source_ids:
            source_ip = devices_map.get(source_id)
            if source_ip and source_ip != target_ip:
                # Check if link exists
                stmt_check = select(NetworkLink).where(
                    (NetworkLink.topology_id == topology.id) &
                    (NetworkLink.source_ip == source_ip) &
                    (NetworkLink.target_ip == target_ip)
                )
                res_check = await db.execute(stmt_check)
                if not res_check.scalars().first():
                    new_link = NetworkLink(
                        topology_id=topology.id,
                        source_ip=source_ip,
                        target_ip=target_ip,
                        link_type=data.link_type
                    )
                    db.add(new_link)
                    created_count += 1
        
        await db.commit()
        return {"status": "ok", "created_count": created_count}
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/company/{company_id}/upload_raw")
async def upload_topology_raw(company_id: UUID, request: Request):
    try:
        body = await request.json()
        print(f"Received body: {body}")
        # Try to parse with Pydantic
        data = ScannerUploadRequest(**body)
        return {"status": "parsed ok"}
    except Exception as e:
        return {"error_type": str(type(e)), "error_msg": str(e)}

@router.post("/company/{company_id}/upload", response_model=NetworkTopologyRead)
async def upload_topology(company_id: UUID, data: ScannerUploadRequest, db: AsyncSession = Depends(get_db)):
    # 1. Verify company exists
    stmt = select(Company).where(Company.id == company_id)
    result = await db.execute(stmt)
    company = result.scalars().first()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # 2. Check if topology already exists for this company, create new one or update
    stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
    result = await db.execute(stmt)
    topology = result.scalars().first()

    if not topology:
        topology = NetworkTopology(
            company_id=company_id,
            scan_date=data.metadata.scan_date,
            subnet=data.metadata.subnet,
            vlan=data.metadata.vlan
        )
        db.add(topology)
        await db.commit()
        await db.refresh(topology)
    else:
        # Update existing topology metadata
        topology.scan_date = data.metadata.scan_date
        topology.subnet = data.metadata.subnet
        topology.vlan = data.metadata.vlan
        await db.commit()

    # Determine a new unique VLAN for this imported batch
    stmt_existing = select(NetworkDevice).where(NetworkDevice.topology_id == topology.id)
    res_existing = await db.execute(stmt_existing)
    existing_devices = res_existing.scalars().all()

    max_vlan_num = 0
    for dev in existing_devices:
        if dev.vlan:
            match = re.search(r'\d+', dev.vlan)
            if match:
                val = int(match.group())
                if val > max_vlan_num:
                    max_vlan_num = val
    
    new_vlan_name = f"VLAN {max_vlan_num + 1}"

    try:
        # 3. Add new devices
        for node in data.nodes:
            device = NetworkDevice(
                topology_id=topology.id,
                ip_address=node.ip,
                mac_address=node.mac,
                original_name=node.name,
                display_name=node.name, # Default to original name initially
                device_type=node.type,
                vendor=node.vendor,
                vlan=new_vlan_name
            )
            db.add(device)

        # 4. Add new links
        for link in data.links:
            db_link = NetworkLink(
                topology_id=topology.id,
                source_ip=link.source,
                target_ip=link.target,
                link_type=link.type
            )
            db.add(db_link)

        await db.commit()
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    # Bypass SQLAlchemy relationship lazy-loading bugs in the same transaction map
    # by fetching the entities explicitly and returning a dictionary for Pydantic
    devices_result = await db.execute(select(NetworkDevice).where(NetworkDevice.topology_id == topology.id))
    links_result = await db.execute(select(NetworkLink).where(NetworkLink.topology_id == topology.id))
    vlan_colors_result = await db.execute(select(VlanColor).where(VlanColor.company_id == company_id))
    
    return {
        "id": topology.id,
        "company_id": topology.company_id,
        "scan_date": topology.scan_date,
        "subnet": topology.subnet,
        "vlan": topology.vlan,
        "devices": devices_result.scalars().all(),
        "links": links_result.scalars().all(),
        "vlan_colors": vlan_colors_result.scalars().all()
    }


@router.get("/company/{company_id}", response_model=NetworkTopologyRead)
@router.get("/company/{company_id}/topology", response_model=NetworkTopologyRead)
async def get_topology(company_id: UUID, db: AsyncSession = Depends(get_db)):
    try:
        stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
        result = await db.execute(stmt)
        topology = result.scalars().first()
        
        if not topology:
            raise HTTPException(status_code=404, detail="Network topology not found for this company")
            
        devices_result = await db.execute(select(NetworkDevice).where(NetworkDevice.topology_id == topology.id))
        links_result = await db.execute(select(NetworkLink).where(NetworkLink.topology_id == topology.id))
        vlan_colors_result = await db.execute(select(VlanColor).where(VlanColor.company_id == company_id))
        
        return {
            "id": topology.id,
            "company_id": topology.company_id,
            "scan_date": topology.scan_date,
            "subnet": topology.subnet,
            "vlan": topology.vlan,
            "devices": devices_result.scalars().all(),
            "links": links_result.scalars().all(),
            "vlan_colors": vlan_colors_result.scalars().all()
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        raise HTTPException(status_code=500, detail=traceback.format_exc())


@router.post("/company/{company_id}/upload_file")
async def upload_topology_file(
    company_id: UUID, 
    file: UploadFile = File(...), 
    db: AsyncSession = Depends(get_db)
):
    try:
        stmt = select(Company).where(Company.id == company_id)
        result = await db.execute(stmt)
        company = result.scalars().first()
        if not company:
            raise HTTPException(status_code=404, detail="Company not found")

        content = await file.read()
        
        parsed_nodes = []
        metadata = {
            "scan_date": datetime.utcnow(),
            "subnet": "Unknown",
            "vlan": "Auto-Imported"
        }

        if file.filename.endswith(".json"):
            try:
                data = json.loads(content.decode('utf-8'))
                if "metadata" in data and "nodes" in data:
                    metadata["subnet"] = data["metadata"].get("subnet", metadata["subnet"])
                    metadata["vlan"] = data["metadata"].get("vlan", metadata["vlan"])
                    for n in data["nodes"]:
                        parsed_nodes.append({
                            "ip_address": n.get("ip_address"),
                            "mac_address": n.get("mac_address", ""),
                            "name": n.get("name") or n.get("ip_address", "Unknown Device"),
                            "type": n.get("type", "Unknown"),
                            "vendor": n.get("vendor", "")
                        })
            except Exception as e:
                 raise HTTPException(status_code=400, detail=f"Invalid JSON format. {str(e)}")
                 
        elif file.filename.endswith(".csv"):
            try:
                # Try UTF-16LE for AIPS, fallback to UTF-8
                try:
                    text = content.decode('utf-16le')
                    if '\0' in text or '\t' in text or ',' in text:
                        pass
                    else:
                        text = content.decode('utf-8')
                except:
                    text = content.decode('utf-8', errors='ignore')
                    
                lines = text.splitlines()
                # Determine separator
                sep = '\t'
                if lines and ',' in lines[0] and '\t' not in lines[0]:
                    sep = ','
                
                for line in lines:
                    parts = line.split(sep)
                    ip, mac, name, vendor = None, "", "Unknown Device", ""
                    for i, p in enumerate(parts):
                        p = p.strip().strip('"')
                        if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', p):
                            ip = p
                        elif re.match(r'^([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}$', p):
                            mac = p
                        
                    # Heuristic for name: often 2nd column if not IP/MAC
                    if len(parts) > 1:
                        p1 = parts[1].strip().strip('"')
                        if p1 and not re.match(r'^\d{1,3}(\.\d{1,3}){3}$', p1):
                            name = p1
                            
                    if ip:
                        parsed_nodes.append({
                            "ip_address": ip,
                            "mac_address": mac,
                            "name": name,
                            "type": "Unknown",
                            "vendor": vendor
                        })
            except Exception as e:
                 raise HTTPException(status_code=400, detail=f"Error parsing CSV. {str(e)}")

        elif file.filename.endswith(".html"):
            try:
                 soup = BeautifulSoup(content, 'html.parser')
                 for tr in soup.find_all('tr'):
                     tds = tr.find_all('td')
                     if len(tds) >= 3:
                         ip, mac, name, vendor = None, "", "Unknown Device", ""
                         for td in tds:
                             txt = td.get_text(strip=True)
                             if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', txt):
                                 ip = txt
                             elif re.match(r'^([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}$', txt):
                                 mac = txt
                                 
                         if len(tds) > 1:
                             n_txt = tds[1].get_text(strip=True)
                             if n_txt and not re.match(r'^\d{1,3}(\.\d{1,3}){3}$', n_txt):
                                 name = n_txt
                             
                         if ip:
                             parsed_nodes.append({
                                "ip_address": ip,
                                "mac_address": mac,
                                "name": name,
                                "type": "Unknown",
                                "vendor": vendor
                             })
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Error parsing HTML. {str(e)}")
        else:
            raise HTTPException(status_code=400, detail="Unsupported file extension. Only .json, .csv, and .html are supported.")

        if not parsed_nodes:
            raise HTTPException(status_code=400, detail="No readable nodes found in the file.")

        # 2. Check if topology already exists for this company
        stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
        result = await db.execute(stmt)
        topology = result.scalars().first()

        if not topology:
            topology = NetworkTopology(
                company_id=company_id,
                scan_date=metadata["scan_date"],
                subnet=metadata["subnet"],
                vlan=metadata["vlan"]
            )
            db.add(topology)
            await db.commit()
            await db.refresh(topology)

        # Determine unique VLAN
        stmt_existing = select(NetworkDevice).where(NetworkDevice.topology_id == topology.id)
        res_existing = await db.execute(stmt_existing)
        existing_devices = res_existing.scalars().all()

        max_vlan_num = 0
        for dev in existing_devices:
            if dev.vlan:
                match = re.search(r'\d+', dev.vlan)
                if match:
                    val = int(match.group())
                    if val > max_vlan_num:
                        max_vlan_num = val
        
        new_vlan_name = f"VLAN {max_vlan_num + 1}"

        # Add devices and collect their IPs
        added_devices = []
        central_device_ip = None

        for node in parsed_nodes:
            device = NetworkDevice(
                topology_id=topology.id,
                ip_address=node["ip_address"],
                mac_address=node["mac_address"],
                original_name=node["name"],
                display_name=node["name"],
                device_type=node["type"],
                vendor=node["vendor"],
                vlan=new_vlan_name
            )
            db.add(device)
            added_devices.append(node["ip_address"])
            
            # Heuristic for gateway/central node (.1 or .254)
            if node["ip_address"].endswith(".1") or node["ip_address"].endswith(".254"):
                central_device_ip = node["ip_address"]

        # If no explicit gateway found, use the first added device as a center
        if not central_device_ip and added_devices:
            central_device_ip = added_devices[0]

        # Add links (Star topology from central node to all others)
        if central_device_ip:
            for target_ip in added_devices:
                if target_ip != central_device_ip:
                    db_link = NetworkLink(
                        topology_id=topology.id,
                        source_ip=central_device_ip,
                        target_ip=target_ip,
                        link_type='physical'
                    )
                    db.add(db_link)

        await db.commit()
        
        return {"status": "ok", "nodes_added": len(parsed_nodes)}
    except HTTPException:
        raise
    except Exception as e:
        print("CRITICAL UPLOAD ERROR:\n", traceback.format_exc())
        raise HTTPException(status_code=500, detail="Internal server error see console")


@router.delete("/company/{company_id}/clear")
async def clear_topology(company_id: UUID, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
    result = await db.execute(stmt)
    topology = result.scalars().first()
    
    if not topology:
        raise HTTPException(status_code=404, detail="Network topology not found for this company")
        
    stmt_del_devices = select(NetworkDevice).where(NetworkDevice.topology_id == topology.id)
    res_devices = await db.execute(stmt_del_devices)
    for dev in res_devices.scalars().all():
        await db.delete(dev)
        
    stmt_del_links = select(NetworkLink).where(NetworkLink.topology_id == topology.id)
    res_links = await db.execute(stmt_del_links)
    for link in res_links.scalars().all():
        await db.delete(link)
        
    # Also delete the topology object itself so the map is completely fresh
    await db.delete(topology)
    await db.commit()
    
    return {"status": "cleared"}


@router.patch("/device/{device_id}", response_model=NetworkDeviceRead)
async def update_device(device_id: int, updates: NetworkDeviceUpdate, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkDevice).where(NetworkDevice.id == device_id)
    result = await db.execute(stmt)
    device = result.scalars().first()
    
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
        
    update_data = updates.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(device, key, value)
        
    await db.commit()
    await db.refresh(device)
    return device

@router.delete("/device/{device_id}")
async def delete_device(device_id: int, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkDevice).where(NetworkDevice.id == device_id)
    result = await db.execute(stmt)
    device = result.scalars().first()
    
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
        
    await db.delete(device)
    await db.commit()
    return {"status": "deleted"}

@router.post("/device", response_model=NetworkDeviceRead)
async def create_device(device_data: NetworkDeviceBase, company_id: UUID, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
    result = await db.execute(stmt)
    topology = result.scalars().first()
    if not topology:
        raise HTTPException(status_code=404, detail="Topology not found")
    
    new_device = NetworkDevice(
        topology_id=topology.id,
        **device_data.model_dump(exclude_unset=True)
    )
    db.add(new_device)
    await db.commit()
    await db.refresh(new_device)
    return new_device

@router.post("/link", response_model=NetworkLinkRead)
async def create_link(link_data: NetworkLinkBase, company_id: UUID, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkTopology).where(NetworkTopology.company_id == company_id)
    result = await db.execute(stmt)
    topology = result.scalars().first()
    if not topology:
        raise HTTPException(status_code=404, detail="Topology not found")

    new_link = NetworkLink(
        topology_id=topology.id,
        **link_data.model_dump(exclude_unset=True)
    )
    db.add(new_link)
    await db.commit()
    await db.refresh(new_link)
    return new_link

@router.patch("/link/{link_id}", response_model=NetworkLinkRead)
async def update_link(link_id: int, updates: NetworkLinkUpdate, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkLink).where(NetworkLink.id == link_id)
    result = await db.execute(stmt)
    link = result.scalars().first()
    
    if not link:
        raise HTTPException(status_code=404, detail="Link not found")
        
    update_data = updates.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(link, key, value)
        
    await db.commit()
    await db.refresh(link)
    return link

@router.delete("/link/{link_id}")
async def delete_link(link_id: int, db: AsyncSession = Depends(get_db)):
    stmt = select(NetworkLink).where(NetworkLink.id == link_id)
    result = await db.execute(stmt)
    link = result.scalars().first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found")
    await db.delete(link)
    await db.commit()
    return {"status": "deleted"}

@router.post("/company/{company_id}/vlan-color", response_model=VlanColorRead)
async def upsert_vlan_color(company_id: UUID, color_data: VlanColorCreate, db: AsyncSession = Depends(get_db)):
    # Check if color definition already exists for this vlan
    stmt = select(VlanColor).where(
        VlanColor.company_id == company_id, 
        VlanColor.vlan_name == color_data.vlan_name
    )
    result = await db.execute(stmt)
    vlan_color = result.scalars().first()
    
    if vlan_color:
        vlan_color.color = color_data.color
    else:
        vlan_color = VlanColor(
            company_id=company_id,
            vlan_name=color_data.vlan_name,
            color=color_data.color
        )
        db.add(vlan_color)
        
    await db.commit()
    await db.refresh(vlan_color)
    return vlan_color
