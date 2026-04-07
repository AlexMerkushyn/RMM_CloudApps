from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request
from fastapi.responses import JSONResponse
import json
import redis.asyncio as aioredis
from app.core import security
from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.user import User
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.utils.audit_logger import log_audit_event

# A mapping from URL prefixes to the corresponding RBAC module
# LONGER/MORE SPECIFIC PREFIXES MUST GO FIRST
MODULE_ROUTE_MAPPING = [
    ("/api/infra-diagrams", "portfolio.diagram"),
    ("/api/employees", "portfolio.employees"),
    ("/api/topology", "portfolio.network_map"),
    ("/api/rmm", "portfolio.rmm"),
    ("/api/articles", "portfolio.kb"),
    ("/api/attachments", "portfolio.kb"),
    ("/api/article-attachments", "portfolio.kb"),
    ("/api/domains", "domain_tracking"),
    ("/api/domain-settings", "domain_tracking"),
    ("/api/domain-recipients", "domain_tracking"),
    ("/api/companies/", "special_kb"),
    ("/api/companies", "management"),
    ("/api/users", "users"),
    ("/api/tickets", "open_ticket"),
    ("/api/smtp-config", "management"),
    ("/api/portfolio", "portfolio"),
    ("/api/domain-tracking", "portfolio.domain_tracking"),
    ("/api/open-ticket", "open_ticket"),
    ("/api/rbac", "management"),
    ("/api/forms", "management"),
]

# The methods that constitute a "WRITE" action for access control
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

class RBACMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        target_module = None
        
        path = request.url.path
        # Check for special Portfolio sub-cases first
        if ("/articles" in path or "/notes" in path or "/employees" in path) and path.startswith("/api/companies/"):
            if "/articles" in path:
                target_module = "portfolio.kb"
            elif "/employees" in path:
                target_module = "portfolio.employees"
            else:
                target_module = "portfolio"
        else:
            for prefix, module_name in MODULE_ROUTE_MAPPING:
                if path.startswith(prefix):
                    if module_name == "special_kb":
                         target_module = "management"
                    else:
                        target_module = module_name
                    break
                
        if not target_module:
            return await call_next(request)

        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return await call_next(request)
            
        token = auth_header.split(" ")[1]
        try:
            payload = security.jwt.decode(token, settings.SECRET_KEY, algorithms=[security.ALGORITHM])
            username: str = payload.get("sub")
            if not username:
                return await call_next(request)
        except security.jwt.JWTError:
            return await call_next(request)

        try:
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(User).options(selectinload(User.group)).where(User.username == username))
                user = result.scalars().first()
                if not user or not user.group:
                    return await call_next(request)
                if user.group.name == "Creator":
                    # Superuser bypass: The "Creator" role always has full access to everything.
                    return await call_next(request)
                    
                group_id = str(user.group.id)
                permissions = None
                try:
                    r = await aioredis.from_url(settings.REDIS_URL)
                    cached = await r.get(f"group_perms:{group_id}")
                    if cached:
                        permissions = json.loads(cached)
                    await r.aclose()
                except Exception:
                    pass
                if permissions is None:
                    permissions = user.group.permissions or {}

            path_parts = target_module.split('.')
            current_level = permissions
            access_found = "none"
            if isinstance(current_level, dict):
                access_found = current_level.get('_access', 'none')
            elif isinstance(current_level, str):
                access_found = current_level
                
            for part in path_parts:
                if isinstance(current_level, dict) and part in current_level:
                    current_level = current_level[part]
                    if isinstance(current_level, dict):
                        if '_access' in current_level and current_level['_access'] != "inherit":
                            access_found = current_level['_access']
                    elif isinstance(current_level, str):
                        if current_level != "inherit":
                            access_found = current_level
                else:
                    break
                    
            if access_found == "inherit":
                access_found = "none"
            
            # Special case: allow listing companies for Portfolio users even if they don't have Management access
            if target_module == "management" and path.rstrip("/") == "/api/companies" and request.method == "GET":
                portfolio_access = "none"
                if "portfolio" in permissions:
                    if isinstance(permissions["portfolio"], dict):
                        portfolio_access = permissions["portfolio"].get("_access", "none")
                    else:
                        portfolio_access = permissions["portfolio"]
                
                if portfolio_access != "none":
                    access_found = portfolio_access
                    
            if access_found == "none":
                await log_audit_event(
                    user_id=user.id,
                    user_name=user.username,
                    action=f"{request.method} {path}",
                    module=target_module,
                    status=403,
                    ip_address=request.client.host if request.client else None
                )
                return JSONResponse(status_code=403, content={"detail": f"Access denied for module: {target_module}"})
                
            if request.method in WRITE_METHODS and access_found != "write":
                await log_audit_event(
                    user_id=user.id,
                    user_name=user.username,
                    action=f"{request.method} {path}",
                    module=target_module,
                    status=403,
                    ip_address=request.client.host if request.client else None
                )
                return JSONResponse(status_code=403, content={"detail": f"Write permission required for module: {target_module}"})
                 
            # Successful access
            await log_audit_event(
                user_id=user.id,
                user_name=user.username,
                action=f"{request.method} {path}",
                module=target_module,
                status=200,
                ip_address=request.client.host if request.client else None
            )
            return await call_next(request)
        except Exception as e:
            import logging
            logging.error(f"RBAC Middleware Error: {str(e)}")
            return await call_next(request)

