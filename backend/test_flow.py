import asyncio
import httpx
import sys

async def test_flow():
    base_url = "http://127.0.0.1:8000"
    async with httpx.AsyncClient(timeout=10.0) as client:
        # 1. Login
        print("1. Attempting Login...")
        try:
            resp = await client.post(
                f"{base_url}/api/auth/token",
                data={"username": "admin", "password": "admin123"}
            )
            print(f"Login Status: {resp.status_code}")
            if resp.status_code != 200:
                print("Login failed:", resp.text)
                return
            
            token = resp.json()["access_token"]
            print("Token received.")
            headers = {"Authorization": f"Bearer {token}"}
        except Exception as e:
            print(f"Login request failed: {e}")
            return

        # 2. Get User Info (Me)
        print("\n2. Getting User Info...")
        try:
            resp = await client.get(f"{base_url}/api/users/me", headers=headers)
            print(f"Me Status: {resp.status_code}")
            print("User:", resp.json())
        except Exception as e:
            print(f"Me request failed: {e}")

        # 3. Get Companies
        print("\n3. Getting Companies...")
        try:
            resp = await client.get(f"{base_url}/api/companies/", headers=headers)
            print(f"Companies Status: {resp.status_code}")
            data = resp.json()
            print(f"Found {len(data)} companies")
            print(data)
        except Exception as e:
            print(f"Companies request failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_flow())
