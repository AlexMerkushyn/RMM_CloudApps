"""
Telephony — the company PBX (Asterisk / FreePBX), docs/asterisc/. The portal manages ONLY provisioning through the narrow helper
`pbx-portal-helper` on the PBX over SSH (services/pbx/); routes, trunks and the dialplan are never touched. Stage 1: the connection,
the status, the internal numbers of the portal users and the search by phone — everything here only READS the PBX.

GET  /telephony/settings                     the connection (the private key is never returned; the public key to put on the PBX)   telephony.settings read
PUT  /telephony/settings                     address, port, user, the pinned host key, on / demo                                      telephony.settings write
POST /telephony/settings/keypair             a new SSH key pair of the portal (the old one stops working on the PBX)                  telephony.settings write
POST /telephony/settings/check               one `status` call with the SAVED settings                                                telephony.settings write
GET  /telephony/status                       the PBX state (helper version, certificate, registrations, files), live (cached 10 s)    telephony.view
GET  /telephony/extensions                   the internal numbers of the PBX with the portal user of each                              telephony.view
GET  /telephony/users                        the portal users with their internal number                                               telephony.settings read
PUT  /telephony/users/{id}/extension         set / clear the internal number of a portal user                                          telephony.settings write
GET  /telephony/search?q=                    employee / company by a phone number (portfolio.employees read as well)                   telephony.view

Stage 2 (every change goes to the PBX first; the portal keeps it only when the PBX accepted it):
GET    /telephony/phones                     the list + PBX view (last fetch, registered), the difference, «טלפונים חדשים»          telephony.phones read
POST   /telephony/phones                     add MAC → number (non-ALE MAC needs confirm_non_ale)                                     telephony.phones write
PUT    /telephony/phones/{mac}               change number / model / note;  DELETE …?confirm_removals=                               telephony.phones write
POST   /telephony/phones/import | /sync      first import from the PBX;  sync to_pbx (portal = truth) / from_pbx (confirm)           telephony.phones write
POST   /telephony/phones/assign              a new phone (reported by the PBX) gets its number                                         telephony.assign write
GET    /telephony/template                   the template on the PBX + the versions kept here                                         telephony.template read
POST   /telephony/template/unmirror          the current template with Hebrew values in the normal order (nothing saved)             telephony.template write
GET/PUT /telephony/blf, POST /telephony/blf/generate  the BLF buttons from a list of numbers: saved here, laid over the template (nothing saved on the PBX until «שמירה»)  telephony.template
POST   /telephony/template/preview           what saving this XML would do (kept / dropped / difference)                              telephony.template write
GET    /telephony/monitor                    the monitor: settings + the state of every number with a desk phone                      telephony.view | settings
GET    /telephony/restrictions            stage C1: the limits of the PBX as they are (routes, trunk channels, PIN sets, devices per number), read-only      telephony.restrictions
GET | PUT /telephony/security              stage B: security events and thresholds / working hours / recipients                       telephony.settings
POST   /telephony/security/events/{id}/ack | /security/ack-all   «בדקתי» — out of the bell, kept in the history       telephony.settings write
PUT    /telephony/monitor                    the monitor's settings (on / off, minutes, working hours and days, numbers to ignore)     telephony.settings write
GET    /telephony/calls                      the journal (mine / all, missed, company, number, dates)                                  telephony.calls_own | calls_all
GET    /telephony/live/stream                server-sent events: a tick when a call changed → the page asks /live (instead of polling every 3 s)  telephony.calls_own | calls_all
GET    /telephony/live                       my calls that are on now or were answered a moment ago (the page polls it; one tab acts)  telephony.calls_own | calls_all
PUT    /telephony/me/popup                   what the browser does when my call is answered: auto | button | off                      telephony.calls_own | calls_all
POST   /telephony/ext/{ext}/rotate        «החלפת סיסמת מספר»: a new SIP secret by the helper (never returned); desk phones fetch it, Linphone needs a new QR   telephony.settings write
GET/POST /telephony/admin-password, POST …/reveal  the one admin password of the M7 phones: set (generated or typed), status, audited look   telephony.settings
GET    /telephony/stats/companies?month=YYYY-MM  minutes of talk per company for one calendar month (all companies; the page makes the CSV)  telephony.calls_all
GET    /telephony/stats                      minutes per company, calls per technician / hour / weekday, missed share (days 7–365)        telephony.calls_all
POST   /telephony/calls/{id}/callback        «חזרנו ללקוח» on a missed call                                                            telephony.calls_own | calls_all
GET    /telephony/me/devices                 my number and the devices on it (routers/telephony_dial.py)                               telephony.calls_own | calls_all
POST   /telephony/calls/{id}/dial            «התקשרות חזרה»: the PBX rings my phone, then calls the number of that call (helper ≥ 9)     telephony.calls_own | calls_all
GET    /telephony/numbers | POST | DELETE    numbers a person tied to a company / employee (win over the employees' numbers)           telephony.calls_all read | write
GET    /telephony/numbers/info                the dialog «קישור המספר»: the binding, who has the number on «עובדים», the company's people   telephony.calls_all write
GET/PUT /telephony/ami, POST /telephony/ami/keypair  the AMI listener: switch, AMI user + secret (never returned), its own tunnel key + status       telephony.settings
POST   /telephony/calls/simulate (+ /{id}/simulate)  a call from nowhere — demo mode only                                                 telephony.settings write
GET    /telephony/cert                       the PBX certificate: expiry, last renewal, the automatic one                              telephony.view | settings
POST   /telephony/cert/renew                 «חידוש עכשיו» (a Celery task: CSR → Let's Encrypt → install → check from outside)        telephony.settings write
PUT    /telephony/cert/settings              the automatic renewal on / off (only after a person's renewal succeeded), the account e-mail  telephony.settings write
GET    /telephony/provision                  what this user may do with Linphone QR: own number + devices, every number for «provision_any»  telephony.provision_own | _any
POST   /telephony/provision/qr               a PNG QR of a Linphone link (never stored / logged; 5 per hour per user)                    telephony.provision_own | _any write
PUT    /telephony/template                   save (the PBX throws away personal and secret keys);  versions/{id}[/restore]            telephony.template write
"""
import base64
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi.responses import JSONResponse, StreamingResponse
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxCall, PbxExtState, PbxNumber, PbxPhone, PbxSettings, PbxTemplateVersion
from app.models.user import User
from app.services.mail2priority.priority_client import phone_keys
from app.services.pbx import calls as pbx_calls, cert as pbx_cert, events as pbx_events, keys, monitor as pbx_monitor, phones as phones_lib, qr as pbx_qr, stats as pbx_stats, store, template as tpl
from app.services.pbx.contract import EXT_RE, PbxError, norm_mac
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/telephony", tags=["telephony"])
view = check_permission("telephony.view", "read")
settings_read = check_permission("telephony.settings", "read")
settings_write = check_permission("telephony.settings", "write")
view_or_settings = check_any_permission(["telephony.view", "telephony.settings"], "read")   # the monitor / certificate tabs of the module settings (2026-11-19)

STATUS_TTL = 10
_status_cache: dict = {"at": 0.0, "data": None}


def _iso(v):
    return v.isoformat() if v else None


def _http(e: PbxError) -> HTTPException:
    status = 504 if e.code == "timeout" else 502 if e.code in ("unreachable", "auth", "host_key", "bad_reply", "helper_outdated") else \
        409 if e.code in ("not_configured", "locked") else 422
    return HTTPException(status_code=status, detail=e.message)


# ---------- settings ----------

