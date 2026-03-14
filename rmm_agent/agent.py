import asyncio
import logging
import argparse

from core.client import AgentClient

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

async def main():
    parser = argparse.ArgumentParser(description="Service Support RMM Agent")
    parser.add_argument("--server", type=str, required=True, help="Server WebSocket URL (e.g. wss://rmm.domain.com)")
    parser.add_argument("--token", type=str, help="Installation Token (only required once for registration)")
    
    args = parser.parse_args()
    
    client = AgentClient(server_url=args.server, install_token=args.token)
    await client.connect()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Agent stopped by user.")
