import asyncio
from sqlalchemy import select
from app.db.session import get_db
from app.models.user_group import UserGroup
from app.models.user import User

async def list_data():
    async for db in get_db():
        # List groups
        result = await db.execute(select(UserGroup))
        groups = result.scalars().all()
        print("--- Groups ---")
        for g in groups:
            print(f"Name: '{g.name}', ID: {g.id}, System: {g.is_system}")
        
        # List users
        result = await db.execute(select(User))
        users = result.scalars().all()
        print("\n--- Users ---")
        for u in users:
            print(f"Username: {u.username}, Group ID: {u.group_id}")
        break

if __name__ == "__main__":
    asyncio.run(list_data())