def _out(row: PbxSettings) -> dict:
    return {"enabled": row.enabled, "simulate": row.simulate, "host": row.host, "ssh_port": row.ssh_port, "ssh_user": row.ssh_user,
            "host_key": row.host_key or "", "host_key_fingerprint": keys.fingerprint(row.host_key or ""),
            "has_key": bool(row.private_key_enc), "public_key": row.public_key or "", "public_key_fingerprint": keys.fingerprint(row.public_key or ""),
            "key_created_at": _iso(row.key_created_at), "last_check_at": _iso(row.last_check_at), "last_check_ok": row.last_check_ok,
            "last_error": row.last_error, "updated_at": _iso(row.updated_at), "updated_by": row.updated_by}


class SettingsIn(BaseModel):
    enabled: bool = False
    simulate: bool = False
    host: str = Field("", max_length=255)
    ssh_port: int = Field(22, ge=1, le=65535)
    ssh_user: str = Field("portalprov", min_length=1, max_length=64, pattern=r"^[a-z_][a-z0-9_-]*$")
    host_key: str = Field("", max_length=2000)


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return _out(await store.get_or_create(db))


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await store.get_or_create(db)
    host = body.host.strip().lower() or None
    if host and not all(c.isalnum() or c in ".-:" for c in host):
        raise HTTPException(status_code=422, detail="כתובת השרת לא תקינה")
    try:
        host_key = keys.clean_host_key(body.host_key) if body.host_key.strip() else None
    except ValueError:
        raise HTTPException(status_code=422, detail="מפתח השרת לא תקין — צריך את השורה «ssh-ed25519 AAAA…» (תוכן הקובץ ssh_host_ed25519_key.pub בשרת המרכזייה)")
    if body.enabled and not body.simulate and not (host and host_key and row.private_key_enc):
        raise HTTPException(status_code=422, detail="להפעלה צריך כתובת שרת, מפתח השרת ומפתח פורטל (כפתור «יצירת מפתח»)")
    changed = {k for k, a, b in (("host", host, row.host), ("ssh_port", body.ssh_port, row.ssh_port), ("ssh_user", body.ssh_user, row.ssh_user),
                                 ("host_key", host_key, row.host_key), ("enabled", body.enabled, row.enabled), ("simulate", body.simulate, row.simulate)) if a != b}
    if changed & {"host", "ssh_port", "ssh_user", "host_key", "simulate"}:
        row.last_check_ok, row.last_check_at, row.last_error, row.last_status = None, None, None, {}
        _status_cache["data"] = None
    row.enabled, row.simulate, row.host, row.ssh_port, row.ssh_user, row.host_key = body.enabled, body.simulate, host, body.ssh_port, body.ssh_user, host_key
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_SETTINGS", module="telephony", status=200, ip_address=client_ip(request),
                          details={"changed": sorted(changed), "host": host, "enabled": body.enabled, "simulate": body.simulate})
    return _out(row)


@router.post("/settings/keypair")
async def new_keypair(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """The portal makes its own SSH key pair; the private key is stored encrypted and never shown. The public line goes to the PBX
    administrator (authorized_keys). A new pair replaces the old one — the PBX must get the new line."""
    row = await store.get_or_create(db)
    private, public = keys.generate()
    row.private_key_enc, row.public_key, row.key_created_at = encrypt_password(private), public, keys.now()
    row.last_check_ok, row.last_check_at, row.last_error = None, None, None
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_KEYPAIR", module="telephony", status=200, ip_address=client_ip(request),
                          details={"fingerprint": keys.fingerprint(public)})
    return _out(row)


@router.post("/settings/check")
async def check_settings(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """One `status` call with the SAVED settings (the stored key is used only for the saved address and host key — never for what is in a form)."""
    row = await store.get_or_create(db)
    result: dict
    try:
        data = await store.build_client(row).status()
        row.last_check_ok, row.last_error, row.last_status = True, None, data
        _status_cache.update(at=time.monotonic(), data=data)
        result = {"ok": True, "status": data}
    except PbxError as e:
        row.last_check_ok, row.last_error = False, e.message
        result = {"ok": False, "error": e.message, "code": e.code}
    row.last_check_at = datetime.now(timezone.utc)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CHECK", module="telephony", status=200, ip_address=client_ip(request),
                          details={"ok": result["ok"], "code": result.get("code")})
    return result


# ---------- status ----------

@router.get("/status")
async def get_status(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    if _status_cache["data"] is not None and time.monotonic() - _status_cache["at"] < STATUS_TTL:
        return {"demo": row.simulate, **_status_cache["data"]}
    try:
        data = await store.build_client(row).status()
    except PbxError as e:
        row.last_check_ok, row.last_error, row.last_check_at = False, e.message, datetime.now(timezone.utc)
        await db.commit()
        raise _http(e)
    row.last_check_ok, row.last_error, row.last_status, row.last_check_at = True, None, data, datetime.now(timezone.utc)
    await db.commit()
    _status_cache.update(at=time.monotonic(), data=data)
    return {"demo": row.simulate, **data}


@router.get("/extensions")
async def extensions(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    try:
        exts = await store.build_client(row).ext_list()
    except PbxError as e:
        raise _http(e)
    users = {u.pbx_extension: u for u in (await db.execute(select(User).where(User.pbx_extension.isnot(None)))).scalars().all()}
    return [{"ext": e["ext"], "name": e["name"], "user": ({"id": str(users[e["ext"]].id), "username": users[e["ext"]].username,
                                                            "full_name": users[e["ext"]].full_name} if e["ext"] in users else None)} for e in exts]


# ---------- the internal number of a portal user ----------

@router.get("/users")
async def list_users(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    rows = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.username))).scalars().all()
    return [{"id": str(u.id), "username": u.username, "full_name": u.full_name, "pbx_extension": u.pbx_extension} for u in rows]


class ExtensionIn(BaseModel):
    extension: Optional[str] = Field(None, max_length=10)       # empty / null = clear


@router.put("/users/{user_id}/extension")
async def set_extension(user_id: uuid.UUID, body: ExtensionIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(settings_write)):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="משתמש לא נמצא")
    ext = (body.extension or "").strip() or None
    if ext and not EXT_RE.match(ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    if ext:
        other = (await db.execute(select(User).where(User.pbx_extension == ext, User.id != target.id))).scalars().first()
        if other:
            raise HTTPException(status_code=409, detail=f"המספר {ext} כבר משויך למשתמש {other.username}")
    before = target.pbx_extension
    target.pbx_extension = ext
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="המספר כבר משויך למשתמש אחר")
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_USER_EXTENSION", module="telephony", status=200, ip_address=client_ip(request),
                          details={"user": target.username, "before": before, "after": ext})
    return {"id": str(target.id), "pbx_extension": ext}


# ---------- search by phone ----------

