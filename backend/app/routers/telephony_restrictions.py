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
