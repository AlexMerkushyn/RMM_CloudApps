import asyncio
import os
from sqlalchemy import text
from app.db.session import engine

async def activate_admin():
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET is_active = TRUE WHERE username = 'admin'"))
    print("Admin user activated successfully.")

if __name__ == "__main__":
    asyncio.run(activate_admin())