@router.get("/search")
async def search_phone(q: str = Query(..., min_length=1, max_length=60), db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """«חיפוש לפי טלפון»: the people of «עובדים» (active and left, and «מוסתרים») whose work or mobile number is the one typed — in any format
    (0501234567, +972-50-123-4567, 972501234567). Needs the right to read «עובדים» as well: it shows their data."""
    if not user_can(user, "portfolio.employees", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    keys_ = phone_keys(q)
    if not keys_:
        raise HTTPException(status_code=422, detail="יש להקליד מספר טלפון מלא (לפחות 9 ספרות)")
    tails = {k[-7:] for k in keys_}            # a number may be written «02-5551234 / 5551299»: only the subscriber part is always there
    digits = func.regexp_replace(func.coalesce(Employee.work_phone, "") + " " + func.coalesce(Employee.mobile_phone, ""), r"\D", "", "g")
    rows = (await db.execute(select(Employee, Company).join(Company, Company.id == Employee.company_id)
                             .where(or_(*[digits.like(f"%{t}%") for t in tails]), Employee.delete_due_at.is_(None)).limit(200))).all()
    from app.services import employee_identity as ident
    out = []
    for emp, company in await ident.on_employees_page(db, [tuple(r) for r in rows]):     # not M365 / AD users waiting for approval
        company_name = company.name
        found = [f for f, v in (("work_phone", emp.work_phone), ("mobile_phone", emp.mobile_phone)) if phone_keys(v) & keys_]
        if not found:
            continue
        out.append({"employee_id": str(emp.id), "full_name": emp.full_name, "position": emp.position, "company_id": str(emp.company_id),
                    "company_name": company_name, "work_phone": emp.work_phone, "mobile_phone": emp.mobile_phone, "matched": found,
                    "active": emp.terminated_date is None, "hidden": emp.hidden_at is not None})
    out.sort(key=lambda r: (not r["active"], r["company_name"] or "", r["full_name"] or ""))
    return out[:50]


# =====================================================================================================
# Stage 2: the phone list (MAC → internal number) and the shared M7 template. Every change is applied on the PBX first (helper) and kept
# in the portal only when the PBX accepted it.
# =====================================================================================================
phones_read = check_permission("telephony.phones", "read")
phones_write = check_permission("telephony.phones", "write")
assign_perm = check_permission("telephony.assign", "write")
template_read = check_permission("telephony.template", "read")
template_write = check_permission("telephony.template", "write")


async def _live(db: AsyncSession, *, write: bool = False):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    if write and not (row.enabled or row.simulate):
        raise HTTPException(status_code=409, detail="המודול כבוי — יש להפעיל את החיבור בהגדרות")
    return row, store.build_client(row)


def _phone_out(p: PbxPhone) -> dict:
    return {"mac": p.mac, "mac_text": phones_lib.pretty(p.mac), "ext": p.ext, "model": p.model, "note": p.note, "ale": phones_lib.is_ale(p.mac),
            "updated_at": _iso(p.updated_at), "updated_by": p.updated_by}


async def _push(db: AsyncSession, client, *, confirm_removals: bool = False) -> dict:
    """The WHOLE list to the PBX (idempotent). Raises HTTPException when the PBX refuses; the caller rolls the database back."""
    rows = (await db.execute(select(PbxPhone).order_by(PbxPhone.mac))).scalars().all()
    try:
        data = await client.call("phones.put", {"phones": [{"mac": r.mac, "ext": r.ext} for r in rows], "confirm_removals": confirm_removals})
    except PbxError as e:
        raise _http(e)
    return data if isinstance(data, dict) else {}


async def _apply(db: AsyncSession, client, request: Request, user: User, action: str, details: dict, *, confirm_removals: bool = False,
                 must_keep: Optional[str] = None) -> dict:
    """flush done by the caller; push; on any refusal roll back. `must_keep`: a MAC the PBX must accept (not list it in `skipped`)."""
    try:
        out = await _push(db, client, confirm_removals=confirm_removals)
        if must_keep and any(s.get("mac") == must_keep for s in out.get("skipped") or []):
            await db.rollback()
            try:
                await _push(db, client, confirm_removals=True)         # the PBX dropped that phone's file: put the old list back
            except HTTPException:
                pass
            raise HTTPException(status_code=422, detail="המרכזייה דחתה את המספר הפנימי (לא קיים במרכזייה)")
    except HTTPException:
        await db.rollback()
        raise
    await db.commit()
    _status_cache["data"] = None
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="telephony", status=200, ip_address=client_ip(request),
                          details={**details, "files": out.get("files"), "removed": out.get("removed"), "skipped": len(out.get("skipped") or [])})
    return {"files": out.get("files"), "skipped": out.get("skipped") or [], "removed": out.get("removed") or []}


async def _ext_names(client) -> dict[str, str]:
    try:
        return {e["ext"]: e["name"] for e in await client.ext_list()}
    except PbxError:
        return {}


@router.get("/phones")
async def list_phones(db: AsyncSession = Depends(get_db), _u: User = Depends(phones_read)):
    """The portal's list with the PBX's view next to it: when each phone last fetched its settings, who is registered, the difference
    between the two lists, and the phones that asked for settings and are not in the list («טלפונים חדשים»)."""
    mine = (await db.execute(select(PbxPhone).order_by(PbxPhone.ext, PbxPhone.mac))).scalars().all()
    out = {"phones": [_phone_out(p) for p in mine], "pbx_error": None, "drift": None, "unknown": [], "extensions": []}
    row = await store.get_or_create(db)
    if not store.configured(row):
        out["pbx_error"] = "החיבור לשרת הטלפוניה לא הוגדר"
        return out
    client = store.build_client(row)
    try:
        status = await client.status()
        pbx_rows = await client.call("phones.get")
        exts = await client.ext_list()
    except PbxError as e:
        out["pbx_error"] = e.message
        return out
    fetched = {phones_lib.norm_mac(p.get("mac", "")): p.get("last_fetch") for p in status.get("phones") or []}
    registered = {r.get("ext"): len(r.get("contacts") or []) for r in status.get("registrations") or []}
    seen = {x.ext: x for x in (await db.execute(select(PbxExtState))).scalars().all()}
    for p in out["phones"]:
        p["last_fetch"] = fetched.get(p["mac"])
        p["registered"] = registered.get(p["ext"], 0)
        st = seen.get(p["ext"])                                    # what the monitor saw: the PBX itself only says who is registered now
        p["last_registered_at"] = _iso(st.last_registered_at) if st else None
        p["unregistered_since"] = _iso(st.unregistered_since) if st and not st.registered else None
    out["drift"] = phones_lib.drift([{"mac": p.mac, "ext": p.ext} for p in mine], pbx_rows if isinstance(pbx_rows, list) else [])
    known = {p.mac for p in mine}
    out["unknown"] = [{"mac": u["mac"], "mac_text": phones_lib.pretty(u["mac"]), "ale": phones_lib.is_ale(u["mac"]), "last_seen": u.get("last_seen"),
                       "requests": u.get("requests")} for u in status.get("unknown_macs") or [] if phones_lib.norm_mac(u.get("mac", "")) not in known]
    out["extensions"] = exts
    return out


@router.get("/unknown")
async def unknown_phones(db: AsyncSession = Depends(get_db), _u: User = Depends(check_any_permission(["telephony.assign", "telephony.phones"], "read"))):
    """«טלפונים חדשים» alone (for who may assign a number but not read the whole list): MACs that asked for settings and are not in the list."""
    row = await store.get_or_create(db)
    if not store.configured(row):
        return {"unknown": [], "extensions": [], "pbx_error": "החיבור לשרת הטלפוניה לא הוגדר"}
    client = store.build_client(row)
    try:
        status = await client.status()
        exts = await client.ext_list()
    except PbxError as e:
        return {"unknown": [], "extensions": [], "pbx_error": e.message}
    known = {p.mac for p in (await db.execute(select(PbxPhone))).scalars().all()}
    return {"pbx_error": None, "extensions": exts,
            "unknown": [{"mac": u["mac"], "mac_text": phones_lib.pretty(u["mac"]), "ale": phones_lib.is_ale(u["mac"]), "last_seen": u.get("last_seen"),
                         "requests": u.get("requests")} for u in status.get("unknown_macs") or [] if phones_lib.norm_mac(u.get("mac", "")) not in known]}


class PhoneIn(BaseModel):
    mac: str = Field(..., max_length=40)
    ext: str = Field(..., max_length=10)
    model: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=255)
    confirm_non_ale: bool = False


