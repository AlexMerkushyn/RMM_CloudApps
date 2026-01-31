import asyncio
from app.db.session import AsyncSessionLocal as async_session
from app.models.user import User, UserRole
from app.core.security import get_password_hash, verify_password
from sqlalchemy import select

async def seed_alex():
    async with async_session() as session:
        # Check if user exists
        result = await session.execute(select(User).where(User.username == "alex"))
        user = result.scalars().first()
        
        password = "***REMOVED***"
        hashed = get_password_hash(password)
        
        if not user:
            print(f"Creating user 'alex' with password '{password}'...")
            new_user = User(
                username="alex",
                email="alex@example.com",
                hashed_password=hashed,
                full_name="Alex",
                role=UserRole.ADMIN,
                is_active=True
            )
            session.add(new_user)
            await session.commit()
            print("User 'alex' created.")
        else:
            print("User 'alex' already exists. Updating password...")
            user.hashed_password = hashed
            await session.commit()
            print("User 'alex' password updated.")

        # Verify logic
        print(f"Verification test: '123' matches hash? {verify_password('123', hashed)}")

if __name__ == "__main__":
    asyncio.run(seed_alex())
