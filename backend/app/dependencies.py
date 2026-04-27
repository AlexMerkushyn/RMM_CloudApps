from fastapi import Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.core import security
from app.core.config import settings
from app.models.user import User
from uuid import UUID
import json
import redis.asyncio as aioredis
from typing import Optional
from app.utils.audit_logger import log_audit_event
from app.models.system_settings import SystemSettings

async def check_kms_enabled(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(SystemSettings).where(SystemSettings.id == 1))
    settings = result.scalars().first()
    if not settings or not settings.module_settings.get("internal_kms", False):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="KMS module is disabled")
    return settings

async def get_current_user(token: str = Depends(security.oauth2_scheme), db: AsyncSession = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = security.jwt.decode(token, settings.SECRET_KEY, algorithms=[security.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except security.jwt.JWTError:
        raise credentials_exception
        
    # Async DB fetch with joined/selectin load for group
    from sqlalchemy.orm import selectinload
    result = await db.execute(select(User).options(selectinload(User.group)).where(User.username == username))
    user = result.scalars().first()
    
    if user is None:
        raise credentials_exception
    return user



def check_permission(module: str, required_access: str = "read"):
    """
    Dependency to check if the user has the required access level to the specified module.
    Levels: 'write' includes 'read'. 'none' means no access.
    """
    async def permission_dependency(
        request: Request,
        current_user: User = Depends(get_current_user)
    ):
        # Creator bypass
        if current_user.group and current_user.group.name == "Creator":
            return current_user

        if not current_user.group:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No group assigned")

        group_id = str(current_user.group.id)
        
        # Redis Caching logic
        permissions = None
        try:
            r = await aioredis.from_url(settings.REDIS_URL)
            cached_perms = await r.get(f"group_perms:{group_id}")
            if cached_perms:
                permissions = json.loads(cached_perms)
            await r.aclose()
        except:
            pass # fallback to DB if Redis fails
            
        if permissions is None:
            permissions = current_user.group.permissions

        # Parse module path (e.g. "portfolio.rmm")
        path_parts = module.split('.')
        
        current_level = permissions
        
        # Track inherited access, defaulting to whatever the root specifies or 'none'
        access_found = "none"
        if isinstance(current_level, dict):
            access_found = current_level.get('_access', 'none')
        elif isinstance(current_level, str):
            access_found = current_level
            
        # Determine access by traversing the permission JSON tree
        for part in path_parts:
            if isinstance(current_level, dict) and part in current_level:
                current_level = current_level[part]
                
                # Update inheritance at each step if explicit access is defined
                if isinstance(current_level, dict):
                    if '_access' in current_level and current_level['_access'] != "inherit":
                        access_found = current_level['_access']
                elif isinstance(current_level, str):
                    if current_level != "inherit":
                        access_found = current_level
            else:
                # Path stops here implicitly, keep the last inherited 'access_found'
                break

        if access_found == "inherit":
            access_found = "none"

            
        if required_access == "write" and access_found != "write":
             await log_audit_event(
                 user_id=current_user.id,
                 user_name=current_user.username,
                 action=f"{request.method} {request.url.path} (Manual check)",
                 module=module,
                 status=403,
                 ip_address=request.client.host if request.client else None
             )
             raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Write permission required")
             
        if required_access == "read" and access_found not in ["read", "write"]:
             await log_audit_event(
                 user_id=current_user.id,
                 user_name=current_user.username,
                 action=f"{request.method} {request.url.path} (Manual check)",
                 module=module,
                 status=403,
                 ip_address=request.client.host if request.client else None
             )
             raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Read permission required")
             
        # Success log
        await log_audit_event(
            user_id=current_user.id,
            user_name=current_user.username,
            action=f"{request.method} {request.url.path} (Manual check)",
            module=module,
            status=200,
            ip_address=request.client.host if request.client else None
        )
        return current_user
    return permission_dependency

