import asyncio
import httpx
import websockets
import json
import logging
import os

from .crypto import generate_csr, save_certificates, get_ssl_context
from .telemetry import get_system_info, get_telemetry
from .pty_handler import PTYHandler

logger = logging.getLogger(__name__)

class AgentClient:
    def __init__(self, server_url: str, install_token: str = None):
        self.server_url = server_url.rstrip("/")
        self.install_token = install_token
        self.device_id = None
        self.pty = None
        
        # Load ID if exists
        self.id_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "certs", "device_id.txt")
        if os.path.exists(self.id_path):
            with open(self.id_path, "r") as f:
                self.device_id = f.read().strip()

    async def register(self):
        """Registers the agent with the server if it hasn't been registered yet."""
        if self.device_id and get_ssl_context():
            logger.info(f"Agent already registered as {self.device_id}")
            return True

        if not self.install_token:
            logger.error("No installation token provided for a new agent.")
            return False

        logger.info("Registering agent with server...")
        sys_info = get_system_info()
        csr_pem = generate_csr(sys_info["hostname"])
        
        payload = {
            "token": self.install_token,
            "csr_pem": csr_pem,
            **sys_info
        }
        
        url = f"{self.server_url.replace('wss://', 'https://').replace('ws://', 'http://')}/api/rmm/register"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, timeout=15.0)
                response.raise_for_status()
                data = response.json()
                
                self.device_id = data["device_id"]
                with open(self.id_path, "w") as f:
                    f.write(self.device_id)
                    
                save_certificates(data["client_cert_pem"], data["ca_cert_pem"])
                
                logger.info(f"Registered successfully! Device ID: {self.device_id}")
                return True
        except Exception as e:
            logger.error(f"Registration failed: {e}")
            return False

    async def connect(self):
        """Main loop that maintains the WebSocket connection."""
        await self.register()
        if not self.device_id:
            return

        ws_url = f"{self.server_url}/api/ws/rmm/{self.device_id}"
        
        # Determine SSL context based on URL scheme
        if ws_url.startswith("ws://"):
            ssl_context = None
            logger.info("Using plain WebSocket (ws://) without SSL context.")
        else:
            ssl_context = get_ssl_context()
            if not ssl_context:
                logger.error("SSL context is missing but wss:// requested.")
                return

        while True:
            try:
                logger.info(f"Connecting to {ws_url}...")
                async with websockets.connect(ws_url, ssl=ssl_context) as ws:
                    logger.info("Connected to Server WebSocket.")
                    
                    self.pty = PTYHandler(ws, self.device_id)
                    
                    # Start telemetry sender task
                    telemetry_task = asyncio.create_task(self._send_telemetry(ws))
                    
                    try:
                        async for message in ws:
                            await self._handle_command(ws, message)
                    except websockets.exceptions.ConnectionClosed:
                        logger.warning("WebSocket connection closed by server.")
                    finally:
                        telemetry_task.cancel()
                        if self.pty:
                            await self.pty.stop()
            except Exception as e:
                logger.error(f"Connection error: {e}")
            
            logger.info("Reconnecting in 5 seconds...")
            await asyncio.sleep(5)
            
    async def _send_telemetry(self, ws):
        """Periodically sends telemetry to the server."""
        while True:
            try:
                metrics = get_telemetry()
                payload = {
                    "type": "telemetry",
                    "device_id": self.device_id,
                    "metrics": metrics
                }
                await ws.send(json.dumps(payload))
                await asyncio.sleep(10) # Send every 10 seconds
            except Exception as e:
                logger.error(f"Error sending telemetry: {e}")
                break

    async def _handle_command(self, ws, message: str):
        """Handles commands sent from the server."""
        try:
            data = json.loads(message)
            msg_type = data.get("type")
            
            if msg_type == "start_terminal":
                logger.info("Starting terminal session...")
                if self.pty:
                    await self.pty.start()
                    
            elif msg_type == "terminal_input":
                input_data = data.get("data", "")
                if self.pty:
                    await self.pty.write(input_data)
                    
            elif msg_type == "ota_update":
                url = data.get("url")
                signature = data.get("signature")
                logger.info(f"Received OTA update signal. URL: {url}")
                from .updater import OTAUpdater
                updater = OTAUpdater(os.path.abspath(__file__))
                asyncio.create_task(updater.update(url, signature))
                
            elif msg_type == "get_software":
                from .software import get_installed_software
                logger.info("Collecting software inventory...")
                software = get_installed_software()
                await ws.send(json.dumps({
                    "device_id": self.device_id,
                    "type": "software_inventory",
                    "data": software
                }))

            elif msg_type == "check_updates":
                from .patches import get_missing_patches
                logger.info("Checking for Windows updates...")
                # Run sync COM call in executor to avoid blocking the event loop
                loop = asyncio.get_running_loop()
                updates = await loop.run_in_executor(None, get_missing_patches)
                await ws.send(json.dumps({
                    "device_id": self.device_id,
                    "type": "missing_patches",
                    "data": updates
                }))

            elif msg_type == "command":
                logger.info(f"Received command: {data}")
                # TODO: Implement background execution
        except Exception as e:
            logger.error(f"Error handling message: {e}")
