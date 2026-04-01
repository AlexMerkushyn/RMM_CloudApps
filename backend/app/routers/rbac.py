from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.user import User
from app.models.user_group import UserGroup
from app.schemas.user_group import UserGroupCreate, UserGroupUpdate, UserGroupResponse
from app.dependencies import get_current_user, get_current_user
from uuid import UUID
import json
import redis.asyncio as aioredis
from app.core.config import settings

router = APIRouter(prefix="/rbac", tags=["rbac"])

async def invalidate_group_cache(group_id: str):
    try:
        r = await aioredis.from_url(settings.REDIS_URL)
        await r.delete(f"group_perms:{group_id}")
        await r.aclose()
    except Exception as e:
        print(f"Failed to invalidate cache for {group_id}: {e}")

@router.get("/groups", response_model=list[UserGroupResponse])
async def get_groups(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    result = await db.execute(select(UserGroup))
    return result.scalars().all()

@router.post("/groups", response_model=UserGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    group_data: UserGroupCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.group and current_user.group.name != "Creator" and group_data.name == "Creator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав для изменения привилегированного пользователя")

    result = await db.execute(select(UserGroup).where(UserGroup.name == group_data.name))
    if result.scalars().first():
        raise HTTPException(status_code=400, detail="Group name already exists")
    
    new_group = UserGroup(
        name=group_data.name,
        is_system=group_data.is_system,
        permissions=group_data.permissions
    )
    db.add(new_group)
    await db.commit()
    await db.refresh(new_group)
    return new_group

@router.put("/groups/{group_id}", response_model=UserGroupResponse)
async def update_group(
    group_id: UUID,
    group_data: UserGroupUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    result = await db.execute(select(UserGroup).where(UserGroup.id == group_id))
    group = result.scalars().first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    if group.is_system and group_data.name and group_data.name != group.name:
         raise HTTPException(status_code=400, detail="Cannot rename a system group")
         
    if group.name == "Creator":
         if not current_user.group or current_user.group.name != "Creator":
             raise HTTPException(status_code=403, detail="Недостаточно прав для изменения привилегированного пользователя")
         # Even for Creator, we might want to block some changes but the request was "protect" Creator
         # raise HTTPException(status_code=403, detail="The 'Creator' group is immutable and cannot be updated.")

    if group_data.name is not None:
        group.name = group_data.name
    if group_data.permissions is not None:
        group.permissions = group_data.permissions
        
    await db.commit()
    await db.refresh(group)
    await invalidate_group_cache(str(group.id))
    return group

@router.delete("/groups/{group_id}")
async def delete_group(
    group_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    result = await db.execute(select(UserGroup).where(UserGroup.id == group_id))
    group = result.scalars().first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
        
    if group.name == "Creator":
        raise HTTPException(status_code=400, detail="The 'Creator' group cannot be deleted")
        
    if group.is_system:
        raise HTTPException(status_code=400, detail="Cannot delete a system group")
        
    # Check if assigned to users
    user_res = await db.execute(select(User).where(User.group_id == group_id))
    if user_res.scalars().first():
         raise HTTPException(status_code=400, detail="Cannot delete a group assigned to users")

    await db.delete(group)
    await db.commit()
    await invalidate_group_cache(str(group_id))
    return {"message": "Group deleted successfully"}
