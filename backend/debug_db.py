import asyncio
import sys
import os
sys.path.append(os.getcwd())

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from app.core.config import settings

async def debug_db():
    url = settings.DATABASE_URL.replace("localhost", "127.0.0.1")
    print(f"Connecting to {url}...")
    try:
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            print("Connected!")
            result = await conn.execute(text("SELECT username, role, hashed_password FROM users;"))
            rows = result.fetchall()
            print(f"Found {len(rows)} users:")
            for row in rows:
                print(f"User: {row.username}, Role: {row.role}, Hash len: {len(row.hashed_password)}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    asyncio.run(debug_db())
