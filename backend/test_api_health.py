import asyncio
import httpx
import time

async def test_endpoints():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000/api") as client:
        print("Testing GET /companies/ (Open endpoint)...")
        try:
            start = time.time()
            resp = await client.get("/companies/", timeout=5.0)
            print(f"Status: {resp.status_code}, Time: {time.time() - start:.2f}s")
            print(f"Response: {resp.text[:100]}")
        except Exception as e:
            print(f"Error accessing /companies/: {e}")

        print("\nTesting GET /auth/me (Requires Auth)...")
        try:
            # We don't have a token, expects 401
            resp = await client.get("/auth/me", timeout=5.0)
            print(f"Status: {resp.status_code}")
        except Exception as e:
            print(f"Error accessing /auth/me: {e}")

if __name__ == "__main__":
    asyncio.run(test_endpoints())
