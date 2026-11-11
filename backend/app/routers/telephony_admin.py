"""Telephony stage 5 (the writing half): «החלפת סיסמת מספר» (`ext.rotate_secret`) and the ONE admin password of the M7 phones (`admin.password.set`).
Included into `routers/telephony.py` (same prefix, module gate). The helper does the writing to FreePBX (its official API, a backup, a journal);
the portal never sees a SIP secret. The admin password is generated here, sent to the helper, kept encrypted (so it can be shown to the people who
may — audited — and re-sent), and never written to a log or the audit."""
import secrets
import string

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password, encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.pbx import PbxPhone
from app.models.user import User
from app.services.pbx import keys, store
from app.services.pbx.contract import EXT_RE, PbxError
from app.utils.audit_logger import log_audit_event

router = APIRouter()
adm_read = check_permission("telephony.settings", "read")
adm_write = check_permission("telephony.settings", "write")
PWD_ALPHABET = string.ascii_letters + string.digits            # safe in the phone's XML and web form
PWD_LEN = 16
PROTECT_HELPER_VERSION = 3                                      # the helper that can rotate a number with a desk phone safely


def _http(e: PbxError) -> HTTPException:
    status = 504 if e.code == "timeout" else 502 if e.code in ("unreachable", "auth", "host_key", "bad_reply", "helper_outdated") else 409 if e.code in ("not_configured", "locked") else 429 if e.code == "rate_limited" else 422
    return HTTPException(status_code=status, detail=e.message)


async def _client(db: AsyncSession):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    if not (row.enabled or row.simulate):
        raise HTTPException(status_code=409, detail="המודול כבוי — יש להפעיל את החיבור בהגדרות")
    return row, store.build_client(row)


def _iso(v):
    return v.isoformat() if v else None


class RotateIn(BaseModel):
    confirm: bool = False


@router.post("/ext/{ext}/rotate")
async def rotate_secret(ext: str, body: RotateIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(adm_write)):
    """A new SIP password for one extension (a lost phone / a person who left). The old one stops working at once; the desk phones fetch the new one
    with their next file, a mobile (Linphone) needs a new QR. The new secret is not returned (the helper does not send it)."""
    if not EXT_RE.match(ext):
        raise HTTPException(status_code=422, detail="מספר פנימי: 2–6 ספרות")
    if not body.confirm:
        raise HTTPException(status_code=422, detail="נדרש אישור מפורש")
    _row, client = await _client(db)
    ip = client_ip(request)
    try:
        if not await client.has_ext(ext):
            raise PbxError("unknown_ext")
        args = {"ext": ext}
        # 2026-11-11 (the test on phone 201): a desk phone keeps asking with the OLD password until it fetches the new file; five refusals and fail2ban
        # bans the office address — every phone of the office lost the PBX for ~15 min. Helper v3 protects the sources of the number's own registrations
        # from fail2ban for a few minutes and makes the phone re-read its file at once (SIP NOTIFY check-sync) — `protect`. An older helper: refused.
        if (await db.execute(select(PbxPhone.mac).where(PbxPhone.ext == ext).limit(1))).first():
            if int((await client.status()).get("helper_version") or 0) < PROTECT_HELPER_VERSION:
                raise HTTPException(status_code=409, detail="למספר הזה מוגדר טלפון שולחני, וגרסת ה-helper במרכזייה עדיין לא מגנה על כתובת המשרד בזמן ההחלפה (נדרשת גרסה 3): ההחלפה תנתק את הטלפון ואחרי 5 ניסיונות כושלים המרכזייה תחסום את כל המשרד.")
            args["protect"] = True
        data = await client.call("ext.rotate_secret", args)
    except PbxError as e:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_EXT_ROTATE", module="telephony", status=502, ip_address=ip, details={"ext": ext, "error": e.code})
        raise _http(e)
    devices = data.get("devices") if isinstance(data, dict) else None
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_EXT_ROTATE", module="telephony", status=200, ip_address=ip, details={"ext": ext})
    out = {"ext": ext, "rotated": True, "devices": devices if isinstance(devices, int) else None, "protected_s": None, "resync_sent": None}
    if isinstance(data, dict):
        out["protected_s"] = data.get("protected_s") if isinstance(data.get("protected_s"), int) else None
        out["resync_sent"] = data.get("resync_sent") if isinstance(data.get("resync_sent"), int) else None
    return out


async def _status(db: AsyncSession) -> dict:
    row = await store.get_or_create(db)
    out = {"configured": bool(row.admin_pwd_enc), "set_at": _iso(row.admin_pwd_set_at), "set_by": row.admin_pwd_set_by, "pbx": None, "demo": row.simulate}
    if store.configured(row) and (row.enabled or row.simulate):
        try:
            d = await store.build_client(row).call("admin.password.status")
            out["pbx"] = {"set": bool(d.get("set")), "updated_at": d.get("updated_at")} if isinstance(d, dict) else None
        except PbxError:
            out["pbx"] = None                       # an older helper without the operation: the card says «unknown», it is not an error of the page
    return out


class AdminPwdIn(BaseModel):
    password: str = Field("", max_length=32)         # empty = the portal generates a strong one
    confirm: bool = False


@router.get("/admin-password")
async def admin_password_status(db: AsyncSession = Depends(get_db), _u: User = Depends(adm_read)):
    return await _status(db)


@router.post("/admin-password")
async def set_admin_password(body: AdminPwdIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(adm_write)):
    """Sets (or replaces) the admin password of ALL the M7 phones: sent to the helper first, saved only when the PBX accepted it. The phones take
    it with their next file (up to a day). 12–32 letters and digits (a symbol would break the phone's XML or form)."""
    if not body.confirm:
        raise HTTPException(status_code=422, detail="נדרש אישור מפורש")
    pwd = body.password or "".join(secrets.choice(PWD_ALPHABET) for _ in range(PWD_LEN))
    if not (12 <= len(pwd) <= 32 and all(c in PWD_ALPHABET for c in pwd)):
        raise HTTPException(status_code=422, detail="הסיסמה: 12–32 אותיות באנגלית וספרות בלבד")
    row, client = await _client(db)
    ip = client_ip(request)
    try:
        data = await client.call("admin.password.set", {"password": pwd})
    except PbxError as e:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_ADMIN_PWD_SET", module="telephony", status=502, ip_address=ip, details={"error": e.code})
        raise _http(e)
    row.admin_pwd_enc, row.admin_pwd_set_at, row.admin_pwd_set_by = encrypt_password(pwd), keys.now(), user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_ADMIN_PWD_SET", module="telephony", status=200, ip_address=ip,
                          details={"generated": not body.password, "phones": (data or {}).get("phones") if isinstance(data, dict) else None})      # never the password
    return {**(await _status(db)), "phones": (data or {}).get("phones") if isinstance(data, dict) else None}


@router.post("/admin-password/reveal")
async def reveal_admin_password(request: Request, response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(adm_write)):
    """Shows the saved admin password (the person must log in to a phone's web page with it). Every look is in the audit (who, when — not the value)."""
    row = await store.get_or_create(db)
    if not row.admin_pwd_enc:
        raise HTTPException(status_code=404, detail="עדיין לא הוגדרה סיסמת מנהל")
    response.headers["Cache-Control"] = "no-store, private"
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_ADMIN_PWD_REVEAL", module="telephony", status=200, ip_address=client_ip(request), details={})
    return {"password": decrypt_password(row.admin_pwd_enc)}