async def _add_phone(db, client, request, user, body: PhoneIn, action: str) -> dict:
    mac = norm_mac(body.mac)
    if not mac:
        raise HTTPException(status_code=422, detail="כתובת MAC לא תקינה (12 ספרות הקסדצימליות)")
    if not EXT_RE.match(body.ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    if not await client.has_ext(body.ext):
        raise HTTPException(status_code=422, detail=f"המספר {body.ext} לא קיים במרכזייה")
    if not phones_lib.is_ale(mac) and not body.confirm_non_ale:
        raise HTTPException(status_code=409, detail="כתובת ה-MAC אינה של ALE (3C:28:A6) — לא טלפון M7. יש לאשר במפורש")
    if await db.get(PbxPhone, mac):
        raise HTTPException(status_code=409, detail="הטלפון כבר ברשימה")
    db.add(PbxPhone(mac=mac, ext=body.ext, model=(body.model or "").strip() or None, note=(body.note or "").strip() or None, updated_by=user.username))
    await db.flush()
    res = await _apply(db, client, request, user, action, {"mac": mac, "ext": body.ext, "non_ale": not phones_lib.is_ale(mac)}, must_keep=mac)
    return {"phone": _phone_out(await db.get(PbxPhone, mac)), **res}


@router.post("/phones")
async def add_phone(body: PhoneIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(phones_write)):
    _row, client = await _live(db, write=True)
    return await _add_phone(db, client, request, user, body, "PBX_PHONE_ADD")


@router.post("/phones/assign")
async def assign_phone(body: PhoneIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(assign_perm)):
    """«טלפון חדש»: a phone that asked the settings server for a file and was not known gets its number. Only a MAC the PBX reported."""
    _row, client = await _live(db, write=True)
    mac = norm_mac(body.mac)
    status = await client.status()
    if mac not in {phones_lib.norm_mac(u.get("mac", "")) for u in status.get("unknown_macs") or []}:
        raise HTTPException(status_code=422, detail="הטלפון הזה לא מופיע ברשימת «טלפונים חדשים» של המרכזייה")
    return await _add_phone(db, client, request, user, body, "PBX_PHONE_ASSIGN")


class PhoneEdit(BaseModel):
    ext: str = Field(..., max_length=10)
    model: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=255)


@router.put("/phones/{mac}")
async def edit_phone(mac: str, body: PhoneEdit, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(phones_write)):
    mac = norm_mac(mac)
    row = await db.get(PbxPhone, mac) if mac else None
    if row is None:
        raise HTTPException(status_code=404, detail="הטלפון לא נמצא ברשימה")
    _r, client = await _live(db, write=True)
    if not EXT_RE.match(body.ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    if body.ext != row.ext and not await client.has_ext(body.ext):
        raise HTTPException(status_code=422, detail=f"המספר {body.ext} לא קיים במרכזייה")
    before = row.ext
    row.ext, row.model, row.note, row.updated_by = body.ext, (body.model or "").strip() or None, (body.note or "").strip() or None, user.username
    await db.flush()
    res = await _apply(db, client, request, user, "PBX_PHONE_EDIT", {"mac": mac, "before": before, "after": body.ext}, must_keep=mac)
    return {"phone": _phone_out(await db.get(PbxPhone, mac)), **res}


@router.delete("/phones/{mac}")
async def delete_phone(mac: str, request: Request, confirm_removals: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(phones_write)):
    """The phone's file disappears from the settings server; the phone keeps its last settings until it is rebooted or reset."""
    mac = norm_mac(mac)
    row = await db.get(PbxPhone, mac) if mac else None
    if row is None:
        raise HTTPException(status_code=404, detail="הטלפון לא נמצא ברשימה")
    _r, client = await _live(db, write=True)
    ext = row.ext
    await db.delete(row)
    await db.flush()
    res = await _apply(db, client, request, user, "PBX_PHONE_DELETE", {"mac": mac, "ext": ext}, confirm_removals=confirm_removals)
    return res


@router.post("/phones/import")
async def import_phones(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(phones_write)):
    """The first run: the PBX's list (phones.get) is added to the portal's. What the portal already has is kept; nothing is sent to the PBX."""
    _r, client = await _live(db, write=True)
    try:
        rows = await client.call("phones.get")
    except PbxError as e:
        raise _http(e)
    have = {p.mac for p in (await db.execute(select(PbxPhone))).scalars().all()}
    added = 0
    for r in rows if isinstance(rows, list) else []:
        mac = norm_mac(str(r.get("mac", "")))
        if mac and mac not in have and EXT_RE.match(str(r.get("ext", ""))):
            db.add(PbxPhone(mac=mac, ext=str(r["ext"]), updated_by=user.username))
            have.add(mac)
            added += 1
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_PHONES_IMPORT", module="telephony", status=200, ip_address=client_ip(request),
                          details={"added": added})
    return {"added": added}


class SyncIn(BaseModel):
    direction: str = Field(..., pattern="^(to_pbx|from_pbx)$")
    confirm_removals: bool = False         # to_pbx: allow the PBX to drop more than 3 phones at once
    confirm: bool = False                  # from_pbx: replace the portal's list with the PBX's


@router.post("/phones/sync")
async def sync_phones(body: SyncIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(phones_write)):
    """After a difference between the lists: «to_pbx» sends the portal's list (the portal is the source of truth); «from_pbx» takes the PBX's list."""
    _r, client = await _live(db, write=True)
    if body.direction == "to_pbx":
        res = await _apply(db, client, request, user, "PBX_PHONES_SYNC", {"direction": "to_pbx"}, confirm_removals=body.confirm_removals)
        return res
    if not body.confirm:
        raise HTTPException(status_code=422, detail="החלפת הרשימה בפורטל ברשימת המרכזייה דורשת אישור")
    try:
        rows = await client.call("phones.get")
    except PbxError as e:
        raise _http(e)
    await db.execute(PbxPhone.__table__.delete())
    for r in rows if isinstance(rows, list) else []:
        mac = norm_mac(str(r.get("mac", "")))
        if mac and EXT_RE.match(str(r.get("ext", ""))):
            db.add(PbxPhone(mac=mac, ext=str(r["ext"]), updated_by=user.username))
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_PHONES_SYNC", module="telephony", status=200, ip_address=client_ip(request),
                          details={"direction": "from_pbx", "count": len(rows) if isinstance(rows, list) else 0})
    return {"files": len(rows) if isinstance(rows, list) else 0, "skipped": [], "removed": []}


# ---------- the shared M7 template ----------

class XmlIn(BaseModel):
    xml: str = Field(..., max_length=tpl.MAX_BYTES)


def _bad_xml(e: ValueError) -> HTTPException:
    text = {"empty": "הקובץ ריק", "too_large": "הקובץ גדול מדי (עד 256 KB)", "not_xml": "הקובץ אינו XML תקין", "bad_setting": "הגדרה בקובץ בלי שם או ערך תקינים", "no_settings": "לא נמצאו הגדרות (<setting id=…>) בקובץ"}
    return HTTPException(status_code=422, detail=text.get(str(e), "הקובץ לא תקין"))


def _version_out(v: PbxTemplateVersion) -> dict:
    return {"id": v.id, "settings": v.settings, "dropped": v.dropped or [], "source": v.source, "created_by": v.created_by, "created_at": _iso(v.created_at)}


async def _record(db: AsyncSession, xml: str, dropped: list, source: str, user: Optional[User]) -> PbxTemplateVersion:
    v = PbxTemplateVersion(xml=xml, settings=tpl.count(xml), dropped=dropped, source=source, created_by=user.username if user else None)
    db.add(v)
    await db.commit()
    await db.refresh(v)
    return v


