"""
ScreenConnect — the computers of the customers, READ-ONLY (docs/screenconnect/README.md). The portal reads sessions from
the owner's on-premise ScreenConnect through the RESTful API Manager extension (four read methods only,
services/screenconnect/client.py); nothing is ever created, changed or sent in ScreenConnect.

GET  /screenconnect/settings                 the connection (the secret never returned)            screenconnect.settings read
PUT  /screenconnect/settings                 save (empty secret = keep)                             screenconnect.settings write
POST /screenconnect/settings/check           one read that matches nothing: secret / extension / format   idem
POST /screenconnect/sync                     «סנכרון עכשיו» — a full list in Celery                  idem
GET  /screenconnect/sync/status              the last sync and the request log                      screenconnect.settings read
GET  /screenconnect/overview                 totals, versions, systems                              screenconnect.view
GET  /screenconnect/machines                 every computer (removed ones with ?removed=1)          screenconnect.view
GET  /screenconnect/machines/{id}            one computer: everything + links                       screenconnect.view | portfolio.screenconnect (linked group)
POST /screenconnect/machines/{id}/refresh    read this computer from ScreenConnect now              idem
GET  /screenconnect/groups                   the groups (CustomProperty1), links, suggestions       screenconnect.view | screenconnect.settings
PUT  /screenconnect/groups/link              a group → a company (or unlink) — only on the module page  screenconnect.settings write
GET  /screenconnect/company/{id}             «תיק לקוח» → «מחשבים»: its groups and computers (read-only)  screenconnect.view | portfolio.screenconnect
"""
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.screenconnect import ScGroupLink, ScMachine, ScRequest, ScSettings
from app.models.user import User
from app.services.screenconnect import groups as sc_groups, parse, store, sync
from app.services.screenconnect.client import ScError, clean_base, clean_ip, host_is_ip
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/screenconnect", tags=["screenconnect"])
view = check_permission("screenconnect.view", "read")
view_any = check_any_permission(["screenconnect.view", "portfolio.screenconnect"], "read")
groups_read = check_any_permission(["screenconnect.view", "screenconnect.settings"], "read")
settings_read = check_permission("screenconnect.settings", "read")
settings_write = check_permission("screenconnect.settings", "write")
link_write = check_permission("screenconnect.settings", "write")       # only on the module page (owner 2026-10-18)


def _iso(v):
    return v.isoformat() if v else None


# ---------- settings ----------

def _settings_out(row: ScSettings) -> dict:
    return {"enabled": row.enabled, "base_url": row.base_url, "connect_ip": row.connect_ip, "secret_is_set": bool(row.secret_enc),
            "verify_tls": row.verify_tls, "host_group": row.host_group or store.DEFAULT_GROUP,
            "link_template": row.link_template or "", "link_default": store.DEFAULT_LINK, "link_fields": list(store.LINK_FIELDS),
            "full_minutes": row.full_minutes, "delta_minutes": row.delta_minutes,
            "last_check_at": _iso(row.last_check_at), "last_check_ok": row.last_check_ok, "last_error": row.last_error,
            "last_full_at": _iso(row.last_full_at), "last_delta_at": _iso(row.last_delta_at), "last_sync": row.last_sync or {},
            "updated_at": _iso(row.updated_at), "updated_by": row.updated_by}


class SettingsIn(BaseModel):
    enabled: bool = False
    base_url: str = Field("", max_length=255)
    connect_ip: str = Field("", max_length=64)
    secret: Optional[str] = Field(None, max_length=500)          # empty = keep the stored one
    verify_tls: bool = True
    host_group: str = Field("", max_length=120)
    link_template: str = Field("", max_length=500)                # empty = store.DEFAULT_LINK
    full_minutes: int = Field(60, ge=0, le=1440)                  # 0 = only by «סנכרון עכשיו»
    delta_minutes: int = Field(5, ge=0, le=120)                   # 0 = no automatic changes

    @field_validator("full_minutes")
    @classmethod
    def _full(cls, v: int) -> int:
        if 0 < v < 15:
            raise ValueError("רשימה מלאה: 0 (רק ידני) או 15–1440 דקות")
        return v


