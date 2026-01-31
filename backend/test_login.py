import asyncio
import httpx

async def test_login():
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.post(
                "http://localhost:8000/api/auth/token",
                data={"username": "admin", "password": "admin123"},
                timeout=5.0
            )
            print(f"Login Response: {resp.status_code}")
            print(resp.text)
        except Exception as e:
            print(f"Request failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_login())