@router.get("/template")
async def get_template(db: AsyncSession = Depends(get_db), _u: User = Depends(template_read)):
    """The template the PBX uses now (template.get) and the history kept here. The first time it is seen it becomes version 1."""
    row, client = await _live(db)
    try:
        data = await client.call("template.get")
    except PbxError as e:
        raise _http(e)
    xml = str((data or {}).get("xml") or "") if isinstance(data, dict) else ""
    versions = (await db.execute(select(PbxTemplateVersion).order_by(PbxTemplateVersion.id.desc()).limit(30))).scalars().all()
    if not versions and tpl.count(xml):
        versions = [await _record(db, xml, [], "pbx", None)]
    return {"xml": xml, "settings": tpl.count(xml), "versions": [_version_out(v) for v in versions]}


@router.post("/template/preview")
async def preview_template(body: XmlIn, db: AsyncSession = Depends(get_db), _u: User = Depends(template_write)):
    """What saving this XML would do (settings kept, personal / secret keys thrown away — names only — and the difference from now)."""
    _row, client = await _live(db)
    try:
        current = (await client.call("template.get")) or {}
    except PbxError as e:
        raise _http(e)
    try:
        return tpl.preview(str(current.get("xml") or "") if isinstance(current, dict) else "", body.xml)
    except ValueError as e:
        raise _bad_xml(e)


@router.post("/template/unmirror")
async def unmirror_template(db: AsyncSession = Depends(get_db), _u: User = Depends(template_write)):
    """The template the PBX has now with every Hebrew value written in the normal order (it was stored back to front). Nothing is saved: the page puts
    the XML in the editor, shows the difference and saves only on the person's click."""
    _row, client = await _live(db)
    try:
        current = (await client.call("template.get")) or {}
    except PbxError as e:
        raise _http(e)
    try:
        xml, changed = tpl.unmirror(str(current.get("xml") or "") if isinstance(current, dict) else "")
    except ValueError as e:
        raise _bad_xml(e)
    return {"xml": xml, "changed": changed}


async def _put_template(db, client, request, user, xml: str, source: str, action: str, extra: dict) -> dict:
    try:
        tpl.parse(xml)
    except ValueError as e:
        raise _bad_xml(e)
    try:
        out = await client.call("template.put", {"xml": xml})
        after = await client.call("template.get")
    except PbxError as e:
        raise _http(e)
    out = out if isinstance(out, dict) else {}
    kept_xml = str((after or {}).get("xml") or "") if isinstance(after, dict) else ""
    v = await _record(db, kept_xml or xml, list(out.get("dropped") or []), source, user)
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="telephony", status=200, ip_address=client_ip(request),
                          details={**extra, "settings": out.get("settings"), "dropped": len(out.get("dropped") or []), "version": v.id})
    return {"settings": out.get("settings"), "dropped": out.get("dropped") or [], "version": _version_out(v)}


@router.put("/template")
async def save_template(body: XmlIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(template_write)):
    _row, client = await _live(db, write=True)
    return await _put_template(db, client, request, user, body.xml, "portal", "PBX_TEMPLATE_SAVE", {})


@router.get("/template/versions/{version_id}")
async def get_version(version_id: int, db: AsyncSession = Depends(get_db), _u: User = Depends(template_read)):
    v = await db.get(PbxTemplateVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="הגרסה לא נמצאה")
    return {**_version_out(v), "xml": v.xml}


@router.post("/template/versions/{version_id}/restore")
async def restore_version(version_id: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(template_write)):
    v = await db.get(PbxTemplateVersion, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="הגרסה לא נמצאה")
    _row, client = await _live(db, write=True)
    return await _put_template(db, client, request, user, v.xml, "restore", "PBX_TEMPLATE_RESTORE", {"restored": version_id})


# ---------- Linphone QR (stage 3) ----------
prov_read = check_any_permission(["telephony.provision_own", "telephony.provision_any"], "read")
prov_write = check_any_permission(["telephony.provision_own", "telephony.provision_any"], "write")


@router.get("/provision")
async def provision_options(db: AsyncSession = Depends(get_db), user: User = Depends(prov_read)):
    """The number of the user (when assigned), the devices registered on it, and — for «any number» — the list of the PBX's numbers."""
    can_any = user_can(user, "telephony.provision_any", "write")
    can_own = user_can(user, "telephony.provision_own", "write")
    out = {"can_own": can_own, "can_any": can_any, "own": None, "extensions": [], "pbx_error": None, "per_hour": pbx_qr.QR_PER_HOUR,
           "expires_s": 86400, "max_devices": 3}
    row = await store.get_or_create(db)
    if not store.configured(row):
        out["pbx_error"] = "החיבור לשרת הטלפוניה לא הוגדר"
        return out
    client = store.build_client(row)
    try:
        status = await client.status()
        exts = await client.ext_list()
    except PbxError as e:
        out["pbx_error"] = e.message
        return out
    names = {e["ext"]: e["name"] for e in exts}
    devices = {r.get("ext"): [{"ip": c.get("ip"), "user_agent": c.get("user_agent"), "expires_in": c.get("expires_in")} for c in r.get("contacts") or []]
               for r in status.get("registrations") or []}
    if user.pbx_extension:
        out["own"] = {"extension": user.pbx_extension, "name": names.get(user.pbx_extension), "known": user.pbx_extension in names,
                      "devices": devices.get(user.pbx_extension, [])}
    if can_any:
        out["extensions"] = [{"ext": e["ext"], "name": e["name"], "devices": len(devices.get(e["ext"], []))} for e in exts]
    return out


class QrIn(BaseModel):
    ext: str = Field(..., max_length=10)
    # «json»: the picture AND the link itself (owner 2026-11-18: Linphone on a computer has no camera — it takes the link). Same rules:
    # one no-store response, never logged / stored / audited / put in a portal URL
    format: str = Field("png", pattern="^(png|json)$")


@router.post("/provision/qr")
async def make_qr(body: QrIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(prov_write)):
    """A PNG of the Linphone provisioning link of one extension. The link equals the SIP password for 24 h: it exists only in this request —
    not logged, not stored, not in the audit (who / which number / when only). The user may make it for his own number; «any number» needs
    telephony.provision_any."""
    if not EXT_RE.match(body.ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    if not user_can(user, "telephony.provision_any", "write") and body.ext != user.pbx_extension:
        raise HTTPException(status_code=403, detail="אפשר ליצור QR רק למספר הפנימי ששויך אליך")
    _row, client = await _live(db, write=True)
    if not await pbx_qr.take_slot(user.id):
        raise HTTPException(status_code=429, detail=f"אפשר ליצור עד {pbx_qr.QR_PER_HOUR} קודי QR בשעה")
    ip = client_ip(request)
    try:
        data = await client.call("linphone.link", {"ext": body.ext})
    except PbxError as e:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_LINPHONE_QR", module="telephony", status=502 if e.code != "rate_limited" else 429,
                              ip_address=ip, details={"ext": body.ext, "error": e.code})
        raise _http(e) if e.code != "rate_limited" else HTTPException(status_code=429, detail="שרת הטלפוניה הגביל את מספר הקישורים — נסו שוב מאוחר יותר")
    link = str((data or {}).get("url") or "") if isinstance(data, dict) else ""
    try:
        image = pbx_qr.png(link)                                 # also checks the link (https, short, no spaces)
    except Exception:
        raise HTTPException(status_code=502, detail="תשובה לא תקינה משרת הטלפוניה")
    finally:
        data = None
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_LINPHONE_QR", module="telephony", status=200, ip_address=ip,
                          details={"ext": body.ext, "own": body.ext == user.pbx_extension, "format": body.format})
    headers = {"Cache-Control": "no-store, private", "Pragma": "no-cache", "Expires": "0"}
    if body.format == "json":
        out = JSONResponse({"qr": "data:image/png;base64," + base64.b64encode(image).decode(), "link": link}, headers=headers)
        link = ""
        return out
    link = ""
    return Response(content=image, media_type="image/png", headers=headers)


