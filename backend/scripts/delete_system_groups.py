import asyncio
import os
import sys

# Add the project root to sys.path
sys.path.append(os.getcwd())

from app.db.session import AsyncSessionLocal
from app.models.user_group import UserGroup
from app.models.user import User
from sqlalchemy import delete, select, func

TARGETS = ['Admin', 'Technician', 'HelpDesk', 'System']

async def run():
    async with AsyncSessionLocal() as db:
        print(f"Checking targets: {TARGETS}")
        
        # Safe check: Are any users in these groups?
        for target in TARGETS:
            res = await db.execute(
                select(func.count(User.id))
                .join(UserGroup, User.group_id == UserGroup.id)
                .where(UserGroup.name == target)
            )
            count = res.scalar()
            if count > 0:
                print(f"WARNING: Group '{target}' has {count} users. Skipping deletion for safety.")
                continue
            
            # Perform deletion
            q = delete(UserGroup).where(UserGroup.name == target, UserGroup.is_system == True)
            del_res = await db.execute(q)
            if del_res.rowcount > 0:
                print(f"Successfully deleted system group: {target}")
            else:
                print(f"Group '{target}' not found or already deleted.")
                
        await db.commit()
        print("Cleanup complete.")

if __name__ == "__main__":
    asyncio.run(run())
