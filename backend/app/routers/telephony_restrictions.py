"""Telephony: the limits of the PBX (stage C, docs/asterisc/STAGE_C_DESIGN.md). Included into `routers/telephony.py` (same prefix).
Step C1 — READ ONLY: what the helper (v5) says about outgoing routes, trunk channel limits, PIN sets (only how many) and the devices per number.
The writing steps (C2+) come with their own routes, preview and confirmation. Everything is under `telephony.restrictions`."""
import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission
from app.models.user import User
from app.services.pbx import store
from app.services.pbx.contract import PbxError

router = APIRouter()
res_read = check_permission("telephony.restrictions", "read")
MIN_HELPER = 5
CACHE_S = 8                                  # the helper answers `restrictions.get` at most once per 5 s: a page and a refresh button share one answer
_cache: dict[str, tuple[float, dict]] = {}


def _classify(route: dict) -> str:
    return "emergency" if route.get("emergency") else ("pin" if route.get("pinset") else "open")


@router.get("/restrictions")
async def get_restrictions(refresh: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(res_read)):
    row = await store.get_or_create(db)
    base = {"available": False, "reason": None, "helper_version": None, "demo": row.simulate}
    if not (store.configured(row) and row.enabled):
        return {**base, "reason": "not_configured"}
    key = f"{row.host}:{row.ssh_port}"
    hit = _cache.get(key)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    client = store.build_client(row)
    try:
        version = int((row.last_status or {}).get("helper_version") or 0)
        if version < MIN_HELPER:                                              # the stored status may be old: ask the PBX once
            version = int((await client.status()).get("helper_version") or 0)
        if version < MIN_HELPER:
            return {**base, "reason": "helper_outdated", "helper_version": version}
        data = await client.restrictions()
        changes = await client.changes()
    except PbxError as e:
        return {**base, "reason": e.code, "message": e.message}
    routes = [{**r, "kind": _classify(r)} for r in data.get("routes") or []]
    out = {**base, "available": True, "helper_version": version, "routes": routes, "trunks": data.get("trunks") or [], "pinsets": data.get("pinsets") or [],
           "extensions": data.get("extensions") or [], "lockdown": data.get("lockdown") or {"on": False}, "changes": changes[:50]}
    _cache[key] = (time.monotonic(), out)
    return out


# ---------- step C2: changing the limits (preview → confirm → apply; helper v6) ----------
import logging
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from app.dependencies import client_ip
from app.routers.telephony_admin import _http
from app.services.pbx import restrictions as rs
from app.utils.audit_logger import log_audit_event

log = logging.getLogger(__name__)
res_write = check_permission("telephony.restrictions", "write")


class ChangeIn(BaseModel):
    op: Literal["route.patterns.set", "trunk.maxchans.set", "ext.max_contacts.set", "change.rollback"]
    args: dict = Field(default_factory=dict)
    reason: str = Field("", max_length=200)
    digest: str = Field("", max_length=64)           # of the preview the person confirmed


def _status_code(code: str) -> int:
    return {"unsafe_pattern": 422, "bad_request": 422, "unknown_route": 422, "unknown_trunk": 422, "unknown_ext": 422, "emergency_route": 422, "conflict": 409,
            "not_found": 404, "locked": 409, "rate_limited": 429, "verify_failed": 502}.get(code, 0)


def _err(e: PbxError) -> HTTPException:
    sc = _status_code(e.code)
    return HTTPException(status_code=sc, detail=e.message) if sc else _http(e)


async def _writer(db: AsyncSession):
    """(row, client) of a PBX that can take writes: a real, connected helper of version 6 or newer."""
    row = await store.get_or_create(db)
    if not (store.configured(row) and row.enabled) or row.simulate:
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא פעיל")
    client = store.build_client(row)
    try:
        version = int((await client.status()).get("helper_version") or 0)
    except PbxError as e:
        raise _err(e)
    if version < rs.MIN_WRITE_HELPER:
        raise HTTPException(status_code=409, detail=f"שינוי הגבלות דורש helper בגרסה {rs.MIN_WRITE_HELPER} ומעלה (בשרת הטלפוניה: {version})")
    return row, client


