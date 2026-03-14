from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from typing import Dict
import logging

from app.db.session import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.models.rmm import RMMDevice, SystemMetric
import datetime
import json

logger = logging.getLogger(__name__)

router = APIRouter()

class ConnectionManager:
    def __init__(self):
        # Maps device_id to WebSocket
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, device_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[device_id] = websocket
        logger.info(f"Agent {device_id} connected via WebSocket.")

    def disconnect(self, device_id: str):
        if device_id in self.active_connections:
            del self.active_connections[device_id]
            logger.info(f"Agent {device_id} disconnected.")

    async def send_command(self, device_id: str, command: dict):
        if device_id in self.active_connections:
            ws = self.active_connections[device_id]
            await ws.send_json(command)

manager = ConnectionManager()

@router.websocket("/rmm/{device_id}")
async def rmm_websocket_endpoint(websocket: WebSocket, device_id: str, db: AsyncSession = Depends(get_db)):
    """
    WebSocket endpoint for RMM Agents.
    The agent connects here after registering via HTTPS.
    In production, Nginx handles the mTLS verification and passes headers to this endpoint.
    """
    await manager.connect(device_id, websocket)
    
    # Update device status to online
    result = await db.execute(select(RMMDevice).where(RMMDevice.id == device_id))
    device = result.scalar_one_or_none()
    if device:
        device.status = "online"
        device.last_seen = datetime.datetime.utcnow()
        await db.commit()
    
    try:
        while True:
            data_str = await websocket.receive_text()
            try:
                data = json.loads(data_str)
                type_ = data.get("type")
                
                if type_ == "telemetry":
                    metrics = data.get("metrics", {})
                    
                    # Store telemetry in TimescaleDB
                    if device:
                        new_metric = SystemMetric(
                            device_id=device_id,
                            cpu_percent=metrics.get("cpu_percent"),
                            ram_total_mb=metrics.get("ram_total_mb"),
                            ram_used_mb=metrics.get("ram_used_mb"),
                            disk_total_gb=metrics.get("disk_total_gb"),
                            disk_used_gb=metrics.get("disk_used_gb"),
                            bytes_sent=metrics.get("bytes_sent"),
                            bytes_recv=metrics.get("bytes_recv")
                        )
                        db.add(new_metric)
                        
                        device.last_seen = datetime.datetime.utcnow()
                        await db.commit()
                
                # Handle other types like PTY output here
                
            except json.JSONDecodeError:
                logger.error("Received invalid JSON from agent")
                
    except WebSocketDisconnect:
        manager.disconnect(device_id)
        if device:
            device.status = "offline"
            device.last_seen = datetime.datetime.utcnow()
            await db.commit()
