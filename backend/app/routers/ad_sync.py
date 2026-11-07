"""
Local Active Directory of the companies (services/ad_sync/, docs/AD_SYNC.md).

POST /integrations/ad/sync                    the push of the script (PUBLIC: only the company token — Bearer)
GET  /ad-sync/company/{id}                    state, options                                     portfolio.ad read
PUT  /ad-sync/company/{id}                    options / on-off                                   portfolio.ad write
POST /ad-sync/company/{id}/token              a new token (shown once; the old one stops)       portfolio.ad write
DELETE /ad-sync/company/{id}/token            no token = pushes are refused                      portfolio.ad write
POST /ad-sync/company/{id}/unpin              forget the pinned domain (moved / renamed)         portfolio.ad write
GET  /ad-sync/company/{id}/script             the PowerShell script (no token inside)           portfolio.ad read
GET  /ad-sync/company/{id}/users              our copy of the AD users                           portfolio.ad read
POST /ad-sync/company/{id}/reapply            the employees again from our copy (after options)  portfolio.ad write
GET  /ad-sync/company/{id}/uninstall-script   a script that removes the task and the files from the server   read
POST /ad-sync/company/{id}/disconnect         stop it from the portal: token revoked (+ our copy of the users) write
"""
import json
import re
import secrets
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.ad_sync import AdSyncSource, AdUser
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.services.ad_sync import push as ad
from app.services.ad_sync.script import SCRIPT_VERSION, render, render_uninstall
from app.services.ad_sync.settings import normalize
from app.utils.audit_logger import log_audit_event
from app.utils.push_body import BodyTooLarge, ip_over_limit, read_body

router = APIRouter(tags=["ad-sync"])
read = check_permission("portfolio.ad", "read")
write = check_permission("portfolio.ad", "write")
MAX_BODY = 25 * 1024 * 1024
IP_PER_MINUTE = 30           # pushes per source address per minute, before anything is read (audit 2026-11-06)


def _iso(v):
    return v.isoformat() if v else None


# ---------- the push (public) ----------