def _clean_in(body: SettingsIn) -> tuple[Optional[str], Optional[str]]:
    try:
        url = clean_base(body.base_url) if body.base_url.strip() else None
        ip = clean_ip(body.connect_ip)
    except ScError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if url and body.verify_tls and host_is_ip(url):      # the certificate is for the name — an IP here always fails TLS
        raise HTTPException(status_code=422, detail="בשדה «כתובת השרת» צריך את השם שהתעודה שלו תקפה (למשל https://9119.co.il); "
                                                    "את ה-IP הפנימי מזינים בשדה «כתובת IP פנימית»")
    return url, ip


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return _settings_out(await store.get_or_create(db))


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await store.get_or_create(db)
    url, ip = _clean_in(body)
    secret = (body.secret or "").strip()
    if body.enabled and not (url and (secret or row.secret_enc)):
        raise HTTPException(status_code=422, detail="לסנכרון אוטומטי צריך כתובת שרת וסוד")
    changed = {k for k, a, b in (("base_url", url, row.base_url), ("connect_ip", ip, row.connect_ip), ("verify_tls", body.verify_tls, row.verify_tls),
                                 ("enabled", body.enabled, row.enabled)) if a != b}
    if secret:
        row.secret_enc = encrypt_password(secret)
        changed.add("secret")
    if changed & {"base_url", "connect_ip", "secret", "verify_tls"}:
        row.last_check_ok, row.last_check_at, row.last_error = None, None, None
    row.enabled, row.base_url, row.connect_ip, row.verify_tls = body.enabled, url, ip, body.verify_tls
    row.host_group = body.host_group.strip() or store.DEFAULT_GROUP
    try:
        row.link_template = store.check_template(body.link_template) or None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    row.full_minutes, row.delta_minutes = body.full_minutes, body.delta_minutes
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="SC_SETTINGS", module="screenconnect", status=200,
                          ip_address=client_ip(request), details={"changed": sorted(changed), "base_url": url, "connect_ip": ip,
                                                                   "enabled": body.enabled})
    return _settings_out(row)


class CheckIn(BaseModel):
    base_url: str = Field("", max_length=255)
    connect_ip: str = Field("", max_length=64)
    secret: Optional[str] = Field(None, max_length=500)          # empty = the stored one
    verify_tls: bool = True


