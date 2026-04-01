import asyncio
import logging
import argparse
import json
import os
import sys

from core.client import AgentClient

# Configure logging to both file and console
if getattr(sys, 'frozen', False):
    # If the application is run as a bundle (PyInstaller)
    base_dir = os.path.dirname(sys.executable)
else:
    # If run as a standard Python script
    base_dir = os.path.dirname(os.path.abspath(__file__))

log_file = os.path.join(base_dir, "agent.log")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

async def main():
    parser = argparse.ArgumentParser(description="Service Support RMM Agent")
    parser.add_argument("--server", type=str, help="Server WebSocket URL (e.g. wss://rmm.domain.com)")
    parser.add_argument("--token", type=str, help="Installation Token (only required once for registration)")
    
    args = parser.parse_args()
    
    # Try to load from config.json in the same directory
    config = {}
    config_path = os.path.join(base_dir, "config.json")
    logging.info(f"Searching for configuration file at: {config_path}")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r") as f:
                config = json.load(f)
                logging.info(f"Loaded configuration from {config_path}")
        except Exception as e:
            logging.error(f"Failed to load config.json: {e}")

    server_url = args.server or config.get("server_url")
    install_token = args.token or config.get("install_token")

    if not server_url:
        logging.error("Server URL is required (via --server or config.json)")
        return

    client = AgentClient(server_url=server_url, install_token=install_token)
    await client.connect()

if __name__ == "__main__":
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Agent stopped by user.")
    except Exception as e:
        logging.critical(f"FATAL ERROR: {e}", exc_info=True)
        sys.exit(1)