async def _routes_of(row, client) -> list[dict]:
    """The routes as the PBX says (the page's 8-second cache first: the helper answers `restrictions.get` at most once per 5 s)."""
    hit = _cache.get(f"{row.host}:{row.ssh_port}")
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1].get("routes") or []
    return (await client.restrictions()).get("routes") or []


async def _checked_args(row, client, op: str, args: dict) -> dict:
    """The arguments as the contract wants them; for a route's patterns the portal also checks what the helper will (emergency, PIN) before the round trip."""
    try:
        a = rs.clean_args(op, args)
        if op == "route.patterns.set":
            route = next((r for r in await _routes_of(row, client) if r.get("name") == a["route"]), None)
            if route is None:
                raise PbxError("unknown_route")
            if route.get("emergency"):
                raise PbxError("emergency_route")
            a["patterns"] = rs.clean_patterns(a["patterns"], route.get("pinset") is not None)
        return a
    except PbxError as e:
        raise _err(e)


@router.post("/restrictions/preview")
async def preview_change(body: ChangeIn, db: AsyncSession = Depends(get_db), user: User = Depends(res_write)):
    """What would change — nothing is written (the helper's `dry_run`). The `digest` is what the confirmation signs."""
    _row, client = await _writer(db)
    args = await _checked_args(_row, client, body.op, body.args)
    try:
        data = await client.change(body.op, args, dry_run=True, by=user.username)
    except PbxError as e:
        raise _err(e)
    return {"op": body.op, "diff": data["diff"], "digest": rs.digest(data["diff"]), "note": data.get("note"), "changed": bool(data["diff"])}


@router.post("/restrictions/apply")
async def apply_change(body: ChangeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(res_write)):
    """Writes what the person saw: the preview is asked for again and must give the same `digest`, otherwise 409 (the PBX changed meanwhile)."""
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="חובה לציין סיבה לשינוי")
    _row, client = await _writer(db)
    args = await _checked_args(_row, client, body.op, body.args)
    try:
        fresh = await client.change(body.op, args, dry_run=True, by=user.username)
        if not fresh["diff"]:
            raise HTTPException(status_code=409, detail="אין מה לשנות — המרכזייה כבר במצב הזה")
        if not body.digest or rs.digest(fresh["diff"]) != body.digest:
            raise HTTPException(status_code=409, detail="המרכזייה השתנתה מאז התצוגה המקדימה — יש להציג אותה שוב")
        data = await client.change(body.op, args, dry_run=False, by=user.username, reason=reason)
    except PbxError as e:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_RESTRICTION_FAILED", module="telephony", status=_status_code(e.code) or 502, ip_address=client_ip(request),
                              details={"op": body.op, "error": e.code})
        raise _err(e)
    _cache.clear()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_RESTRICTION_CHANGE", module="telephony", status=200, ip_address=client_ip(request),
                          details={"op": body.op, "change_id": data.get("change_id"), "reason": reason, "diff": data["diff"]})      # no secrets exist in a diff (PIN values never)
    try:                                                                                                         # a letter to the Creators; a failed letter never undoes a change
        from app.services import portal_address
        from app.services.domain_email_service import resolve_any_smtp, send_html
        from app.services.user_groups import creator_emails
        to = await creator_emails(db)
        if to:
            link = f"{((await portal_address.direct_base(db)) or '').rstrip('/')}/telephony?tab=security"
            subject, html_body = rs.render_mail(body.op, user.username, reason, data["diff"], str(data.get("change_id")), link)
            await send_html(await resolve_any_smtp(db), to, subject, html_body)
    except Exception as e:                                    # noqa: BLE001
        log.warning("PBX restriction mail not sent: %s", e)
    return {"change_id": data.get("change_id"), "applied": bool(data.get("applied")), "diff": data["diff"], "reloaded": bool(data.get("reloaded")), "note": data.get("note")}


@router.get("/restrictions/changes/{change_id}")
async def get_change(change_id: str, db: AsyncSession = Depends(get_db), _u: User = Depends(res_read)):
    if not rs.CHANGE_ID_RE.match(change_id):
        raise HTTPException(status_code=404, detail="השינוי לא נמצא")
    _row, client = await _writer(db)
    try:
        return await client.change_get(change_id)
    except PbxError as e:
        raise _err(e)