# ---------- the PBX certificate (stage 4) ----------

async def _token_ready() -> bool:
    from app.services import remote_access
    return bool((await remote_access.load()).get("cf_token_enc"))


async def _cert_out(db: AsyncSession, row: PbxSettings) -> dict:
    info = None
    err = None
    if store.configured(row):
        try:
            info = await store.build_client(row).call("cert.status")
        except PbxError as e:
            err = e.message
    info = info if isinstance(info, dict) else (row.last_status or {}).get("cert") or {}
    left = pbx_cert.days_left(info.get("not_after"))
    return {"cn": info.get("cn"), "not_after": info.get("not_after"), "issuer": info.get("issuer"), "days_left": left, "error": err,
            "auto": row.cert_auto, "auto_unlocked": row.cert_manual_ok_at is not None, "email": row.cert_email or "", "last": row.cert_last or {},
            "running": pbx_cert.is_running(), "token_ready": await _token_ready(), "renew_before_days": pbx_cert.RENEW_BEFORE_DAYS,
            "demo": row.simulate}


@router.get("/cert")
async def get_cert(db: AsyncSession = Depends(get_db), _u: User = Depends(view_or_settings)):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    return await _cert_out(db, row)


@router.post("/cert/renew")
async def renew_cert(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """A person's renewal now. It takes a minute or two (DNS-01), so it runs in Celery; the page asks GET /cert until `running` ends."""
    row, _client = await _live(db, write=True)
    if not row.simulate and not await _token_ready():
        raise HTTPException(status_code=409, detail="לא הוגדר טוקן Cloudflare בפורטל (ניהול ← גישה מרחוק) — בלעדיו אי אפשר להנפיק תעודה")
    if pbx_cert.is_running():
        raise HTTPException(status_code=409, detail="חידוש התעודה כבר רץ")
    from app.tasks.pbx_tasks import pbx_cert_renew
    pbx_cert_renew.delay(user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CERT_RENEW_START", module="telephony", status=200, ip_address=client_ip(request))
    return {"queued": True}


class CertSettingsIn(BaseModel):
    auto: bool = False
    email: str = Field("", max_length=255)


@router.put("/cert/settings")
async def cert_settings(body: CertSettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await store.get_or_create(db)
    email = body.email.strip().lower()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="כתובת המייל לא תקינה")
    if body.auto and row.cert_manual_ok_at is None:
        raise HTTPException(status_code=409, detail="החידוש האוטומטי נפתח רק אחרי שחידוש ידני אחד הצליח («חידוש עכשיו»)")
    before = (row.cert_auto, row.cert_email)
    row.cert_auto, row.cert_email, row.updated_by = body.auto, email or None, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CERT_SETTINGS", module="telephony", status=200, ip_address=client_ip(request),
                          details={"auto_before": before[0], "auto": body.auto, "email_set": bool(email)})
    return await _cert_out(db, row)


# ---------- the monitor of desk phones (stage 5) ----------

async def _monitor_out(db: AsyncSession, row: PbxSettings) -> dict:
    cfg = pbx_monitor.normalize(row.monitor)
    now = datetime.now(timezone.utc)
    states = {s.ext: s for s in (await db.execute(select(PbxExtState))).scalars().all()}
    phones = (await db.execute(select(PbxPhone))).scalars().all()
    desk: dict[str, int] = {}
    for p in phones:
        desk[p.ext] = desk.get(p.ext, 0) + 1
    names: dict[str, str] = {}
    if store.configured(row) and not row.simulate:
        try:
            names = {e["ext"]: e["name"] for e in await store.build_client(row).ext_list()}
        except PbxError:
            pass
    alerting = {a["ext"]: a for a in pbx_monitor.alerts(states, set(desk), cfg, now)}
    items = []
    for ext in sorted(set(desk) | set(states)):
        st = states.get(ext)
        items.append({"ext": ext, "name": names.get(ext), "desk_phones": desk.get(ext, 0), "watched": ext in desk and ext not in cfg["ignore"],
                      "registered": bool(st and st.registered), "devices": st.devices if st else 0, "seen": st is not None,
                      "last_registered_at": _iso(st.last_registered_at) if st else None, "unregistered_since": _iso(st.unregistered_since) if st else None,
                      "alert": alerting.get(ext, {}).get("offline_min")})
    return {"settings": cfg, "items": items, "in_working_hours": pbx_monitor.window_start(now, cfg) is not None, "check_fails": row.check_fails or 0,
            "last_check_at": _iso(row.last_check_at), "last_check_ok": row.last_check_ok, "demo": row.simulate}


@router.get("/monitor")
async def get_monitor(db: AsyncSession = Depends(get_db), _u: User = Depends(view_or_settings)):
    return await _monitor_out(db, await store.get_or_create(db))


class MonitorIn(BaseModel):
    enabled: bool = True
    minutes: int = Field(30, ge=5, le=720)
    start: str = Field("08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field("18:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = Field(default_factory=lambda: [6, 0, 1, 2, 3], max_length=7)
    ignore: list[str] = Field(default_factory=list, max_length=50)


@router.put("/monitor")
async def save_monitor(body: MonitorIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    if body.start >= body.end:
        raise HTTPException(status_code=422, detail="שעת ההתחלה צריכה להיות לפני שעת הסיום")
    if not body.days or any(d < 0 or d > 6 for d in body.days):
        raise HTTPException(status_code=422, detail="יש לבחור יום עבודה אחד לפחות")
    if any(not EXT_RE.match(x) for x in body.ignore):
        raise HTTPException(status_code=422, detail="מספר פנימי להתעלמות: 2–6 ספרות")
    row = await store.get_or_create(db)
    before = pbx_monitor.normalize(row.monitor)
    row.monitor = pbx_monitor.normalize(body.model_dump())
    row.updated_by = user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_MONITOR_SETTINGS", module="telephony", status=200, ip_address=client_ip(request),
                          details={"before": before, "after": row.monitor})
    return await _monitor_out(db, row)


# ---------- calls: the journal, numbers, the demo simulator (stage 6) ----------
calls_any = check_any_permission(["telephony.calls_own", "telephony.calls_all"], "read")
calls_all_read = check_permission("telephony.calls_all", "read")
calls_all_write = check_permission("telephony.calls_all", "write")


def _can_all(user: User) -> bool:
    return user_can(user, "telephony.calls_all", "read")


def _mine(user: User):
    ext = user.pbx_extension
    return and_(PbxCall.id.isnot(None), or_(PbxCall.ext == ext, PbxCall.rang_exts.contains([ext]))) if ext else PbxCall.id.is_(None)


def _call_out(c: PbxCall, names: dict, emps: dict, link: bool) -> dict:
    emp = emps.get(c.employee_id)
    return {"id": str(c.id), "direction": c.direction, "state": c.state, "started_at": _iso(c.started_at), "answered_at": _iso(c.answered_at), "ended_at": _iso(c.ended_at),
            "duration_s": c.duration_s, "external_number": c.external_number, "number_key": c.number_key, "ext": c.ext, "rang_exts": c.rang_exts or [],
            "company_id": str(c.company_id) if c.company_id else None, "company_name": names.get(c.company_id), "company_link": bool(link and c.company_id),
            "employee_id": str(c.employee_id) if c.employee_id else None, "employee_name": emp, "match": c.match, "candidates": c.candidates or [],
            "disposition": c.disposition, "trunk": c.trunk, "path": c.path, "callback_at": _iso(c.callback_at), "callback_by": c.callback_by, "source": c.source}


async def _names(db: AsyncSession, calls) -> tuple[dict, dict]:
    cids = {c.company_id for c in calls if c.company_id}
    eids = {c.employee_id for c in calls if c.employee_id}
    names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_(cids)))).scalars()} if cids else {}
    emps = {e.id: e.full_name for e in (await db.execute(select(Employee).where(Employee.id.in_(eids)))).scalars()} if eids else {}
    return names, emps


