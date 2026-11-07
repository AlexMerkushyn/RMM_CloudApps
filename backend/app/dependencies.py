"""
Authentication and authorization dependencies. This is the only authorization layer:
every endpoint must depend on one of the guards below (tests/test_rbac_inventory.py enforces it).

- get_current_user            any signed-in, active user
- check_permission(key, lvl)  a catalog permission (app/core/permissions.py)
- check_any_permission(...)   at least one of several permissions
- require_module_access(key)  router level: GET needs read, mutating methods need write
- require_superuser           Creator only
Superusers (group.is_superuser) pass every permission check; module switches apply to everyone.
"""
import uuid as uuid_lib

from fastapi import Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.db.session import get_db
from app.core import security, sessions
from app.core.config import settings
from app.core.permissions import (
    PERMISSIONS, validate_key, stored_level, level_allows, all_levels, module_enabled,
)
from app.models.user import User
from app.utils.audit_logger import log_audit_event
from app.models.system_settings import SystemSettings

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str | None:
    """The real client address (X-Real-IP from nginx / Cloudflare via a trusted proxy), services/remote_access.py."""
    from app.services.remote_access import client_ip as real_ip
    return real_ip(request)


async def get_module_settings(db: AsyncSession) -> dict:
    result = await db.execute(select(SystemSettings.module_settings).order_by(SystemSettings.id).limit(1))
    return result.scalar() or {}


async def check_kms_enabled(db: AsyncSession = Depends(get_db)):
    if not module_enabled(await get_module_settings(db), "internal_kms"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="KMS module is disabled")
    return True


async def get_token_payload(request: Request, bearer: str | None = Depends(security.oauth2_scheme)) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token = bearer
    if not token:
        token = request.cookies.get(security.SESSION_COOKIE)
        if not token:
            raise credentials_exception
        # a session that rides on a cookie is sent by the browser on its own: a change needs the SPA's header (CSRF guard)
        if request.method not in ("GET", "HEAD", "OPTIONS") and \
                request.headers.get(security.CLIENT_HEADER) != security.CLIENT_HEADER_VALUE:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF check failed")
    try:
        payload = security.jwt.decode(token, settings.SECRET_KEY, algorithms=[security.ALGORITHM])
        uuid_lib.UUID(str(payload.get("sub")))
    except (security.jwt.JWTError, ValueError, TypeError):
        raise credentials_exception
    if await sessions.is_token_revoked(payload.get("jti")):
        raise credentials_exception
    return payload


async def get_current_user(request: Request, payload: dict = Depends(get_token_payload), db: AsyncSession = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    result = await db.execute(
        select(User).options(selectinload(User.group)).where(User.id == uuid_lib.UUID(payload["sub"]))
    )
    user = result.scalars().first()
    # Deactivated users and tokens issued before a password change/reset lose access immediately
    if user is None or not user.is_active or payload.get("ver") != (user.token_version or 0):
        raise credentials_exception
    _check_remote_identity(request, payload, user)
    return user


def _check_remote_identity(request: Request, payload: dict, user: User) -> None:
    """
    Remote access (services/remote_access.py, docs/REMOTE_ACCESS.md): through the tunnel the portal session must
    belong to the same person as the Cloudflare Access session (revoking Access works at once, a stolen portal token
    is useless there); SSO sessions may be limited to the tunnel.
    """
    cfg = getattr(request.state, "remote_cfg", None)
    if not cfg or not cfg["enabled"]:
        return
    ingress = getattr(request.state, "ingress", "direct")
    if ingress == "direct" and payload.get("ing") == "tunnel" and cfg["sso_tunnel_only"]:
        raise HTTPException(status_code=401, detail="חיבור שנפתח דרך הגישה מרחוק תקף רק דרכה — התחברו מחדש")
    claims = getattr(request.state, "cf_identity", None)
    if ingress == "tunnel" and cfg["verify_every_request"] and claims is not None:
        if (claims.get("email") or "").strip().lower() != (user.email or "").strip().lower():
            raise HTTPException(status_code=401, detail="משתמש הפורטל אינו המשתמש שאומת ב-Cloudflare — התחברו מחדש")


def is_superuser(user: User | None) -> bool:
    """Creator: the main or any extra group is the superuser group (services/user_groups.py)."""
    from app.services.user_groups import groups_of
    return bool(user) and any(g.is_superuser for g in groups_of(user))


def effective_permissions(user: User) -> dict:
    """Flat {key: level} for every catalog key, as the frontend and the checks see it — the highest level of each key
    over all the user's groups (owner 2026-10-22: a user may be in several groups)."""
    if is_superuser(user):
        return all_levels("write")
    from app.core.permissions import LEVELS
    from app.services.user_groups import groups_of
    stored = [g.permissions or {} for g in groups_of(user)]
    return {key: max((stored_level(s, key) for s in stored), key=LEVELS.index, default="none") for key in PERMISSIONS}


def user_can(user: User, key: str, level: str = "read") -> bool:
    """Permission check without module switches (use inside endpoints for zone/ownership logic)."""
    validate_key(key)
    return is_superuser(user) or level_allows(effective_permissions(user)[key], level)


def check_permission(module: str, required_access: str = "read"):
    """Dependency: the user needs `required_access` ('read' | 'write') on catalog key `module`."""
    return check_any_permission([module], required_access)


def check_any_permission(modules: list[str], required_access: str = "read"):
    """Dependency: passes if the user has the level on at least one enabled module."""
    for key in modules:
        validate_key(key)  # a typo fails at import time, not silently at runtime
    audit_module = ",".join(modules)

    async def permission_dependency(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        module_settings = await get_module_settings(db)
        enabled = [k for k in modules if module_enabled(module_settings, PERMISSIONS[k]["module"])]
        allowed = bool(enabled) and any(user_can(current_user, k, required_access) for k in enabled)

        # Denials and changes are audited; successful reads are not (they were 2+ rows per request)
        if not allowed or request.method in WRITE_METHODS:
            await log_audit_event(
                user_id=current_user.id,
                user_name=current_user.username,
                action=f"{request.method} {request.url.path}",
                module=audit_module,
                status=200 if allowed else 403,
                ip_address=client_ip(request),
            )
        if not enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Module is disabled")
        if not allowed:
            detail = "Write permission required" if required_access == "write" else "Read permission required"
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
        return current_user
    return permission_dependency


def require_module_access(module: str):
    """
    Router-level dependency: GET/HEAD/OPTIONS need 'read', mutating methods need 'write'.
    Use as APIRouter(dependencies=[Depends(require_module_access("portfolio.network_map"))]).
    """
    read_check = check_permission(module, "read")
    write_check = check_permission(module, "write")

    async def dependency(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        check = write_check if request.method in WRITE_METHODS else read_check
        return await check(request, current_user, db)

    return dependency


async def require_superuser(request: Request, current_user: User = Depends(get_current_user)):
    if not is_superuser(current_user):
        await log_audit_event(
            user_id=current_user.id, user_name=current_user.username,
            action=f"{request.method} {request.url.path}", module="superuser",
            status=403, ip_address=client_ip(request),
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Creator can do this")
    return current_user
