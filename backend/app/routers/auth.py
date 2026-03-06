from datetime import timedelta
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.db.session import get_db
from app.core import security
from app.core.config import settings
from app.models.user import User
from pydantic import BaseModel
# Circular import avoidance: access get_current_user inside path op or via local import if needed, 
# but dependencies.py imports auth.py? NO, I just moved it.
# Now dependencies.py does NOT import auth.py. 
# So auth.py CAN import dependencies.py.
from app.dependencies import get_current_user

router = APIRouter(tags=["auth"])

class Token(BaseModel):
    access_token: str
    token_type: str

from uuid import UUID

class UserRead(BaseModel):
    id: UUID
    username: str
    email: str
    full_name: str | None = None
    role: str
    is_active: bool

# get_current_user is now in dependencies.py

@router.post("/auth/token", response_model=Token)
async def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: AsyncSession = Depends(get_db)
):
    # Retrieve user
    result = await db.execute(select(User).where(User.username == form_data.username))
    user = result.scalars().first()
    
    if not user or not security.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not user.is_active:
         raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        data={"sub": user.username, "role": user.role.value},
        expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/auth/me", response_model=UserRead)
async def read_users_me(current_user: Annotated[User, Depends(get_current_user)]):
    return current_user
