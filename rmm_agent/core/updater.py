import os
import sys
import httpx
import zipfile
import subprocess
import logging
from .crypto import get_public_key

logger = logging.getLogger(__name__)

class OTAUpdater:
    def __init__(self, current_dir: str):
        self.base_dir = os.path.dirname(os.path.abspath(current_dir))
        # e.g., if current_dir is base/app_A, base_dir is base
        self.current_partition = os.path.basename(current_dir)
        self.next_partition = "app_B" if self.current_partition == "app_A" else "app_A"
        
        self.partition_path = os.path.join(self.base_dir, self.next_partition)

    async def verify_signature(self, file_path: str, signature: str) -> bool:
        # TODO: Implement RSA-PSS signature verification for the downloaded file
        # using the server's public key.
        # For now, we bypass signature verification in development.
        logger.info("Skipping RSA signature verification for dev mode.")
        return True

    async def update(self, update_url: str, signature: str):
        logger.info(f"Starting OTA update from {update_url} into {self.next_partition}")
        
        zip_path = os.path.join(self.base_dir, "update.zip")
        try:
            # 1. Download the update
            async with httpx.AsyncClient() as client:
                response = await client.get(update_url, timeout=60.0)
                response.raise_for_status()
                with open(zip_path, "wb") as f:
                    f.write(response.content)

            # 2. Verify Signature
            if not await self.verify_signature(zip_path, signature):
                logger.error("Signature verification failed. Aborting update.")
                os.remove(zip_path)
                return False

            # 3. Extract to the inactive partition
            if not os.path.exists(self.partition_path):
                os.makedirs(self.partition_path)

            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(self.partition_path)
            
            os.remove(zip_path)
            
            # 4. Start watchdog and exit current process
            logger.info("Update extracted. Starting watchdog for partition swap...")
            
            is_frozen = getattr(sys, 'frozen', False)
            if is_frozen:
                watchdog_bin = os.path.join(self.base_dir, "watchdog.exe")
                if not os.path.exists(watchdog_bin):
                    logger.error(f"Watchdog binary not found at {watchdog_bin}. Cannot swap partitions.")
                    return False
                
                logger.info(f"Launching watchdog binary: {watchdog_bin}")
                subprocess.Popen([
                    watchdog_bin,
                    self.current_partition,
                    self.next_partition,
                    str(os.getpid())
                ], close_fds=True, creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)
            else:
                watchdog_script = os.path.join(self.base_dir, "watchdog.py")
                if not os.path.exists(watchdog_script):
                    logger.error(f"Watchdog script not found. Cannot swap partitions.")
                    return False
                    
                subprocess.Popen([
                    sys.executable, 
                    watchdog_script, 
                    self.current_partition, 
                    self.next_partition,
                    str(os.getpid())
                ], close_fds=True)
            
            sys.exit(0)

        except Exception as e:
            logger.error(f"OTA Update failed: {e}")
            return False
