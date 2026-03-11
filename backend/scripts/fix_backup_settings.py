import asyncio
from app.db.session import AsyncSessionLocal
from sqlalchemy import text

async def fix():
    async with AsyncSessionLocal() as session:
        await session.execute(text("UPDATE system_settings SET auto_backup_enabled=false, auto_backup_day=0, auto_backup_hour=0 WHERE auto_backup_enabled IS NULL"))
        await session.commit()
        print("Fixed NULLs in system_settings")

if __name__ == "__main__":
    asyncio.run(fix())
