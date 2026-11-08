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
"""
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip, user_can
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxSettings
from app.models.user import User
from app.services.mail2priority.priority_client import phone_keys
from app.services.pbx import keys, store
from app.services.pbx.contract import EXT_RE, PbxError
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/telephony", tags=["telephony"])
view = check_permission("telephony.view", "read")
settings_read = check_permission("telephony.settings", "read")
settings_write = check_permission("telephony.settings", "write")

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
    """«חיפוש לפי טלפון»: the people (active and left) whose work or mobile number is the one typed — in any format
    (0501234567, +972-50-123-4567, 972501234567). Needs the right to read «עובדים» as well: it shows their data."""
    if not user_can(user, "portfolio.employees", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    keys_ = phone_keys(q)
    if not keys_:
        raise HTTPException(status_code=422, detail="יש להקליד מספר טלפון מלא (לפחות 9 ספרות)")
    tails = {k[-7:] for k in keys_}            # a number may be written «02-5551234 / 5551299»: only the subscriber part is always there
    digits = func.regexp_replace(func.coalesce(Employee.work_phone, "") + " " + func.coalesce(Employee.mobile_phone, ""), r"\D", "", "g")
    rows = (await db.execute(select(Employee, Company.name).join(Company, Company.id == Employee.company_id)
                             .where(or_(*[digits.like(f"%{t}%") for t in tails]), Employee.delete_due_at.is_(None)).limit(200))).all()
    out = []
    for emp, company_name in rows:
        found = [f for f, v in (("work_phone", emp.work_phone), ("mobile_phone", emp.mobile_phone)) if phone_keys(v) & keys_]
        if not found:
            continue
        out.append({"employee_id": str(emp.id), "full_name": emp.full_name, "position": emp.position, "company_id": str(emp.company_id),
                    "company_name": company_name, "work_phone": emp.work_phone, "mobile_phone": emp.mobile_phone, "matched": found,
                    "active": emp.terminated_date is None, "hidden": emp.hidden_at is not None})
    out.sort(key=lambda r: (not r["active"], r["company_name"] or "", r["full_name"] or ""))
    return out[:50]
