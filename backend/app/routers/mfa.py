"""
Two-factor login (Duo) — docs/PROJECT_STATE.md §4 "Двухфакторный вход (Duo)".

Public (pre-session, identified by the one-time mfa_token / Duo state; rate-limited):
  POST /auth/mfa/duo/callback, /auth/mfa/duo/retry, /auth/mfa/email/send, /auth/mfa/email/verify
Signed-in: GET /auth/mfa/status, POST /auth/mfa/enroll (a user turns two-factor on for themselves,
after one successful Duo login). Creator: PUT /users/{id}/mfa (on/off for anyone — only Creator can
turn it off), GET/PUT /auth/duo/settings, POST /auth/duo/test.
"""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import re

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.limiter import limiter
from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip, get_current_user, is_superuser, require_superuser, user_can
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.routers.auth import LoginResponse, issue_session, start_second_factor
from app.services import mfa_service as mfa
from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
from app.services.feedback_service import panda_attachment
from app.utils.audit_logger import log_audit_event

router = APIRouter(tags=["mfa"])


class DuoCallback(BaseModel):
    state: str = Field(min_length=16, max_length=1024)
    duo_code: str = Field(min_length=1, max_length=4096)


class MfaTokenIn(BaseModel):
    mfa_token: str = Field(min_length=10, max_length=100)


class EmailCodeIn(MfaTokenIn):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class MfaToggle(BaseModel):
    enabled: bool


class DuoSettingsIn(BaseModel):
    enabled: bool = False
    client_id: str | None = Field(default=None, max_length=64)
    client_secret: str | None = Field(default=None, max_length=200)   # None = keep, "" = remove
    api_host: str | None = Field(default=None, max_length=255, pattern=r"^$|^[A-Za-z0-9.-]+$")
    username_field: str = Field(default="username", pattern="^(username|email)$")
    portal_url: str | None = Field(default=None, max_length=255)

    @field_validator("portal_url")
    @classmethod
    def _https_only(cls, v):
        v = (v or "").strip()
        if v and not re.match(r"^https://[A-Za-z0-9.-]+(:\d{1,5})?/?$", v):
            raise ValueError("כתובת הפורטל חייבת להתחיל ב-https:// — Duo מקבל רק כתובת חזרה מאובטחת (למשל https://portal.example.com)")
        return v or None


class DuoSettingsOut(BaseModel):
    enabled: bool
    client_id: str | None
    has_secret: bool
    api_host: str | None
    username_field: str
    portal_url: str | None
    users_with_mfa: int = 0


def _fail(detail: str, code: int = 400):
    raise HTTPException(status_code=code, detail=detail)


async def _load_user(db: AsyncSession, user_id) -> User | None:
    return (await db.execute(select(User).options(selectinload(User.group)).where(User.id == UUID(str(user_id))))).scalars().first()


async def _pending_user(db: AsyncSession, token: str) -> tuple[dict, User]:
    try:
        data = await mfa.get_pending(token)
    except mfa.MfaUnavailable as e:
        _fail(str(e), 503)
    if not data:
        _fail("תוקף הכניסה פג — יש להתחבר מחדש", 401)
    user = await _load_user(db, data["user_id"])
    # a password change / logout-all / deactivation after the password step cancels the pending login
    if not user or not user.is_active or (user.token_version or 0) != data["ver"]:
        await mfa.finish_pending(token)
        _fail("תוקף הכניסה פג — יש להתחבר מחדש", 401)
    return data, user


# --- Duo -----------------------------------------------------------------------------------------

@router.post("/auth/mfa/duo/callback")
@limiter.limit("20/minute")
async def duo_callback(request: Request, response: Response, body: DuoCallback, db: AsyncSession = Depends(get_db)):
    """The page /login/duo-callback posts the state and duo_code it got from Duo."""
    try:
        token = await mfa.token_for_state(body.state)
    except mfa.MfaUnavailable as e:
        _fail(str(e), 503)
    if not token:
        _fail("תוקף הכניסה פג — יש להתחבר מחדש", 401)
    data, user = await _pending_user(db, token)
    cfg = await mfa.load_duo(db)
    if not cfg.active or not data.get("redirect_uri"):
        _fail("Duo אינו מוגדר", 400)
    try:
        await mfa.duo_exchange(cfg, user, data["redirect_uri"], body.duo_code)
    except mfa.MfaError as e:
        await mfa.finish_pending(token, body.state)
        await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_DUO_FAILED", module="AUTH",
                              status=401, ip_address=client_ip(request), details={"error": str(e)[:300]})
        _fail(str(e), 401)
    await mfa.finish_pending(token, body.state)
    if data["purpose"] == "enroll":
        user.mfa_enabled = True
        user.mfa_enabled_at = datetime.utcnow()
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_ENABLE", module="AUTH",
                              status=200, ip_address=client_ip(request), details={"by": "self"})
        return {"enrolled": True}
    return await issue_session(db, user, request, "duo", response=response)


