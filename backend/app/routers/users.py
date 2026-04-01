from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.user import User
from app.models.user_group import UserGroup
from app.dependencies import get_current_user, check_permission
from pydantic import BaseModel, EmailStr
from app.core import security
from uuid import UUID

router = APIRouter(prefix="/users", tags=["users"])

from app.schemas.user_group import UserGroupResponse

# User Schemas
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    full_name: str | None = None
    group_id: UUID | None = None
    force_password_change: bool = False

class UserUpdate(BaseModel):
    full_name: str | None = None
    password: str | None = None
    group_id: UUID | None = None
    is_active: bool | None = None
    force_password_change: bool | None = None

class UserOut(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    full_name: str | None = None
    group_id: UUID | None = None
    group: UserGroupResponse | None = None
    is_active: bool
    force_password_change: bool
    
    class Config:
        from_attributes = True



@router.get("/", response_model=list[UserOut])
async def read_users(
    skip: int = 0, 
    limit: int = 100, 
    current_user: User = Depends(check_permission("users", "read")),
    db: AsyncSession = Depends(get_db)
):
    from sqlalchemy.orm import selectinload
    result = await db.execute(select(User).options(selectinload(User.group)).offset(skip).limit(limit))
    return result.scalars().all()

@router.post("/", response_model=UserOut)
async def create_user(
    user: UserCreate, 
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db)
):
    # Check if assigning 'Creator' role
    if user.group_id:
        group_res = await db.execute(select(UserGroup).where(UserGroup.id == user.group_id))
        assigned_group = group_res.scalars().first()
        if assigned_group and assigned_group.name == "Creator":
            if not current_user.group or current_user.group.name != "Creator":
                raise HTTPException(status_code=403, detail="Недостаточно прав для изменения привилегированного пользователя")

    # Check if user exists
    res = await db.execute(select(User).where((User.username == user.username) | (User.email == user.email)))
    if res.scalars().first():
        raise HTTPException(status_code=400, detail="Username or Email already registered")
    
    hashed_password = security.get_password_hash(user.password)
    db_user = User(
        username=user.username,
        email=user.email,
        hashed_password=hashed_password,
        full_name=user.full_name,
        group_id=user.group_id,
        force_password_change=user.force_password_change
    )
    db.add(db_user)
    await db.commit()
    
    # Re-fetch with group loaded for the response model
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(User).options(selectinload(User.group)).where(User.id == db_user.id)
    )
    db_user = result.scalars().first()
    return db_user

@router.delete("/{user_id}")
async def delete_user(
    user_id: UUID, 
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db)
):
    from sqlalchemy.orm import selectinload
    res = await db.execute(select(User).options(selectinload(User.group)).where(User.id == user_id))
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    if user.group and user.group.name == "Creator":
        if not current_user.group or current_user.group.name != "Creator":
            raise HTTPException(status_code=403, detail="Недостаточно прав для изменения привилегированного пользователя")
            
    await db.delete(user)
    await db.commit()
    return {"ok": True}

@router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: UUID,
    user_in: UserUpdate,
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db)
):
    from sqlalchemy.orm import selectinload
    res = await db.execute(select(User).options(selectinload(User.group)).where(User.id == user_id))
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    if user.group and user.group.name == "Creator":
        if not current_user.group or current_user.group.name != "Creator":
            raise HTTPException(status_code=403, detail="Недостаточно прав для изменения привилегированного пользователя")
            
    if user_in.group_id and user_in.group_id != user.group_id:
        group_res = await db.execute(select(UserGroup).where(UserGroup.id == user_in.group_id))
        new_group = group_res.scalars().first()
        if new_group and new_group.name == "Creator":
            if not current_user.group or current_user.group.name != "Creator":
                raise HTTPException(status_code=403, detail="Недостаточно прав для изменения привилегированного пользователя")
        
    if user_in.full_name is not None:
        user.full_name = user_in.full_name
    if user_in.group_id is not None:
        user.group_id = user_in.group_id
    if user_in.is_active is not None:
        user.is_active = user_in.is_active
    if user_in.force_password_change is not None:
        user.force_password_change = user_in.force_password_change
    if user_in.password:
        user.hashed_password = security.get_password_hash(user_in.password)
        
    await db.commit()
    
    # Re-fetch with group loaded for the response model
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(User).options(selectinload(User.group)).where(User.id == user.id)
    )
    user = result.scalars().first()
    return user

class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str

@router.post("/change-password")
async def change_password(
    request: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if not security.verify_password(request.old_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect old password")
    
    current_user.hashed_password = security.get_password_hash(request.new_password)
    current_user.force_password_change = False
    await db.commit()
    return {"message": "Password changed successfully"}
