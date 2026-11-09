import re
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import security, sessions
from app.core.config import settings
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
    extra_groups: list[dict] = []          # [{id, name}] — the groups besides the main one (owner 2026-10-22)
    phone: str | None = None
    city: str | None = None
    address: str | None = None
    gender: str | None = None
    avatar: str | None = None
    photo: str | None = None
    pbx_extension: str | None = None      # the internal number on the company PBX (docs/asterisc/)
    pbx_popup_mode: str | None = None     # auto | button | off — what the browser does when a call to this user is answered
    # Effective {permission_key: level} computed by the backend; the frontend only reads it
    permissions: dict[str, str] = {}


_INVALID = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect username or password",
    headers={"WWW-Authenticate": "Bearer"},
)


def is_web_client(request: Request) -> bool:
    """The SPA announces itself with a header: it gets the session as an httpOnly cookie and never sees the token."""
    return request.headers.get(security.CLIENT_HEADER) == security.CLIENT_HEADER_VALUE


def set_session_cookie(response: Response, request: Request, token: str, max_age: int) -> None:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip().lower()
    response.set_cookie(security.SESSION_COOKIE, token, max_age=max_age, path="/", httponly=True,
                        secure=(proto == "https"), samesite="lax")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(security.SESSION_COOKIE, path="/")


def deliver_token(response: Response | None, request: Request, token: str, expires=None) -> dict:
    """The session token for the answer: a web client gets the cookie (and `token_type: cookie`), anyone else the token itself."""
    from datetime import timedelta
    if response is not None and is_web_client(request):
        age = int((expires or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).total_seconds())
        set_session_cookie(response, request, token, age)
        return {"token_type": "cookie"}
    return {"access_token": token, "token_type": "bearer"}


async def issue_session(db: AsyncSession, user: User, request: Request, method: str | None = None,
                        response: Response | None = None) -> dict:
    """
    Final step of every login: session token, last_login, audit (method: None | duo | email | cloudflare).
    A login through the Cloudflare Tunnel gets the claim ing=tunnel (docs/REMOTE_ACCESS.md, sso_tunnel_only);
    a seamless (cloudflare) login lives sso_session_hours.
    """
    from datetime import timedelta
    user.last_login = datetime.utcnow()
    await db.commit()
    ingress = getattr(request.state, "ingress", "direct")
    cfg = getattr(request.state, "remote_cfg", None) or {}
    details = {k: v for k, v in (("mfa", method), ("ingress", ingress if ingress != "direct" else None),
                                 ("cf_email", (getattr(request.state, "cf_identity", None) or {}).get("email"))) if v}
    await log_audit_event(user_id=user.id, user_name=user.username, action="LOGIN", module="AUTH", status=200,
                          ip_address=client_ip(request), details=details or None)
    extra = {"ing": "tunnel"} if ingress == "tunnel" else None
    expires = timedelta(hours=cfg["sso_session_hours"]) if method == "cloudflare" and cfg.get("sso_session_hours") else None
    return deliver_token(response, request, security.create_user_token(user, extra, expires), expires)


def redirect_base(cfg, request: Request) -> str | None:
    """
    Where Duo sends the browser back: the configured portal URL, else the Origin of this request.
    Duo accepts only https:// — an http:// base is upgraded to https:// when the portal serves HTTPS
    (tls_https), otherwise None (the caller explains instead of sending the user to a Duo error page).
    """
    base = (cfg.portal_url or "").rstrip("/")
    state = getattr(request, "state", None)
    remote = getattr(state, "remote_cfg", None) or {}
    if getattr(state, "ingress", "direct") == "tunnel" and remote.get("tunnel_url"):
        base = remote["tunnel_url"]       # a remote user must come back through the tunnel, not to the closed address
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


class ForgotIn(BaseModel):
    login: str


@router.post("/auth/forgot-password")
@limiter.limit("3/minute")
async def forgot_password(request: Request, body: ForgotIn, db: AsyncSession = Depends(get_db)):
    """«שכחתי סיסמה» (services/password_help.py): tells the recipients / Creators; the answer never says whether the user
    exists. Public — in PUBLIC of tests/test_rbac_inventory.py."""
    from app.services import password_help
    what = await password_help.request(db, body.login[:255], client_ip(request))
    await log_audit_event(user_id=None, user_name=body.login.strip()[:100] or "?", action="PASSWORD_HELP_REQUEST", module="AUTH",
                          status=200, ip_address=client_ip(request), details={"result": what})
    return {"ok": True, "message": "אם המשתמש קיים בפורטל — מנהל המערכת קיבל הודעה ויצור איתך קשר עם סיסמה חדשה."}