@router.post("/settings/check")
async def check_settings(body: CheckIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Checks what is in the form (before saving); saves only the result of the check. A connection that fails is
    diagnosed step by step (DNS → TCP → TLS, no HTTP) so the page says where it stops."""
    row = await store.get_or_create(db)
    url, ip = _clean_in(SettingsIn(base_url=body.base_url, connect_ip=body.connect_ip, verify_tls=body.verify_tls))
    client = None
    from app.core.secret_guard import same_target, secret_for_test
    from app.services.mail2priority.settings_store import decrypt
    secret = secret_for_test(body.secret, decrypt(row.secret_enc) if row.secret_enc else "",
                             same_target([url, ip], [row.base_url, row.connect_ip or ""]))
    try:
        client = store.build_client(row, "check", user.username, base_url=url, secret=secret or None,
                                    connect_ip=ip or "", verify=body.verify_tls)
        res = await sync.check(client)
        ok, error = True, None
    except ScError as e:
        res, ok, error = {"ok": False, "error": str(e)}, False, str(e)
        if client is not None and e.status is None:
            res["details"] = await client.diagnose()
    same = url == row.base_url and ip == row.connect_ip and not (body.secret or "").strip() and body.verify_tls == row.verify_tls
    if same:
        row.last_check_at, row.last_check_ok, row.last_error = datetime.now(timezone.utc), ok, error
        await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="SC_CHECK", module="screenconnect", status=200 if ok else 502,
                          ip_address=client_ip(request), details={"base_url": url, "connect_ip": ip, "ok": ok, "error": error})
    return res


@router.post("/sync")
async def sync_now(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.tasks.screenconnect_tasks import is_running, screenconnect_sync_now
    if not store.configured(await store.get_or_create(db)):
        raise HTTPException(status_code=422, detail="קודם מגדירים כתובת שרת וסוד")
    if is_running():
        raise HTTPException(status_code=409, detail="סנכרון כבר רץ")
    screenconnect_sync_now.delay(user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="SC_SYNC", module="screenconnect", status=202,
                          ip_address=client_ip(request), details={})
    return {"queued": True}


@router.get("/sync/status")
async def sync_status(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    from app.tasks.screenconnect_tasks import is_running
    row = await store.get_or_create(db)
    reqs = (await db.execute(select(ScRequest).order_by(desc(ScRequest.id)).limit(60))).scalars().all()
    return {"running": is_running(), "last_sync": row.last_sync or {}, "last_full_at": _iso(row.last_full_at), "last_delta_at": _iso(row.last_delta_at),
            "requests": [{"id": r.id, "method": r.method, "status": r.status, "duration_ms": r.duration_ms, "items": r.items, "size": r.size,
                          "error": r.error, "source": r.source, "user_name": r.user_name, "created_at": _iso(r.created_at)} for r in reqs]}


# ---------- computers ----------

def _row(m: ScMachine, comp: Optional[tuple[str, str]] = None) -> dict:
    return {"session_id": m.session_id, "name": m.name, "group_key": m.group_key, "group": m.group_raw,
            "company_id": comp[0] if comp else None, "company": comp[1] if comp else None, "status": m.status,
            "machine_name": m.machine_name, "domain": m.domain, "user_name": m.user_name, "os_name": m.os_name, "os_version": m.os_version,
            "is_server": m.is_server, "manufacturer": m.manufacturer, "model": m.model, "serial": m.serial, "cpu": m.cpu,
            "cpu_cores": m.cpu_cores, "ram_mb": m.ram_mb, "private_ip": m.private_ip, "public_ip": m.public_ip, "mac": m.mac,
            "client_version": m.client_version, "props": m.props or [], "last_connected_at": _iso(m.last_connected_at),
            "last_disconnected_at": _iso(m.last_disconnected_at), "online_since": _iso(m.online_since), "last_boot_at": _iso(m.last_boot_at),
            "last_activity_at": _iso(m.last_activity_at), "created_in_sc_at": _iso(m.created_in_sc_at), "first_seen_at": _iso(m.first_seen_at),
            "synced_at": _iso(m.synced_at), "removed_at": _iso(m.removed_at)}


def _newest_version(machines) -> Optional[str]:
    versions = [m.client_version for m in machines if parse.version_tuple(m.client_version) > (0, 0)]
    return max(versions, key=parse.version_tuple) if versions else None


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    row = await store.get_or_create(db)
    ms = (await db.execute(select(ScMachine).where(ScMachine.removed_at.is_(None)))).scalars().all()
    linked = await sc_groups.company_names_by_group(db)
    newest = _newest_version(ms)
    status = Counter(m.status for m in ms)
    week = datetime.now(timezone.utc) - timedelta(days=7)
    removed_week = len((await db.execute(select(ScMachine.session_id).where(ScMachine.removed_at >= week))).all())
    return {
        "configured": store.configured(row), "enabled": row.enabled, "last_sync": row.last_sync or {}, "last_full_at": _iso(row.last_full_at),
        "newest_version": newest,
        "totals": {"machines": len(ms), "online": status["online"], "offline": status["offline"], "never": status["never"],
                   "servers": sum(m.is_server for m in ms), "groups": len({m.group_key for m in ms if m.group_key}),
                   "linked_groups": len({m.group_key for m in ms if m.group_key in linked}),
                   "unlinked": sum(1 for m in ms if m.group_key not in linked),
                   "old_agent": sum(1 for m in ms if newest and m.status != "never" and parse.version_tuple(m.client_version) < parse.version_tuple(newest)),
                   "removed_week": removed_week},
        "versions": Counter(m.client_version or "—" for m in ms).most_common(),
        "systems": Counter(m.os_name or "—" for m in ms).most_common(15),
    }


@router.get("/machines")
async def machines(removed: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    q = select(ScMachine)
    if not removed:
        q = q.where(ScMachine.removed_at.is_(None))
    linked = await sc_groups.company_names_by_group(db)
    return [_row(m, linked.get(m.group_key)) for m in (await db.execute(q)).scalars()]


async def _machine_scoped(db: AsyncSession, user: User, session_id: str) -> tuple[ScMachine, Optional[tuple[str, str]]]:
    m = await db.get(ScMachine, session_id.lower())
    if not m:
        raise HTTPException(status_code=404, detail="המחשב לא נמצא")
    comp = (await sc_groups.company_names_by_group(db)).get(m.group_key)
    if not user_can(user, "screenconnect.view", "read") and not comp:
        raise HTTPException(status_code=403, detail="המחשב לא שייך לחברה")
    return m, comp


@router.get("/machines/{session_id}")
async def machine(session_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    m, comp = await _machine_scoped(db, user, session_id)
    row = await store.get_or_create(db)
    return {**_row(m, comp), "data": m.data or {}, "links": store.links(row, m.session_id, m.props, m.machine_name, m.name), "missing_count": m.missing_count}


@router.post("/machines/{session_id}/refresh")
async def refresh_machine(session_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    m, _comp = await _machine_scoped(db, user, session_id)
    row = await store.get_or_create(db)
    try:
        client = store.build_client(row, "machine", user.username)
        fresh = await sync.refresh_one(db, client, m.session_id)
    except ScError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if fresh is None:
        raise HTTPException(status_code=404, detail="ScreenConnect לא מצא את המחשב (אולי נמחק שם)")
    return await machine(m.session_id, db, user)


# ---------- groups ↔ companies ----------

@router.get("/groups")
async def groups(db: AsyncSession = Depends(get_db), _u: User = Depends(groups_read)):
    return await sc_groups.summary(db)


class LinkIn(BaseModel):
    group_key: str = Field(..., max_length=255)
    company_id: Optional[str] = Field(None, max_length=64)        # None = unlink


@router.put("/groups/link")
async def link_group(body: LinkIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(link_write)):
    key = parse.group_key(body.group_key)
    if not key:
        raise HTTPException(status_code=422, detail="למחשבים בלי קבוצה אין שיוך")
    existing = await db.get(ScGroupLink, key)
    before = str(existing.company_id) if existing else None
    if not body.company_id:
        if existing:
            await db.delete(existing)
    else:
        try:
            company = await db.get(Company, uuid.UUID(body.company_id))
        except ValueError:
            company = None
        if not company:
            raise HTTPException(status_code=404, detail="החברה לא נמצאה")
        if not (await db.execute(select(ScMachine.session_id).where(ScMachine.group_key == key).limit(1))).first():
            raise HTTPException(status_code=404, detail="אין מחשבים בקבוצה הזו")
        # one group ↔ one company; another link only after cancelling this one (owner 2026-10-21)
        if existing and existing.company_id != company.id:
            cur = await db.get(Company, existing.company_id)
            raise HTTPException(status_code=409, detail=f"הקבוצה כבר משויכת לחברה «{cur.name if cur else existing.company_id}» — בטלו את השיוך קודם")
        taken = (await db.execute(select(ScGroupLink).where(ScGroupLink.company_id == company.id, ScGroupLink.group_key != key).limit(1))).scalars().first()
        if taken:
            raise HTTPException(status_code=409, detail=f"לחברה «{company.name}» כבר משויכת הקבוצה «{taken.group_key}» — בטלו אותה קודם")
        if existing:
            existing.company_id, existing.linked_by, existing.linked_at = company.id, user.username, datetime.now(timezone.utc)
        else:
            db.add(ScGroupLink(group_key=key, company_id=company.id, linked_by=user.username))
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="SC_GROUP_LINK", module="screenconnect", status=200,
                          ip_address=client_ip(request), target_id=body.company_id or before,
                          details={"group": key, "before": before, "after": body.company_id})
    return {"ok": True}


@router.get("/company/{company_id}")
async def company_view(company_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    try:
        company = await db.get(Company, uuid.UUID(company_id))
    except ValueError:
        company = None
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    row = await store.get_or_create(db)
    keys = await sc_groups.keys_of_company(db, company.id)
    ms = (await db.execute(select(ScMachine).where(ScMachine.group_key.in_(keys), ScMachine.removed_at.is_(None)))).scalars().all() if keys else []
    comp = (str(company.id), company.name)
    counts = Counter(m.group_key for m in ms)
    spell = {m.group_key: Counter() for m in ms}
    for m in ms:
        spell[m.group_key][m.group_raw or ""] += 1
    return {
        "configured": store.configured(row), "last_full_at": _iso(row.last_full_at),
        "groups": [{"group_key": k, "label": (spell[k].most_common(1)[0][0] if spell.get(k) else "") or k, "machines": counts.get(k, 0)} for k in keys],
        "machines": [_row(m, comp) for m in ms],
    }

