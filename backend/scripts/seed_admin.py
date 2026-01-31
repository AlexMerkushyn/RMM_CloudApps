import asyncio
from app.db.session import AsyncSessionLocal as async_session
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from sqlalchemy import select

async def seed_admin():
    async with async_session() as session:
        result = await session.execute(select(User).where(User.username == "admin"))
        user = result.scalars().first()
        if not user:
            print("Creating default admin user...")
            admin_user = User(
                username="admin",
                email="admin@example.com",
                hashed_password=get_password_hash("***REMOVED***"),
                full_name="System Admin",
                role=UserRole.ADMIN
            )
            session.add(admin_user)
            await session.commit()
            print("Admin user created (admin/admin123)")
        else:
            print("Admin user already exists")

if __name__ == "__main__":
    asyncio.run(seed_admin())
