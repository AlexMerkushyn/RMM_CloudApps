import asyncio
import json
import logging
import platform

logger = logging.getLogger(__name__)

class PTYHandler:
    def __init__(self, websocket, device_id):
        self.ws = websocket
        self.device_id = device_id
        self.process = None
        self._read_task = None

    async def start(self):
        if self.process:
            return

        shell = "cmd.exe" if platform.system() == "Windows" else "bash"
        logger.info(f"Starting remote shell: {shell}")
        
        try:
            # For Windows, we need to use creationflags to avoid a popup console if running as exe
            creationflags = 0
            if platform.system() == "Windows":
                # CREATE_NO_WINDOW = 0x08000000
                creationflags = 0x08000000

            self.process = await asyncio.create_subprocess_exec(
                shell,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd="C:\\" if platform.system() == "Windows" else "/",
                creationflags=creationflags
            )
            self._read_task = asyncio.create_task(self._read_output())
        except Exception as e:
            logger.error(f"Failed to start shell: {e}")

    async def stop(self):
        if self.process:
            try:
                self.process.terminate()
            except Exception:
                pass
            self.process = None
        if self._read_task:
            self._read_task.cancel()
            self._read_task = None

    async def write(self, data: str):
        if self.process and self.process.stdin:
            try:
                self.process.stdin.write(data.encode('utf-8'))
                await self.process.stdin.drain()
            except Exception as e:
                logger.error(f"Error writing to shell stdin: {e}")
                await self.stop()

    async def _read_output(self):
        while self.process and self.process.stdout:
            try:
                data = await self.process.stdout.read(1024)
                if not data:
                    break
                
                payload = {
                    "type": "terminal_output",
                    "device_id": self.device_id,
                    "data": data.decode('utf-8', errors='replace')
                }
                await self.ws.send(json.dumps(payload))
            except Exception as e:
                logger.error(f"Error reading shell output: {e}")
                break
        
        logger.info("Shell process exited.")
        await self.stop()