@router.post("/integrations/ad/sync")
async def push(request: Request, db: AsyncSession = Depends(get_db)):
    """The script's push: Authorization: Bearer <token> (or «sync_token» in the body). Never says which part failed."""
    ip0 = client_ip(request)
    if ip_over_limit(ip0, "ad", IP_PER_MINUTE):
        return JSONResponse({"detail": "too many requests"}, status_code=429)
    auth = request.headers.get("authorization") or ""
    found: dict = {}

    async def verify(head: bytes) -> None:
        """The token before the rest of the body is read: the Bearer header, or «sync_token» inside the first bytes of the body."""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        else:
            m = re.search(r'"sync_token"\s*:\s*"([^"\\]{0,200})"', head.decode("utf-8-sig", "replace"))
            token = m.group(1) if m else ""
        found["src"] = await ad.source_for(db, token)

    try:
        if auth.lower().startswith("bearer "):
            await verify(b"")
            raw = await read_body(request, MAX_BODY)
        else:
            raw = await read_body(request, MAX_BODY, verify)
    except BodyTooLarge:
        return JSONResponse({"detail": "too large"}, status_code=413)
    except ad.PushError as e:
        return JSONResponse({"detail": str(e)}, status_code=e.status)
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(payload, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JSONResponse({"detail": "invalid JSON"}, status_code=400)
    src = found["src"]
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    if not module_enabled(await get_module_settings(db), "ad"):      # «ניהול» → «מודולים»: AD off — refused like a bad token
        return JSONResponse({"detail": "invalid token"}, status_code=401)
    try:                                   # one push a minute per company (a loop or a leaked token cannot flood)
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        if not r.set(f"ad:push:{src.company_id}", "1", nx=True, ex=50):
            return JSONResponse({"detail": "too many pushes — at most one a minute"}, status_code=429)
    except Exception:
        pass
    ip = client_ip(request)
    src.portal_host = (request.headers.get("host") or "")[:255] or None     # which portal address the script uses (remote-access wizard)
    try:
        res = await ad.handle(db, src, payload, ip)
    except ad.PushError as e:
        return JSONResponse({"detail": str(e)}, status_code=e.status)
    await log_audit_event(user_id=None, user_name="AD push", action="AD_PUSH", module="ad_sync", target_id=str(src.company_id),
                          ip_address=ip, details={"users": res["users"], "removed": res["removed"], "employees": res["employees"],
                                                  "host": src.last_host, "domain": src.last_domain})
    return res


# ---------- the company's tab ----------

async def _company(db: AsyncSession, cid: UUID) -> Company:
    c = await db.get(Company, cid)
    if not c:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return c


async def _source(db: AsyncSession, cid: UUID, create: bool = False) -> Optional[AdSyncSource]:
    s = await db.get(AdSyncSource, cid)
    if s is None and create:
        s = AdSyncSource(company_id=cid, enabled=True, options=normalize({}))
        db.add(s)
        await db.flush()
    return s


async def _state(db: AsyncSession, company: Company, s: Optional[AdSyncSource]) -> dict:
    from app.models.m365 import M365Tenant
    opts = normalize(s.options if s else {})
    users = dict((await db.execute(select(AdUser.enabled, func.count()).where(AdUser.company_id == company.id, AdUser.deleted_at.is_(None))
                                   .group_by(AdUser.enabled))).all())
    emps = (await db.execute(select(func.count()).select_from(Employee).where(Employee.company_id == company.id, Employee.source == "ad"))).scalar()
    # waiting for the approval on THIS tab: what AD brought (owner 2026-10-19: the M365 people of the company were counted too)
    pending = (await db.execute(select(func.count()).select_from(Employee).where(
        Employee.company_id == company.id, Employee.source == "ad", Employee.m365_pending.isnot(None),
        Employee.m365_pending["approved"].astext.is_(None), Employee.delete_due_at.is_(None)))).scalar()
    m365 = (await db.execute(select(M365Tenant.id).where(M365Tenant.company_id == company.id).limit(1))).first() is not None
    now = datetime.now(timezone.utc)
    stale = bool(s and s.token_hash and (not s.last_push_at or (now - s.last_push_at).total_seconds() > opts["stale_hours"] * 3600))
    from app.services.portal_address import direct_base
    return {"push_url": await direct_base(db), "company_id": str(company.id), "company": company.name, "configured": bool(s and s.token_hash), "enabled": bool(s and s.enabled),
            "token_hint": s.token_hint if s else None, "token_created_at": _iso(s.token_created_at) if s else None,
            "token_created_by": s.token_created_by if s else None, "pinned_domain": s.pinned_domain if s else None,
            "last_push_at": _iso(s.last_push_at) if s else None, "last_ip": s.last_ip if s else None, "last_host": s.last_host if s else None,
            "last_domain": s.last_domain if s else None, "script_version": s.script_version if s else None, "latest_version": SCRIPT_VERSION,
            "last_counts": s.last_counts if s else None, "last_error": s.last_error if s else None, "last_error_at": _iso(s.last_error_at) if s else None,
            "stale": stale, "options": opts, "users_enabled": users.get(True, 0), "users_disabled": users.get(False, 0),
            "employees_from_ad": emps, "pending_priority": pending, "m365_connected": m365,
            "environment": s.environment if s else None, "environment_at": _iso(s.environment_at) if s else None,
            "primary": opts["primary"] if opts["primary"] != "auto" else ("m365" if m365 else "ad")}


@router.get("/ad-sync/companies")
async def companies(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """Companies with an AD token (the «Active Directory» module page in «ניהול» → «מודולים»)."""
    rows = (await db.execute(select(AdSyncSource, Company.name).join(Company, Company.id == AdSyncSource.company_id)
                             .where(AdSyncSource.token_hash.isnot(None)).order_by(Company.name))).all()
    now = datetime.now(timezone.utc)
    out = []
    for s, name in rows:
        opts = normalize(s.options)
        out.append({"company_id": str(s.company_id), "company": name, "enabled": s.enabled, "last_push_at": _iso(s.last_push_at),
                    "last_host": s.last_host, "last_domain": s.last_domain, "script_version": s.script_version,
                    "latest_version": SCRIPT_VERSION, "last_error": s.last_error,
                    "stale": not s.last_push_at or (now - s.last_push_at).total_seconds() > opts["stale_hours"] * 3600,
                    "users": (s.last_counts or {}).get("users")})
    return out


@router.get("/ad-sync/company/{cid}")
async def state(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    company = await _company(db, cid)
    return await _state(db, company, await _source(db, cid))


class OptionsIn(BaseModel):
    enabled: bool = True
    options: dict = {}


@router.put("/ad-sync/company/{cid}")
async def save(cid: UUID, body: OptionsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    company = await _company(db, cid)
    s = await _source(db, cid, create=True)
    s.enabled, s.options = body.enabled, normalize(body.options)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="AD_SYNC_SETTINGS", module="ad_sync", target_id=str(cid),
                          ip_address=client_ip(request), details={"company": company.name, "enabled": body.enabled, "options": s.options})
    return await _state(db, company, s)


@router.post("/ad-sync/company/{cid}/token")
async def new_token(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """A new token — shown ONCE here (only its hash is kept); the previous one stops working."""
    from app.services.portal_address import direct_base
    company = await _company(db, cid)
    s = await _source(db, cid, create=True)
    token = "cad_" + secrets.token_urlsafe(32)
    s.token_hash, s.token_hint = ad.token_hash(token), token[:10]
    s.token_created_at, s.token_created_by, s.enabled = datetime.now(timezone.utc), user.username, True
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="AD_SYNC_TOKEN", module="ad_sync", target_id=str(cid),
                          ip_address=client_ip(request), details={"company": company.name, "hint": s.token_hint})
    url = await direct_base(db, request)        # the server pushes to the DIRECT address, never the tunnel (owner 2026-10-18)
    return {"token": token, "install": f'powershell -NoProfile -ExecutionPolicy Bypass -File .\\cloudapps-ad-sync.ps1 -Install -Token {token}',
            "portal_url": url, "state": await _state(db, company, s)}


@router.delete("/ad-sync/company/{cid}/token")
async def drop_token(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    company = await _company(db, cid)
    s = await _source(db, cid)
    if s:
        s.token_hash = s.token_hint = None
        await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="AD_SYNC_TOKEN_REVOKE", module="ad_sync", target_id=str(cid),
                          ip_address=client_ip(request), details={"company": company.name})
    return await _state(db, company, s)


@router.post("/ad-sync/company/{cid}/unpin")
async def unpin(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    company = await _company(db, cid)
    s = await _source(db, cid)
    if s:
        s.pinned_domain = None
        await db.commit()
    return await _state(db, company, s)


@router.get("/ad-sync/company/{cid}/script")
async def script(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """The script for this company (its options inside, never the token — «-Install -Token» stores it on the server)."""
    from app.services.portal_address import NO_DIRECT, direct_base
    company = await _company(db, cid)
    s = await _source(db, cid)
    url = await direct_base(db, request)        # the server pushes to the DIRECT address, never the tunnel (owner 2026-10-18)
    if not url:
        raise HTTPException(status_code=409, detail=NO_DIRECT)
    text = render(company.name, url, normalize(s.options if s else {}),
                  datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    return Response(("﻿" + text).encode("utf-8"), media_type="text/plain; charset=utf-8",      # BOM: PowerShell 5.1 reads UTF-8
                    headers={"Content-Disposition": 'attachment; filename="cloudapps-ad-sync.ps1"'})


@router.get("/ad-sync/company/{cid}/users")
async def users(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    await _company(db, cid)
    s = await _source(db, cid)
    opts = normalize(s.options if s else {})
    rows = (await db.execute(select(AdUser).where(AdUser.company_id == cid).order_by(AdUser.display_name))).scalars().all()
    return [{"guid": u.object_guid, "sam": u.sam, "upn": u.upn, "name": u.display_name, "mail": u.mail, "mobile": u.mobile, "phone": u.phone,
             "title": u.title, "department": u.department, "office": u.office, "manager": u.manager, "enabled": u.enabled,
             "deleted": u.deleted_at is not None, "last_logon": _iso(u.last_logon), "when_changed": _iso(u.when_changed),
             "person": ad.is_person(u, opts), "dn": u.dn} for u in rows]


@router.post("/ad-sync/company/{cid}/reapply")
async def reapply(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    """The employees again from our copy of the users (e.g. after the exclusions changed) — no push needed."""
    company = await _company(db, cid)
    s = await _source(db, cid)
    counts = await ad.apply_employees(db, company, normalize(s.options if s else {}))
    await db.commit()
    return counts


@router.post("/ad-sync/company/{cid}/environment/refresh")
async def refresh_environment(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    """Asks the script for the environment again (domain / DCs / network): the next push gets want_environment."""
    company = await _company(db, cid)
    s = await _source(db, cid)
    if s is None:
        raise HTTPException(status_code=404, detail="AD לא הוגדר לחברה זו")
    s.environment_at = None
    await db.commit()
    return await _state(db, company, s)


@router.get("/ad-sync/company/{cid}/uninstall-script")
async def uninstall_script(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """Removes the scheduled task and %ProgramData%\\CloudApps\\ADSync (script, token, log) from the customer's server."""
    company = await _company(db, cid)
    text = render_uninstall(company.name, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    return Response(("\ufeff" + text).encode("utf-8"), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="cloudapps-ad-remove.ps1"'})


class DisconnectIn(BaseModel):
    purge_users: bool = False          # also delete our copy of the AD users (the employees stay)


@router.post("/ad-sync/company/{cid}/disconnect")
async def disconnect(cid: UUID, body: DisconnectIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """From the portal side: the token stops at once (a script left on the server can no longer send anything)."""
    from sqlalchemy import delete as sa_delete
    company = await _company(db, cid)
    s = await _source(db, cid)
    if s:
        s.token_hash = s.token_hint = None
        s.enabled, s.pinned_domain = False, None
    purged = 0
    if body.purge_users:
        purged = (await db.execute(sa_delete(AdUser).where(AdUser.company_id == cid))).rowcount or 0
        s.environment, s.environment_at = None, None
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="AD_SYNC_DISCONNECT", module="ad_sync", target_id=str(cid),
                          ip_address=client_ip(request), details={"company": company.name, "purged_users": purged})
    return {"purged_users": purged, "state": await _state(db, company, s)}