@router.post("/auth/mfa/duo/retry", response_model=LoginResponse, response_model_exclude_none=True)
@limiter.limit("10/minute")
async def duo_retry(request: Request, body: MfaTokenIn, db: AsyncSession = Depends(get_db)):
    """'Try Duo again' after it was unreachable: a fresh pending login with a new Duo URL."""
    data, user = await _pending_user(db, body.mfa_token)
    await mfa.finish_pending(body.mfa_token)
    cfg = await mfa.load_duo(db)
    if not cfg.active:
        _fail("Duo אינו מוגדר")
    return await start_second_factor(db, user, request, cfg, data["purpose"])


# --- e-mail fallback -----------------------------------------------------------------------------

@router.post("/auth/mfa/email/send")
@limiter.limit("5/minute")
async def email_send(request: Request, body: MfaTokenIn, db: AsyncSession = Depends(get_db)):
    """Creator only, and only while Duo is unreachable: a one-time 6-digit code to the account e-mail."""
    data, user = await _pending_user(db, body.mfa_token)
    if data["purpose"] != "login" or not is_superuser(user):
        await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_EMAIL_DENIED", module="AUTH",
                              status=403, ip_address=client_ip(request))
        _fail("קוד במייל זמין רק למשתמשי Creator", 403)
    cfg = await mfa.load_duo(db)
    ok, _ = await mfa.duo_health(cfg)
    if ok:
        _fail("Duo זמין — יש להתחבר דרך Duo")
    if not user.email:
        _fail("לחשבון אין כתובת מייל")
    try:
        code = mfa.new_email_code(body.mfa_token, data)
    except mfa.MfaError as e:
        _fail(str(e), 429)
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as e:
        _fail(f"לא ניתן לשלוח מייל: {e}", 503)
    panda = panda_attachment()
    sent, err = await send_html(smtp, [user.email], "קוד כניסה חד-פעמי — RMM CloudApps",
                                mfa.email_code_html(user, code), [panda] if panda else [])
    if not sent:
        _fail(f"שליחת המייל נכשלה: {err}", 502)
    await mfa.save_pending(body.mfa_token, data)
    await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_EMAIL_SENT", module="AUTH",
                          status=200, ip_address=client_ip(request))
    masked = user.email[:2] + "***" + user.email[user.email.find("@"):] if "@" in user.email else "***"
    return {"sent_to": masked, "expires_in": mfa.EMAIL_CODE_TTL}


@router.post("/auth/mfa/email/verify")
@limiter.limit("10/minute")
async def email_verify(request: Request, response: Response, body: EmailCodeIn, db: AsyncSession = Depends(get_db)):
    data, user = await _pending_user(db, body.mfa_token)
    if not is_superuser(user):
        _fail("קוד במייל זמין רק למשתמשי Creator", 403)
    try:
        ok = mfa.check_email_code(body.mfa_token, data, body.code)
    except mfa.MfaError as e:
        await mfa.finish_pending(body.mfa_token)
        _fail(str(e), 401)
    if not ok:
        await mfa.save_pending(body.mfa_token, data)
        await log_audit_event(user_id=user.id, user_name=user.username, action="MFA_EMAIL_FAILED", module="AUTH",
                              status=401, ip_address=client_ip(request))
        left = mfa.EMAIL_MAX_ATTEMPTS - data.get("email_attempts", 0)
        _fail(f"קוד שגוי (נותרו {left} ניסיונות)", 401)
    await mfa.finish_pending(body.mfa_token)
    return await issue_session(db, user, request, "email", response=response)


# --- signed-in user ------------------------------------------------------------------------------

@router.get("/auth/mfa/status")
async def mfa_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    cfg = await mfa.load_duo(db)
    return {"duo_active": cfg.active, "mfa_enabled": bool(user.mfa_enabled), "mfa_enabled_at": user.mfa_enabled_at,
            "can_disable": user_can(user, "users.mfa", "write"), "duo_username": mfa.duo_username(cfg, user)}


