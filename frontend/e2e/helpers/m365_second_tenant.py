import asyncio, sys
from app.db.session import AsyncSessionLocal
from app.models.m365 import M365Tenant
import uuid
async def m():
    async with AsyncSessionLocal() as d:
        d.add(M365Tenant(company_id=uuid.UUID(sys.argv[1]), tenant_id="second-e2e.example", mode="demo", display_name="Second Tenant", status="ok",
                         default_domain="second.example.com", domains=[], summary={"enabled": 5}))
        await d.commit()
asyncio.run(m())
