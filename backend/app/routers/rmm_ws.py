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
        # Maps device_id to Agent WebSocket
        self.agent_connections: Dict[str, WebSocket] = {}
        # Maps device_id to Frontend User WebSocket (Terminal)
        self.terminal_connections: Dict[str, WebSocket] = {}
        # Maps device_id to Frontend User WebSockets (UI/Data)
        self.ui_connections: Dict[str, list[WebSocket]] = {}

    async def connect_agent(self, device_id: str, websocket: WebSocket):
        await websocket.accept()
        self.agent_connections[device_id] = websocket
        logger.info(f"Agent {device_id} connected via WebSocket.")

    def disconnect_agent(self, device_id: str):
        if device_id in self.agent_connections:
            del self.agent_connections[device_id]
            logger.info(f"Agent {device_id} disconnected.")

    async def connect_terminal(self, device_id: str, websocket: WebSocket):
        await websocket.accept()
        self.terminal_connections[device_id] = websocket
        logger.info(f"Frontend Terminal connected to {device_id}.")
        # Tell agent to start shell
        await self.send_to_agent(device_id, {"type": "start_terminal"})

    def disconnect_terminal(self, device_id: str):
        if device_id in self.terminal_connections:
            del self.terminal_connections[device_id]
            logger.info(f"Frontend Terminal disconnected from {device_id}.")

    async def connect_ui(self, device_id: str, websocket: WebSocket):
        await websocket.accept()
        if device_id not in self.ui_connections:
            self.ui_connections[device_id] = []
        self.ui_connections[device_id].append(websocket)
        logger.info(f"UI connected to {device_id}.")

    def disconnect_ui(self, device_id: str, websocket: WebSocket):
        if device_id in self.ui_connections and websocket in self.ui_connections[device_id]:
            self.ui_connections[device_id].remove(websocket)

    async def send_to_agent(self, device_id: str, payload: dict):
        if device_id in self.agent_connections:
            await self.agent_connections[device_id].send_json(payload)

    async def send_to_terminal(self, device_id: str, data: str):
        if device_id in self.terminal_connections:
            await self.terminal_connections[device_id].send_text(data)

    async def send_to_ui(self, device_id: str, payload: dict):
        if device_id in self.ui_connections:
            for ws in self.ui_connections[device_id]:
                await ws.send_json(payload)

manager = ConnectionManager()


@router.websocket("/rmm/{device_id}")
async def rmm_websocket_endpoint(websocket: WebSocket, device_id: str, db: AsyncSession = Depends(get_db)):
    """
    WebSocket endpoint for RMM Agents.
    The agent connects here after registering via HTTPS.
    """
    await manager.connect_agent(device_id, websocket)
    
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
                
                elif type_ == "terminal_output":
                    output_data = data.get("data", "")
                    await manager.send_to_terminal(device_id, output_data)

                elif type_ in ("software_inventory", "missing_patches"):
                    await manager.send_to_ui(device_id, data)

            except json.JSONDecodeError:
                logger.error("Received invalid JSON from agent")
                
    except WebSocketDisconnect:
        manager.disconnect_agent(device_id)
        if device:
            device.status = "offline"
            device.last_seen = datetime.datetime.utcnow()
            await db.commit()

@router.websocket("/rmm/{device_id}/terminal")
async def terminal_websocket_endpoint(websocket: WebSocket, device_id: str):
    """
    WebSocket endpoint for Frontend UI remote terminal.
    """
    await manager.connect_terminal(device_id, websocket)
    try:
        while True:
            # Receive raw keystrokes from xterm.js
            data = await websocket.receive_text()
            await manager.send_to_agent(device_id, {"type": "terminal_input", "data": data})
    except WebSocketDisconnect:
        manager.disconnect_terminal(device_id)

@router.websocket("/rmm/{device_id}/ui")
async def ui_websocket_endpoint(websocket: WebSocket, device_id: str):
    """
    WebSocket endpoint for Frontend UI remote dashboard (software, patches, commands).
    """
    await manager.connect_ui(device_id, websocket)
    try:
        while True:
            # Receive commands from UI and send to agent
            data = await websocket.receive_json()
            await manager.send_to_agent(device_id, data)
    except WebSocketDisconnect:
        manager.disconnect_ui(device_id, websocket)