@router.post("/auth/mfa/enroll", response_model=LoginResponse, response_model_exclude_none=True)
@limiter.limit("10/minute")
async def mfa_enroll(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Turn two-factor on for yourself: one successful Duo login first, so nobody locks themselves out."""
    if user.mfa_enabled:
        _fail("האימות הדו-שלבי כבר מופעל")
    cfg = await mfa.load_duo(db)
    if not cfg.active:
        _fail("Duo לא הוגדר במערכת — פנה למנהל")
    try:
        out = await start_second_factor(db, user, request, cfg, "enroll")
    except mfa.MfaUnavailable as e:
        _fail(str(e), 503)
    if not out.duo_auth_url:
        _fail(f"Duo אינו זמין כרגע: {out.duo_error}", 503)
    return out


# --- users.mfa (Creator always) -------------------------------------------------------------------

@router.put("/users/{user_id}/mfa")
async def set_user_mfa(user_id: UUID, body: MfaToggle, request: Request, db: AsyncSession = Depends(get_db),
                       actor: User = Depends(check_permission("users.mfa", "write"))):
    """Two-factor on / off for a user — the only way to turn it off. Needs users.mfa:write (Creator always) and, like
    every user management, only for users whose permissions are not higher than the actor's (owner 2026-10-13)."""
    from sqlalchemy.orm import selectinload
    target = (await db.execute(select(User).options(selectinload(User.group)).where(User.id == user_id))).scalars().first()
    if not target:
        _fail("User not found", 404)
    if not is_superuser(actor) and target.id != actor.id:
        from app.routers.users import _group_within_actor
        from app.services.user_groups import groups_of
        if not target.group or not all(_group_within_actor(actor, g) for g in groups_of(target)):
            _fail("אין הרשאה לשנות אימות דו-שלבי של משתמש עם הרשאות גבוהות משלך", 403)
    if body.enabled and not target.mfa_enabled and not (await mfa.load_duo(db)).active:
        _fail("Duo לא מוגדר במערכת — אי אפשר להפעיל אימות דו-שלבי")
    before = bool(target.mfa_enabled)
    target.mfa_enabled = body.enabled
    target.mfa_enabled_at = datetime.utcnow() if body.enabled and not before else (target.mfa_enabled_at if body.enabled else None)
    await db.commit()
    await log_audit_event(user_id=actor.id, user_name=actor.username, action="MFA_ENABLE" if body.enabled else "MFA_DISABLE",
                          module="users", target_id=str(target.id), status=200, ip_address=client_ip(request),
                          details={"user": target.username, "before": before, "after": body.enabled})
    return {"id": str(target.id), "mfa_enabled": target.mfa_enabled}


async def _settings_row(db: AsyncSession) -> SystemSettings:
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
        await db.flush()
    return row


async def _settings_out(db: AsyncSession, row: SystemSettings) -> DuoSettingsOut:
    from sqlalchemy import func
    count = (await db.execute(select(func.count()).select_from(User).where(User.mfa_enabled.is_(True)))).scalar() or 0
    return DuoSettingsOut(enabled=bool(row.duo_enabled), client_id=row.duo_client_id, has_secret=bool(row.duo_client_secret_enc),
                          api_host=row.duo_api_host, username_field=row.duo_username_field or "username",
                          portal_url=row.portal_url, users_with_mfa=count)


@router.get("/auth/duo/settings", response_model=DuoSettingsOut)
async def get_duo_settings(db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    return await _settings_out(db, await _settings_row(db))


@router.put("/auth/duo/settings", response_model=DuoSettingsOut)
async def update_duo_settings(body: DuoSettingsIn, request: Request, db: AsyncSession = Depends(get_db),
                              actor: User = Depends(require_superuser)):
    row = await _settings_row(db)
    before = {"enabled": bool(row.duo_enabled), "client_id": row.duo_client_id, "api_host": row.duo_api_host}
    row.duo_client_id = (body.client_id or "").strip() or None
    row.duo_api_host = (body.api_host or "").strip().lower() or None
    row.duo_username_field = body.username_field
    row.portal_url = (body.portal_url or "").strip().rstrip("/") or None
    if body.client_secret is not None:
        row.duo_client_secret_enc = encrypt_password(body.client_secret.strip()) if body.client_secret.strip() else None
    if body.enabled and not (row.duo_client_id and row.duo_client_secret_enc and row.duo_api_host):
        _fail("להפעלה נדרשים Client ID, Client Secret ו-API hostname")
    row.duo_enabled = body.enabled
    await db.commit()
    await log_audit_event(user_id=actor.id, user_name=actor.username, action="DUO_SETTINGS", module="system",
                          status=200, ip_address=client_ip(request),
                          details={"before": before, "after": {"enabled": body.enabled, "client_id": row.duo_client_id,
                                                               "api_host": row.duo_api_host, "secret_changed": body.client_secret is not None}})
    return await _settings_out(db, row)


@router.post("/auth/duo/test")
async def test_duo(db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    """Health check against Duo with the stored settings (works before 'enabled' is switched on)."""
    cfg = await mfa.load_duo(db)
    cfg.enabled = True
    if not cfg.active:
        _fail("יש לשמור Client ID, Client Secret ו-API hostname")
    ok, err = await mfa.duo_health(cfg)
    return {"ok": ok, "message": "החיבור ל-Duo תקין" if ok else f"החיבור נכשל: {err}"}
