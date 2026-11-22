"""
«טלפוניה» → «שיחות»: «התקשרות חזרה» — a call from the journal on my own phone (owner 2026-11-19).

GET  /telephony/me/devices               my internal number and the devices registered on it now (for the «from which device» question)   calls_own | calls_all
POST /telephony/calls/{id}/dial          the PBX rings my phone (one device or all of them); when I answer it calls the number of that call   calls_own | calls_all

The PBX does it (helper ≥ 9, `call.originate`: ext, number, optionally one registered contact by ip + port); the call then goes out exactly as if
I had dialled it on that phone — the same outbound routes, PINs and caller ID. The portal only asks: no number typed by hand (only the number
of a call of the journal I may see, or — owner 2026-11-21 — the contact of a «קריאות שירות» ticket, routers/service_calls.py), never an
emergency or a hidden number, only my own number. Every dial is in the audit (`originate` is the one function that asks the PBX).
"""
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, client_ip, user_can
from app.models.pbx import PbxCall
from app.models.user import User
from app.services.pbx import calls as pbx_calls, devices, store
from app.services.pbx.contract import PbxError
from app.utils.audit_logger import log_audit_event

router = APIRouter()
calls_any = check_any_permission(["telephony.calls_own", "telephony.calls_all"], "read")

DIAL_HELPER_VERSION = 9
HIDDEN = {"anonymous", "unknown", "private", "restricted", "unavailable"}


def dial_number(raw: Optional[str]) -> Optional[str]:
    """The number as one dials it on an Israeli phone: +972 / 972 → 0…; digits only. None = not dialable from the portal."""
    if not raw or raw.strip().lower() in HIDDEN or pbx_calls.is_emergency(raw):
        return None
    d = pbx_calls.digits(raw)
    if raw.strip().startswith("+972") or (d.startswith("972") and len(d) in (11, 12)):
        d = "0" + d[3:]
    elif raw.strip().startswith("+") or d.startswith("00"):
        return None                                         # abroad: the portal does not start calls abroad
    if not re.fullmatch(r"0\d{8,9}|1\d{9}|\d{4}", d):        # a local number, 1-800 / 1-700 (10 digits), a 4-digit service number («*2000»)
        return None
    return d


def device_id(c: dict) -> str:
    return f"{c.get('ip') or ''}:{c.get('port') or ''}"


async def _my_devices(db: AsyncSession, ext: str) -> tuple:
    """(client, helper_version, [registered contacts of ext]) — the PBX's status."""
    row = await store.get_or_create(db)
    if not store.configured(row) or not (row.enabled or row.simulate):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    client = store.build_client(row)
    st = await client.status()
    contacts = next((r.get("contacts") or [] for r in st.get("registrations") or [] if r.get("ext") == ext), [])
    return client, int(st.get("helper_version") or 0), contacts


def _describe(c: dict) -> dict:
    info = devices.parse_agent(c.get("user_agent"))
    title = info.get("device_name") or " ".join(x for x in (info.get("brand") if info.get("brand") != info.get("app") else "", info.get("model"), info.get("app")) if x) \
        or (c.get("user_agent") or "מכשיר")
    return {"id": device_id(c), "kind": info["kind"], "kind_label": devices.KIND_LABEL[info["kind"]], "label": title[:80], "ip": c.get("ip") or ""}


@router.get("/me/devices")
async def my_devices(db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    """My number and what is registered on it now; `ready` = the PBX can start calls from the portal (helper ≥ 9)."""
    if not user.pbx_extension:
        return {"ext": None, "devices": [], "ready": False, "reason": "לא שויך לך מספר פנימי"}
    try:
        _c, version, contacts = await _my_devices(db, user.pbx_extension)
    except PbxError as e:
        return {"ext": user.pbx_extension, "devices": [], "ready": False, "reason": e.message}
    ready = version >= DIAL_HELPER_VERSION
    return {"ext": user.pbx_extension, "devices": [_describe(c) for c in contacts], "ready": ready,
            "reason": None if ready else f"התקשרות מהפורטל דורשת גרסה {DIAL_HELPER_VERSION} של ה-helper במרכזייה (עכשיו {version})"}


class DialIn(BaseModel):
    device: Optional[str] = Field(None, max_length=64)       # one of /me/devices; empty = every device of my number rings


@router.post("/calls/{call_id}/dial")
async def dial(call_id: uuid.UUID, body: DialIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_any)):
    c = await db.get(PbxCall, call_id)
    mine = bool(user.pbx_extension) and c is not None and (c.ext == user.pbx_extension or user.pbx_extension in (c.rang_exts or []))
    if c is None or not (mine or user_can(user, "telephony.calls_all", "read")):
        raise HTTPException(status_code=404, detail="השיחה לא נמצאה")
    return await originate(db, user, c.external_number, body.device, client_ip(request), target_id=str(c.id))


async def originate(db: AsyncSession, user: User, raw_number: Optional[str], device: Optional[str], ip: Optional[str], target_id: str,
                    extra: Optional[dict] = None) -> dict:
    """The one way the portal asks the PBX to ring my phone and then dial (helper ≥ 9, `call.originate`). The number always comes
    from the portal's own records (a call of the journal; owner 2026-11-21: also the contact of a «קריאות שירות» ticket) — never
    typed by hand; never hidden / emergency / abroad; only my own internal number; every attempt audited."""
    if not user.pbx_extension:
        raise HTTPException(status_code=409, detail="לא שויך לך מספר פנימי — מנהל הטלפוניה משייך אותו ב«מספרים ומכשירים»")
    number = dial_number(raw_number)
    if not number:
        raise HTTPException(status_code=422, detail="אי אפשר להתקשר למספר הזה מהפורטל (מספר חסוי, חירום או חו״ל)")
    ext = user.pbx_extension
    try:
        client, version, contacts = await _my_devices(db, ext)
        if version < DIAL_HELPER_VERSION:
            raise HTTPException(status_code=409, detail=f"התקשרות מהפורטל דורשת גרסה {DIAL_HELPER_VERSION} של ה-helper במרכזייה (עכשיו {version})")
        if not contacts:
            raise HTTPException(status_code=409, detail=f"אין מכשיר מחובר למספר {ext} — פתחו את Linphone או בדקו את הטלפון השולחני")
        args: dict = {"ext": ext, "number": number}
        if device:
            hit = next((x for x in contacts if device_id(x) == device), None)
            if hit is None:
                raise HTTPException(status_code=409, detail="המכשיר שנבחר כבר לא מחובר — בחרו שוב")
            args["contact"] = {"ip": hit.get("ip"), "port": hit.get("port")}
        await client.call("call.originate", args)
    except PbxError as e:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CALL_DIAL", module="telephony", status=502, ip_address=ip,
                              target_id=target_id, details={"ext": ext, "device": device, "error": e.code, **(extra or {})})
        status = 504 if e.code == "timeout" else 409 if e.code in ("locked", "rate_limited", "not_configured") else 502
        raise HTTPException(status_code=status, detail=e.message)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_CALL_DIAL", module="telephony", status=200, ip_address=ip,
                          target_id=target_id, details={"ext": ext, "device": device or "all", **(extra or {})})
    return {"ext": ext, "number": number, "device": device or None}
