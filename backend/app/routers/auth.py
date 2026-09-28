import re
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import security, sessions
from app.core.limiter import limiter
from app.db.session import get_db
from app.dependencies import client_ip, effective_permissions, get_current_user, get_token_payload, is_superuser
from app.models.user import User
from app.services import mfa_service as mfa
from app.schemas.user_group import UserGroupResponse
from app.utils.audit_logger import log_audit_event

router = APIRouter(tags=["auth"])


class Token(BaseModel):
    access_token: str
    token_type: str


class LoginResponse(BaseModel):
    """A session token, or — for a user with two-factor login — what the second step needs."""
    access_token: str | None = None
    token_type: str | None = None
    mfa_required: bool = False
    mfa_token: str | None = None
    duo_auth_url: str | None = None
    duo_available: bool | None = None
    duo_error: str | None = None
    email_fallback: bool = False      # Creator only, and only while Duo is unreachable


class UserRead(BaseModel):
    id: UUID
    username: str
    email: str
    full_name: str | None = None
    group_id: UUID | None = None
    group: UserGroupResponse | None = None
    is_active: bool
    force_password_change: bool
    is_superuser: bool = False
    mfa_enabled: bool = False
    # Effective {permission_key: level} computed by the backend; the frontend only reads it
    permissions: dict[str, str] = {}


_INVALID = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect username or password",
    headers={"WWW-Authenticate": "Bearer"},
)


async def issue_session(db: AsyncSession, user: User, request: Request, method: str | None = None) -> dict:
    """Final step of every login: session token, last_login, audit (method: None | duo | email)."""
    user.last_login = datetime.utcnow()
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="LOGIN", module="AUTH", status=200,
                          ip_address=client_ip(request), details={"mfa": method} if method else None)
    return {"access_token": security.create_user_token(user), "token_type": "bearer"}


def redirect_base(cfg, request: Request) -> str | None:
    """
    Where Duo sends the browser back: the configured portal URL, else the Origin of this request.
    Duo accepts only https:// — an http:// base is upgraded to https:// when the portal serves HTTPS
    (tls_https), otherwise None (the caller explains instead of sending the user to a Duo error page).
    """
    base = (cfg.portal_url or "").rstrip("/")
    if not base:
        origin = request.headers.get("origin") or ""
        base = origin.rstrip("/") if re.match(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$", origin) else ""
    if base.startswith("https://"):
        return base
    if base.startswith("http://") and getattr(cfg, "portal_https", False):
        return "https://" + base[len("http://"):]
    return None


async def start_second_factor(db: AsyncSession, user: User, request: Request, cfg, purpose: str) -> LoginResponse:
    """Creates the pending login and the Duo URL; when Duo is down, offers the e-mail code to Creator."""
    base = redirect_base(cfg, request)
    redirect_uri = f"{base}/login/duo-callback" if base else None
    token = await mfa.create_pending(user, purpose, redirect_uri)
    out = LoginResponse(mfa_required=True, mfa_token=token)
    ok, err = await mfa.duo_health(cfg)
    if ok and redirect_uri:
        url, state = await mfa.duo_auth_url(cfg, user, redirect_uri)
        await mfa.bind_state(token, state)
        out.duo_auth_url, out.duo_available = url, True
    else:
        out.duo_available = False
        out.duo_error = err if not ok else ("Duo דורש שהפורטל ייפתח ב-HTTPS: יש להפעיל HTTPS באתר (תעודת SSL של הפורטל) "
                                           "ולהגדיר בהגדרות Duo כתובת פורטל שמתחילה ב-https://")
        out.email_fallback = purpose == "login" and is_superuser(user) and not ok
        await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_DUO_UNAVAILABLE", module="AUTH",
                              status=503, ip_address=client_ip(request), details={"error": out.duo_error})
    return out


@router.post("/auth/token", response_model=LoginResponse, response_model_exclude_none=True)
@limiter.limit("5/minute")
async def login_for_access_token(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: AsyncSession = Depends(get_db),
):
    username = form_data.username.strip().lower()
    ip = client_ip(request)

    locked_for = await sessions.lockout_remaining(username)
    if locked_for:
        await log_audit_event(user_name=username, action="LOGIN_LOCKED", module="AUTH", status=429, ip_address=ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"החשבון ננעל זמנית בגלל ניסיונות כניסה כושלים. נסו שוב בעוד {max(locked_for // 60, 1)} דקות",
        )

    result = await db.execute(select(User).options(selectinload(User.group)).where(func.lower(User.username) == username))
    user = result.scalars().first()

    if not user or not security.verify_password(form_data.password, user.hashed_password):
        locked = await sessions.register_failed_login(username)
        await log_audit_event(
            user_id=user.id if user else None, user_name=username,
            action="LOGIN_LOCKOUT" if locked else "LOGIN_FAILED", module="AUTH", status=401, ip_address=ip,
        )
        raise _INVALID

    if not user.is_active:
        await log_audit_event(user_id=user.id, user_name=user.username, action="LOGIN_INACTIVE",
                              module="AUTH", status=401, ip_address=ip)
        raise _INVALID  # same answer as a wrong password: do not reveal which accounts exist

    await sessions.clear_failed_logins(username)
    if user.mfa_enabled:
        cfg = await mfa.load_duo(db)
        if cfg.active:
            await log_audit_event(user_id=user.id, user_name=user.username, action="LOGIN_PASSWORD_OK", module="AUTH",
                                  status=200, ip_address=ip, details={"mfa": "pending"})
            try:
                return await start_second_factor(db, user, request, cfg, "login")
            except mfa.MfaUnavailable as e:
                raise HTTPException(status_code=503, detail=str(e))
        # Duo switched off by Creator: two-factor cannot be asked, the password is enough (audited)
        await log_audit_event(user_id=user.id, user_name=user.username, action="LOGIN_MFA_SKIPPED", module="AUTH",
                              status=200, ip_address=ip, details={"reason": "duo_disabled"})
    return await issue_session(db, user, request)


@router.post("/auth/logout")
async def logout(request: Request, payload: dict = Depends(get_token_payload),
                 current_user: User = Depends(get_current_user)):
    """End this session (the token is revoked until it expires)."""
    await sessions.revoke_token(payload["jti"], payload["exp"])
    await log_audit_event(user_id=current_user.id, user_name=current_user.username, action="LOGOUT",
                          module="AUTH", status=200, ip_address=client_ip(request))
    return {"ok": True}


@router.post("/auth/logout-all")
async def logout_everywhere(request: Request, current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    """End all sessions of the current user on every device."""
    current_user.token_version = (current_user.token_version or 0) + 1
    await db.commit()
    await log_audit_event(user_id=current_user.id, user_name=current_user.username, action="LOGOUT_ALL",
                          module="AUTH", status=200, ip_address=client_ip(request))
    return {"ok": True}


@router.get("/auth/me", response_model=UserRead)
async def read_users_me(current_user: Annotated[User, Depends(get_current_user)]):
    data = UserRead.model_validate(current_user, from_attributes=True)
    data.is_superuser = is_superuser(current_user)
    data.permissions = effective_permissions(current_user)
    return data