@router.get("/calls")
async def list_calls(scope: str = Query("mine", pattern="^(mine|all)$"), direction: Optional[str] = Query(None, pattern="^(in|out|internal)$"), missed: bool = False,
                     company_id: Optional[uuid.UUID] = None, q: str = Query("", max_length=60), date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
                     limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    """The journal. Who has only «my calls» sees only the calls his number answered, dialled or rang on; internal calls only when asked for."""
    cond = []
    if scope == "all" and not _can_all(user):
        raise HTTPException(status_code=403, detail="Read permission required")
    if scope == "mine" or not _can_all(user):
        cond.append(_mine(user))
    cond.append(PbxCall.direction == direction if direction else PbxCall.direction != "internal")
    if missed:
        cond += pbx_calls.missed_cond()
    if company_id:
        cond.append(PbxCall.company_id == company_id)
    if date_from:
        cond.append(PbxCall.started_at >= date_from)
    if date_to:
        cond.append(PbxCall.started_at < date_to)
    qd = pbx_calls.digits(q)
    if q.strip():
        like = or_(PbxCall.external_number.ilike(f"%{q.strip()}%"), PbxCall.number_key.like(f"%{qd[-9:]}%") if len(qd) >= 4 else PbxCall.id.is_(None),
                   PbxCall.company_id.in_(select(Company.id).where(Company.name.ilike(f"%{q.strip()}%"))))
        cond.append(like)
    total = (await db.execute(select(func.count()).select_from(PbxCall).where(*cond))).scalar() or 0
    rows = (await db.execute(select(PbxCall).where(*cond).order_by(PbxCall.started_at.desc()).limit(limit).offset(offset))).scalars().all()
    names, emps = await _names(db, rows)
    link = user_can(user, "portfolio.home", "read")
    return {"total": total, "demo": (await store.get_or_create(db)).simulate, "items": [_call_out(c, names, emps, link) for c in rows]}


@router.get("/stats")
async def call_stats(days: int = Query(30, ge=7, le=365), db: AsyncSession = Depends(get_db), _u: User = Depends(calls_all_read)):
    """Numbers for the owner (ideas F and G): computed over the call rows of the last `days` days, internal calls left out."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await db.execute(select(PbxCall).where(PbxCall.started_at >= since, PbxCall.direction != "internal").limit(pbx_stats.MAX_ROWS))).scalars().all()
    names, _emps = await _names(db, rows)
    out = pbx_stats.summarize(rows, names)
    out.update({"days": days, "since": _iso(since), "truncated": len(rows) >= pbx_stats.MAX_ROWS, "demo": (await store.get_or_create(db)).simulate})
    return out


@router.get("/stats/companies")
async def company_minutes(month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"), db: AsyncSession = Depends(get_db), _u: User = Depends(calls_all_read)):
    """Idea F: talk time per company in one Israel calendar month — every company that had a call (not only the top 20); calls of an unknown number are counted apart."""
    a, b = pbx_stats.month_range(month)
    rows = (await db.execute(select(PbxCall).where(PbxCall.started_at >= a, PbxCall.started_at < b, PbxCall.direction != "internal").limit(pbx_stats.MAX_ROWS))).scalars().all()
    names, _emps = await _names(db, rows)
    out = pbx_stats.summarize(rows, names, top=None)
    unmatched = [c for c in rows if not c.company_id]
    return {"month": month, "companies": out["by_company"], "totals": out["totals"], "unmatched": {"calls": len(unmatched), "talk_s": sum(c.duration_s or 0 for c in unmatched)},
            "truncated": len(rows) >= pbx_stats.MAX_ROWS, "demo": (await store.get_or_create(db)).simulate}


class CallbackIn(BaseModel):
    done: bool = True


@router.post("/calls/{call_id}/callback")
async def call_callback(call_id: uuid.UUID, body: CallbackIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    """«חזרנו ללקוח»: marks a missed call as called back (or takes the mark away)."""
    c = await db.get(PbxCall, call_id)
    if c is None or (not _can_all(user) and not (user.pbx_extension and (c.ext == user.pbx_extension or user.pbx_extension in (c.rang_exts or [])))):
        raise HTTPException(status_code=404, detail="השיחה לא נמצאה")
    if c.direction != "in" or c.answered_at is not None:
        raise HTTPException(status_code=409, detail="אפשר לסמן רק שיחה נכנסת שלא נענתה")
    c.callback_at, c.callback_by = (datetime.now(timezone.utc), user.username) if body.done else (None, None)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CALL_CALLBACK", module="telephony", status=200, ip_address=client_ip(request),
                          target_id=str(c.id), details={"done": body.done})
    return {"callback_at": _iso(c.callback_at), "callback_by": c.callback_by}


class NumberIn(BaseModel):
    number: str = Field(..., max_length=40)
    company_id: uuid.UUID
    employee_id: Optional[uuid.UUID] = None
    note: Optional[str] = Field(None, max_length=255)


@router.get("/numbers")
async def list_numbers(db: AsyncSession = Depends(get_db), _u: User = Depends(calls_all_read)):
    rows = (await db.execute(select(PbxNumber, Company.name).join(Company, Company.id == PbxNumber.company_id).order_by(PbxNumber.created_at.desc()).limit(500))).all()
    return [{"number_key": n.number_key, "company_id": str(n.company_id), "company_name": name, "employee_id": str(n.employee_id) if n.employee_id else None,
             "note": n.note, "created_by": n.created_by, "created_at": _iso(n.created_at)} for n, name in rows]


@router.get("/numbers/info")
async def number_info(number: str = Query(..., max_length=40), company_id: Optional[uuid.UUID] = None, db: AsyncSession = Depends(get_db),
                      _u: User = Depends(calls_all_write)):
    """The dialog «קישור המספר» (PBX report 2026-11-19): the binding of the number (if any), the people of «עובדים» who have it — what the journal and
    the phone screen (`/cid`) show without a binding — and, for the chosen company, its people to pick (the ones with this number first)."""
    from app.services import employee_identity as ident
    key = pbx_calls.number_key(number)
    if key is None:
        raise HTTPException(status_code=422, detail="מספר טלפון לא תקין (לפחות 9 ספרות)")
    bound, b = await db.get(PbxNumber, key), None
    if bound is not None:
        comp = await db.get(Company, bound.company_id)
        emp = await db.get(Employee, bound.employee_id) if bound.employee_id else None
        b = {"company_id": str(bound.company_id), "company_name": comp.name if comp else None, "employee_id": str(emp.id) if emp else None,
             "employee_name": emp.full_name if emp else None, "created_by": bound.created_by, "created_at": _iso(bound.created_at)}
    people = await pbx_calls.find_people(db, number)
    companies = {p["company_id"] for p in people}
    without = f"{people[0]['full_name']} - {people[0]['company_name']}" if len(people) == 1 else people[0]["company_name"] if people and len(companies) == 1 else ""
    out: dict = {"number_key": key, "bound": b, "people": people[:pbx_calls.MAX_CANDIDATES], "people_total": len(people), "without_binding": without}
    if company_id:
        rows = (await db.execute(select(Employee, Company).join(Company, Company.id == Employee.company_id).where(
            Employee.company_id == company_id, Employee.terminated_date.is_(None), Employee.hidden_at.is_(None), Employee.delete_due_at.is_(None))
            .order_by(Employee.full_name).limit(2000))).all()
        has = {p["employee_id"] for p in people}
        emps = [{"employee_id": str(e.id), "full_name": e.full_name, "position": e.position, "has_number": str(e.id) in has}
                for e, _c in await ident.on_employees_page(db, [tuple(r) for r in rows])]
        out["employees"] = sorted(emps, key=lambda r: (not r["has_number"], r["full_name"] or ""))
    return out


@router.post("/numbers")
async def bind_number(body: NumberIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_all_write)):
    """A person ties a number to a company (and maybe an employee). It never goes into «עובדים». The calls of this number that had no match get one."""
    key = pbx_calls.number_key(body.number)
    if key is None:
        raise HTTPException(status_code=422, detail="מספר טלפון לא תקין (לפחות 9 ספרות)")
    if await db.get(Company, body.company_id) is None:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    if body.employee_id:
        emp = await db.get(Employee, body.employee_id)
        if emp is None or emp.company_id != body.company_id:
            raise HTTPException(status_code=422, detail="העובד לא שייך לחברה שנבחרה")
    row = await db.get(PbxNumber, key)
    if row is None:
        row = PbxNumber(number_key=key)
        db.add(row)
    row.company_id, row.employee_id, row.note, row.created_by = body.company_id, body.employee_id, (body.note or "").strip() or None, user.username
    await db.flush()
    n = await pbx_calls.rematch(db, key)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_NUMBER_BIND", module="telephony", status=200, ip_address=client_ip(request),
                          details={"number_key": key, "company_id": str(body.company_id), "employee": bool(body.employee_id), "calls_updated": n})
    return {"number_key": key, "calls_updated": n}


@router.delete("/numbers/{number_key}")
async def unbind_number(number_key: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_all_write)):
    row = await db.get(PbxNumber, number_key) if re.fullmatch(r"[0-9]{9}", number_key) else None
    if row is None:
        raise HTTPException(status_code=404, detail="הקישור לא נמצא")
    await db.delete(row)
    await db.flush()
    n = await pbx_calls.rematch(db, number_key)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_NUMBER_UNBIND", module="telephony", status=200, ip_address=client_ip(request),
                          details={"number_key": number_key, "calls_updated": n})
    return {"calls_updated": n}


class SimIn(BaseModel):
    direction: str = Field("in", pattern="^(in|out)$")
    external_number: str = Field("", max_length=40)
    ext: Optional[str] = Field(None, max_length=10)
    state: str = Field("answered", pattern="^(ringing|answered|ended)$")


@router.post("/calls/simulate")
async def simulate_call(body: SimIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Demo mode only (like the WhatsApp simulator): a call from nowhere, through the same `ingest` the AMI listener uses — to see the card, the journal
    and the tab that opens, without a PBX."""
    row = await store.get_or_create(db)
    if not row.simulate:
        raise HTTPException(status_code=409, detail="הדמיית שיחה זמינה רק במצב הדגמה")
    if body.ext is not None and body.ext != "" and not EXT_RE.match(body.ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    ext = body.ext or user.pbx_extension
    now = datetime.now(timezone.utc)
    c = await pbx_calls.ingest(db, {"linkedid": f"sim-{uuid.uuid4().hex[:16]}", "direction": body.direction, "external_number": body.external_number, "ext": ext,
                                    "rang_exts": [ext] if ext else [], "state": body.state, "started_at": now, "source": "sim", "trunk": "Demo", "path": "direct",
                                    "answered_at": now if body.state in ("answered", "ended") else None})
    if c is None:
        raise HTTPException(status_code=422, detail="מספר חירום — לא נרשם")
    await db.commit()
    await pbx_events.publish()
    return {"id": str(c.id), "match": c.match, "company_id": str(c.company_id) if c.company_id else None}


class SimState(BaseModel):
    state: str = Field(..., pattern="^(ringing|answered|ended)$")


@router.post("/calls/{call_id}/simulate")
async def simulate_state(call_id: uuid.UUID, body: SimState, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await store.get_or_create(db)
    c = await db.get(PbxCall, call_id)
    if not row.simulate or c is None or c.source != "sim":
        raise HTTPException(status_code=409, detail="אפשר לשנות רק שיחת הדגמה")
    now = datetime.now(timezone.utc)
    await pbx_calls.ingest(db, {"linkedid": c.linkedid, "state": body.state, "answered_at": now if body.state == "answered" and c.answered_at is None else None,
                                "ended_at": now if body.state == "ended" else None})
    await db.commit()
    await pbx_events.publish()
    return {"state": c.state}


# ---------- the live card: what the browser asks every few seconds (stage 6) ----------
POPUP_MODES = ("auto", "button", "off")
LIVE_WINDOW_S = 120


@router.get("/live")
async def live(db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    """My calls that are ringing or answered right now, or ended in the last two minutes: the browser opens the company's page when one of them is
    ANSWERED by my number (it remembers which it has already handled; the tab that acts is one — Web Locks in the SPA)."""
    mode = user.pbx_popup_mode if user.pbx_popup_mode in POPUP_MODES else "auto"
    now = datetime.now(timezone.utc)
    out = {"mode": mode, "extension": user.pbx_extension, "now": now.isoformat(), "items": []}
    if not user.pbx_extension or mode == "off":
        return out
    since = now - timedelta(seconds=LIVE_WINDOW_S)
    rows = (await db.execute(select(PbxCall).where(PbxCall.direction != "internal", _mine(user), or_(PbxCall.state != "ended", PbxCall.ended_at >= since, PbxCall.started_at >= since))
                             .order_by(PbxCall.started_at.desc()).limit(10))).scalars().all()
    names, emps = await _names(db, rows)
    link = user_can(user, "portfolio.home", "read")
    out["items"] = [_call_out(c, names, emps, link) for c in rows]
    return out


@router.get("/live/stream")
async def live_stream(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    """Server-sent events for the call card: a `tick` whenever a call changed (the browser then asks /live — nothing about calls travels here). Same
    permission as /live. The database connection is given back at once; the stream lives at most 10 minutes, the browser reconnects."""
    if not user.pbx_extension or user.pbx_popup_mode == "off":
        raise HTTPException(status_code=409, detail="אין מספר פנימי או שהחלון כבוי")
    await db.close()
    try:
        r, ps = await pbx_events.open_stream()
    except Exception:
        raise HTTPException(status_code=503, detail="ערוץ האירועים לא זמין")
    return StreamingResponse(pbx_events.frames(r, ps, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


class PopupIn(BaseModel):
    mode: str = Field(..., pattern="^(auto|button|off)$")


@router.put("/me/popup")
async def set_popup(body: PopupIn, db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    me = await db.get(User, user.id)
    me.pbx_popup_mode = body.mode
    await db.commit()
    return {"mode": body.mode}


# the AMI listener's settings (stage 6) — a file of its own, the same prefix and module gate
from app.routers.telephony_ami import router as _ami_router  # noqa: E402

router.include_router(_ami_router)
from app.routers.telephony_admin import router as _admin_router  # noqa: E402
router.include_router(_admin_router)
from app.routers.telephony_blf import router as _blf_router  # noqa: E402
router.include_router(_blf_router)
from app.routers.telephony_security import router as _security_router  # noqa: E402
router.include_router(_security_router)
from app.routers.telephony_restrictions import router as _restrictions_router  # noqa: E402
router.include_router(_restrictions_router)
from app.routers.telephony_lines import router as _lines_router  # noqa: E402
router.include_router(_lines_router)
from app.routers.telephony_dial import router as _dial_router  # noqa: E402
router.include_router(_dial_router)
