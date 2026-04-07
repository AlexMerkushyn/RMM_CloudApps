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
from app.dependencies import get_current_user
from app.schemas.user_group import UserGroupResponse
from app.core.limiter import limiter
from fastapi import Request
from app.utils.audit_logger import log_audit_event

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
    group_id: UUID | None = None
    group: UserGroupResponse | None = None
    is_active: bool
    force_password_change: bool

@router.post("/auth/token", response_model=Token)
@limiter.limit("5/minute")
async def login_for_access_token(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: AsyncSession = Depends(get_db)
):
    # Retrieve user
    result = await db.execute(select(User).where(User.username == form_data.username))
    user = result.scalars().first()
    
    if not user or not security.verify_password(form_data.password, user.hashed_password):
        await log_audit_event(
            user_id=user.id if user else None,
            user_name=form_data.username,
            action="LOGIN",
            module="AUTH",
            status=401,
            ip_address=request.client.host if request.client else None
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not user.is_active:
         await log_audit_event(
             user_id=user.id,
             user_name=user.username,
             action="LOGIN",
             module="AUTH",
             status=401,
             ip_address=request.client.host if request.client else None
         )
         raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        data={"sub": user.username},
        expires_delta=access_token_expires
    )
    
    await log_audit_event(
        user_id=user.id,
        user_name=user.username,
        action="LOGIN",
        module="AUTH",
        status=200,
        ip_address=request.client.host if request.client else None
    )
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/auth/me", response_model=UserRead)
async def read_users_me(current_user: Annotated[User, Depends(get_current_user)]):
    return current_user
