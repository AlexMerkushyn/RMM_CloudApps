import asyncio
import sys
# Ensure app module is found
import os
sys.path.append(os.getcwd())

from app.db.session import AsyncSessionLocal as async_session
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from sqlalchemy import select

async def reset_admin():
    async with async_session() as session:
        result = await session.execute(select(User).where(User.username == "admin"))
        user = result.scalars().first()
        if user:
            print("Found admin user. Updating password...")
            user.hashed_password = get_password_hash("***REMOVED***")
            user.role = UserRole.ADMIN # Ensure role is correct too
            await session.commit()
            print("Admin password reset to: admin123")
        else:
            print("Admin user not found! Creating...")
            admin_user = User(
                username="admin",
                email="admin@example.com",
                hashed_password=get_password_hash("***REMOVED***"),
                full_name="System Admin",
                role=UserRole.ADMIN
            )
            session.add(admin_user)
            await session.commit()
            print("Admin user created with: admin123")

if __name__ == "__main__":
    asyncio.run(reset_admin())
