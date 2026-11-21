"""Module switches (system_settings.module_settings). Moved here from /backup/settings on 2026-09-26."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, get_current_user, require_superuser
from app.models.user import User
from app.routers.backup import get_or_create_settings
from app.services import remote_access
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/system", tags=["system"])


class PortfolioSubmodules(BaseModel):
    employees: bool = True
    kb: bool = True
    network_map: bool = True
    diagram: bool = True


class PortfolioModules(BaseModel):
    enabled: bool = True
    submodules: PortfolioSubmodules = PortfolioSubmodules()


class ModuleSettings(BaseModel):
    domain_tracking: bool = True
    internal_kms: bool = True
    mail2priority: bool = True
    whatsapp: bool = True
    wa_relay: bool = True          # «בוט טכנאים» (2026-10-09)
    firewall: bool = True          # FortiGate push (2026-10-10)
    acronis: bool = True
    m365: bool = True
    priority_sync: bool = True     # employees ↔ Priority contacts / companies ↔ customers (2026-10-08)
    ad: bool = True                # local Active Directory push (2026-10-08)
    screenconnect: bool = True     # the computers from ScreenConnect, read-only (2026-10-17)
    cdata: bool = True             # C-Data — Microsoft licences (2026-10-22); changes only behind its own safety switch
    telephony: bool = False        # the company PBX provisioning (2026-11-08) — off until the owner connects it
    voice_ai: bool = False         # «עוזר קולי» — the AI instead of Shidurit (2026-11-14); has its own «on» switch for calls as well
    service_calls: bool = False    # «קריאות שירות» — the technicians' workplace for the Priority tickets (2026-11-20), off until set up
    documents: bool = True         # «ספריית מסמכים» — uploaded documents, attachable to mails (2026-10-27)
    portfolio: PortfolioModules = PortfolioModules()


# «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md): who may open the page — the switches, or any module's settings
HUB_KEYS = ["system.modules", "system.priority", "system.smtp", "mail2priority.settings", "whatsapp.settings", "wa_relay.settings", "firewall.settings", "priority_sync.settings", "m365.settings",
            "acronis.settings", "screenconnect.settings", "telephony.settings", "voice_ai.settings", "service_calls.settings", "cdata.settings", "portfolio.ad", "domains", "kms.general", "companies"]
TOGGLE_KEYS = ("domain_tracking", "internal_kms", "mail2priority", "whatsapp", "wa_relay", "firewall", "acronis", "m365", "priority_sync", "ad", "screenconnect", "telephony", "voice_ai", "service_calls", "cdata", "documents",
               "portfolio", "portfolio.employees", "portfolio.kb", "portfolio.network_map", "portfolio.diagram")


@router.get("/modules", response_model=ModuleSettings)
async def get_modules(db: AsyncSession = Depends(get_db), _user: User = Depends(get_current_user)):
    """Every signed-in user needs the switches to build the menu."""
    settings = await get_or_create_settings(db)
    return ModuleSettings.model_validate(settings.module_settings or {})


@router.put("/modules", response_model=ModuleSettings)
async def update_modules(
    body: ModuleSettings,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("system.modules", "write")),
):
    settings = await get_or_create_settings(db)
    before = settings.module_settings
    settings.module_settings = body.model_dump()
    await db.commit()
    await log_audit_event(
        user_id=current_user.id, user_name=current_user.username, action="MODULES_UPDATE", module="system.modules",
        status=200, ip_address=client_ip(request), details={"before": before, "after": body.model_dump()},
    )
    return body


@router.get("/modules/status")
async def modules_status(db: AsyncSession = Depends(get_db), _u: User = Depends(check_any_permission(HUB_KEYS, "read"))):
    """Every module: on / off, set up, working, a few numbers (services/module_status.py — our DB and Redis only)."""
    from app.services import module_status
    settings = await get_or_create_settings(db)
    ms = ModuleSettings.model_validate(settings.module_settings or {}).model_dump()
    return {"modules": await module_status.status(db, ms), "switches": ms}


@router.get("/security/status")
async def security_status(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """«ניהול» → «אבטחה וגישה»: SSL, login (Duo), remote access — services/security_status.py (Creator only, like the pages)."""
    from app.services import security_status
    return {"modules": await security_status.status(db)}


class ToggleIn(BaseModel):
    enabled: bool


@router.patch("/modules/{key}", response_model=ModuleSettings)
async def toggle_module(key: str, body: ToggleIn, request: Request, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(check_permission("system.modules", "write"))):
    """One switch at a time (the hub's cards) — the other switches are never rewritten from a stale page."""
    from fastapi import HTTPException
    if key not in TOGGLE_KEYS:
        raise HTTPException(status_code=404, detail="מודול לא ידוע")
    settings = await get_or_create_settings(db)
    ms = ModuleSettings.model_validate(settings.module_settings or {}).model_dump()
    before = ms.get(key) if "." not in key and key != "portfolio" else None
    if key == "portfolio":
        before, ms["portfolio"]["enabled"] = ms["portfolio"]["enabled"], body.enabled
    elif key.startswith("portfolio."):
        sub = key.split(".", 1)[1]
        before, ms["portfolio"]["submodules"][sub] = ms["portfolio"]["submodules"][sub], body.enabled
    else:
        ms[key] = body.enabled
    settings.module_settings = ms
    await db.commit()
    if key in ("cdata", "portfolio.licenses"):            # «יומן פעולות» of C-Data has every action of the module
        from app.services.cdata import activity
        await activity.record(db, category="settings", user_name=current_user.username, user_id=current_user.id, ip=client_ip(request),
                              action=("המודול C-Data" if key == "cdata" else "הלשונית «רישיונות» בתיק לקוח") + (" הופעל" if body.enabled else " כובה"),
                              method="PATCH", path=f"/system/modules/{key}", status=200)
    await log_audit_event(
        user_id=current_user.id, user_name=current_user.username, action="MODULE_TOGGLE", module="system.modules",
        status=200, ip_address=client_ip(request), details={"module": key, "before": before, "after": body.enabled},
    )
    return ModuleSettings.model_validate(ms)


# ---------- «ניהול» → «סקירה» ----------

MANAGEMENT_KEYS = ["companies", "system.smtp", "system.modules", "system.backup"]


def _last_backup(path: str):
    import os
    from datetime import datetime
    try:
        files = [os.path.join(path, f) for f in os.listdir(path) if f.endswith(".dump")]
    except OSError:
        return None
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return {"filename": os.path.basename(newest), "created_at": datetime.fromtimestamp(os.path.getmtime(newest)).isoformat(),
            "size": os.path.getsize(newest)}


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), user: User = Depends(check_any_permission(MANAGEMENT_KEYS, "read"))):
    """State of the portal's administrative settings for the «סקירה» page (no secrets)."""
    import asyncio
    from sqlalchemy import func, select
    from app.core.config import settings as app_settings
    from app.dependencies import is_superuser
    from app.models.company import Company
    from app.models.tls import TlsCertificate
    from app.models.user import User as UserModel
    from app.services import system_mail
    s = await get_or_create_settings(db)
    companies = (await db.execute(select(func.count()).select_from(Company))).scalar() or 0
    inactive = (await db.execute(select(func.count()).select_from(Company).where(Company.is_active.is_(False)))).scalar() or 0
    users = (await db.execute(select(func.count()).select_from(UserModel).where(UserModel.is_active.isnot(False)))).scalar() or 0
    mfa = (await db.execute(select(func.count()).select_from(UserModel).where(UserModel.mfa_enabled.is_(True)))).scalar() or 0
    smtp = await system_mail.system_config(db)
    cert = await db.get(TlsCertificate, s.tls_active_cert_id) if s.tls_active_cert_id else None

    def redis_ok():
        import redis
        try:
            return bool(redis.from_url(app_settings.REDIS_URL, socket_timeout=3).ping())
        except Exception:
            return False

    from app.main import app as fastapi_app
    return {
        "version": fastapi_app.version,
        "portal_url": s.portal_url,
        "companies": {"total": companies, "inactive": inactive},
        "users": {"active": users, "mfa": mfa},
        "smtp": {"configured": system_mail.is_server(smtp), "host": smtp.host if smtp else None,
                 "sender": smtp.sender_email if smtp else None},
        "backup": {"auto": bool(s.auto_backup_enabled), "day": s.auto_backup_day, "hour": s.auto_backup_hour,
                   "last": await asyncio.to_thread(_last_backup, s.backup_path or "data/backups")},
        "tls": {"https": bool(s.tls_https), "not_after": cert.not_after.isoformat() if cert and cert.not_after else None,
                "domains": cert.domains if cert else None},
        "duo": {"enabled": bool(s.duo_enabled)},
        "remote": {k: v for k, v in remote_access.normalize(s.remote_access).items() if k in ("enabled", "sso_enabled", "tunnel_url")},
        "redis": await asyncio.to_thread(redis_ok),
        "modules": s.module_settings or {},
        "is_superuser": is_superuser(user),
    }
