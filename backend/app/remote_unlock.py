"""
Emergency: open the direct address again when «only through Cloudflare» locked it and Cloudflare is not reachable
(docs/REMOTE_ACCESS.md). On the server:   cd backend && venv/bin/python -m app.remote_unlock
It only turns `direct_lock` off (the tunnel stays); the API sees it within 10 seconds.
"""
import asyncio

from sqlalchemy import select


async def main() -> None:
    from app.db.session import AsyncSessionLocal
    from app.models.system_settings import SystemSettings
    from app.services import remote_access as ra
    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
        if row is None:
            print("no settings")
            return
        cfg = ra.normalize(row.remote_access)
        was = cfg["direct_lock"]
        cfg["direct_lock"] = False
        row.remote_access = cfg
        await db.commit()
    print("the direct address is open again" if was else "it was not locked")


if __name__ == "__main__":
    asyncio.run(main())
