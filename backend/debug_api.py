import asyncio
import httpx
from uuid import UUID

async def test_api():
    base_url = "http://127.0.0.1:8000"
    company_id = "508971e3-cf43-480c-b355-c8f2c985acbb"
    employee_id = "847a9b36-be1f-4514-ad7d-f4c88b99ede5"
    
    async with httpx.AsyncClient() as client:
        # 1. Login
        resp = await client.post(
            f"{base_url}/api/auth/token",
            data={"username": "admin", "password": "admin123"}
        )
        token = resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        # 2. Test Employee Update
        print("\nTesting Employee Update...")
        update_data = {"terminated_date": "2026-02-01T20:00:00Z"}
        resp = await client.put(
            f"{base_url}/api/companies/{company_id}/employees/{employee_id}",
            json=update_data,
            headers=headers
        )
        print(f"Update Status: {resp.status_code}")
        print(f"Update Response: {resp.text}")
        
        # 3. Test Articles Loading
        print("\nTesting Articles Loading...")
        resp = await client.get(
            f"{base_url}/api/companies/{company_id}/articles",
            headers=headers
        )
        print(f"Articles Status: {resp.status_code}")
        print(f"Articles response: {resp.text}")

if __name__ == "__main__":
    asyncio.run(test_api())
