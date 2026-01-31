import asyncio
import sys
import os
sys.path.append(os.getcwd())

from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.core.security import verify_password, get_password_hash
from sqlalchemy import select

async def debug_user():
    print("Checking 'admin' user in DB...")
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(User).where(User.username == "admin"))
        user = result.scalars().first()
        if not user:
            print("User 'admin' NOT FOUND.")
        else:
            print(f"User found: {user.username}, Role: {user.role}")
            print(f"Stored Hash: {user.hashed_password}")
            
            # Verify basic
            is_valid = verify_password("admin123", user.hashed_password)
            print(f"Verify 'admin123': {is_valid}")
            
            if not is_valid:
                print("Hash mismatch! Updating...")
                new_hash = get_password_hash("***REMOVED***")
                user.hashed_password = new_hash
                await session.commit()
                print(f"Updated hash to: {new_hash}")
                print(f"Verify new hash: {verify_password('admin123', new_hash)}")

if __name__ == "__main__":
    asyncio.run(debug_user())