@router.post("/auth/token", response_model=LoginResponse, response_model_exclude_none=True)
@limiter.limit("5/minute")
async def login_for_access_token(
    request: Request,
    response: Response,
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

    # an unknown name costs the same hash check as a wrong password (no timing difference between the two)
    password_ok = security.verify_password(form_data.password, user.hashed_password if user else security.DUMMY_HASH)
    if not user or not password_ok:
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
    return await issue_session(db, user, request, response=response)


# ---------- seamless login through Cloudflare Access (docs/REMOTE_ACCESS.md) ----------

@router.get("/auth/sso/status")
async def sso_status(request: Request):
    """Public: which ingress this browser came through and whether the seamless login is available here."""
    cfg = getattr(request.state, "remote_cfg", None) or {}
    ingress = getattr(request.state, "ingress", "direct")
    claims = getattr(request.state, "cf_identity", None)
    tunnel = ingress == "tunnel"
    return {"ingress": ingress, "sso": bool(tunnel and cfg.get("sso_enabled") and claims),
            "email": (claims or {}).get("email") if tunnel else None,
            "logout_url": "/cdn-cgi/access/logout" if tunnel and cfg.get("logout_via_access") else None,
            "fallback_form": bool(cfg.get("sso_fallback_form", True)) if tunnel else True}


@router.post("/auth/sso/cloudflare", response_model=LoginResponse, response_model_exclude_none=True)
@limiter.limit("20/minute")
async def sso_cloudflare(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """
    Seamless login: the signed Cloudflare Access JWT (checked by RemoteAccessMiddleware) → the portal user with the same
    e-mail / username → a normal session through issue_session. Only through the tunnel and only when enabled.
    """
    cfg = getattr(request.state, "remote_cfg", None) or {}
    ip = client_ip(request)
    claims = getattr(request.state, "cf_identity", None)
    if getattr(request.state, "ingress", "direct") != "tunnel" or not cfg.get("sso_enabled"):
        raise HTTPException(status_code=403, detail="כניסה אוטומטית זמינה רק דרך הגישה מרחוק, כשהיא מופעלת")
    if not claims:
        raise HTTPException(status_code=401, detail="אין זהות מאומתת של Cloudflare Access")
    email = (claims.get("email") or "").strip().lower()
    if cfg.get("sso_match") == "username":
        key = email.split("@")[0]
        user = (await db.execute(select(User).options(selectinload(User.group)).where(func.lower(User.username) == key))).scalars().first()
    else:
        users = (await db.execute(select(User).options(selectinload(User.group)).where(func.lower(User.email) == email))).scalars().all()
        user = users[0] if len(users) == 1 else None
        if len(users) > 1:
            await log_audit_event(user_name=email, action="SSO_DENIED", module="AUTH", status=403, ip_address=ip,
                                  details={"reason": "several users with this e-mail"})
            raise HTTPException(status_code=403, detail="כמה משתמשים בפורטל עם אותה כתובת — פנו למנהל המערכת")

    async def deny(reason: str, text: str):
        await log_audit_event(user_id=user.id if user else None, user_name=user.username if user else email, action="SSO_DENIED",
                              module="AUTH", status=403, ip_address=ip, details={"reason": reason, "cf_email": email})
        raise HTTPException(status_code=403, detail=text)

    if not user:
        await deny("unknown user", f"המשתמש {email} לא קיים בפורטל — פנו למנהל המערכת")
    if not user.is_active:
        await deny("inactive", "המשתמש מושבת בפורטל")
    if cfg.get("sso_match") == "username":
        # only the part before «@» matched: the domain must be the user's own, or `admin@gmail.com` would log in as `admin`
        mine = (user.email or "").strip().lower()
        if "@" not in mine or mine.rsplit("@", 1)[1] != email.rsplit("@", 1)[-1]:
            await deny("domain differs", "כתובת המייל של Cloudflare לא תואמת לדומיין של המשתמש בפורטל — הגדירו לו כתובת מייל בפורטל")
    if await sessions.lockout_remaining(user.username):
        await deny("locked", "החשבון נעול זמנית")
    groups = cfg.get("sso_groups") or []
    from app.services.user_groups import groups_of
    if groups and not any(str(g.id) in groups for g in groups_of(user)):
        await deny("group not allowed", "הכניסה האוטומטית לא מופעלת לקבוצה שלך — היכנסו עם שם משתמש וסיסמה")
    if user.mfa_enabled and not cfg.get("trust_cf_mfa", True):
        mcfg = await mfa.load_duo(db)
        if mcfg.active:
            try:
                return await start_second_factor(db, user, request, mcfg, "login")
            except mfa.MfaUnavailable as e:
                raise HTTPException(status_code=503, detail=str(e))
    return await issue_session(db, user, request, method="cloudflare", response=response)


@router.post("/auth/logout")
async def logout(request: Request, response: Response, payload: dict = Depends(get_token_payload),
                 current_user: User = Depends(get_current_user)):
    """End this session (the token is revoked until it expires; a browser's cookie is cleared)."""
    await sessions.revoke_token(payload["jti"], payload["exp"])
    clear_session_cookie(response)
    await log_audit_event(user_id=current_user.id, user_name=current_user.username, action="LOGOUT",
                          module="AUTH", status=200, ip_address=client_ip(request))
    return {"ok": True}


@router.post("/auth/logout-all")
async def logout_everywhere(request: Request, response: Response, current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    """End all sessions of the current user on every device."""
    clear_session_cookie(response)
    current_user.token_version = (current_user.token_version or 0) + 1
    await db.commit()
    await log_audit_event(user_id=current_user.id, user_name=current_user.username, action="LOGOUT_ALL",
                          module="AUTH", status=200, ip_address=client_ip(request))
    return {"ok": True}


@router.get("/auth/me", response_model=UserRead)
async def read_users_me(current_user: Annotated[User, Depends(get_current_user)]):
    data = UserRead.model_validate({**{k: getattr(current_user, k) for k in UserRead.model_fields if k not in (
        "is_superuser", "permissions", "extra_groups", "group") and hasattr(current_user, k)}, "group": current_user.group})
    data.extra_groups = [{"id": str(g.id), "name": g.name} for g in current_user.extra_groups or []]
    data.is_superuser = is_superuser(current_user)
    data.permissions = effective_permissions(current_user)
    return data
