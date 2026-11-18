"""Telephony: «שלוחות» — every internal number with everything the portal knows about what is connected to it (owner 2026-11-18).
Included into `routers/telephony.py` (same prefix and module gate). Read-only: one `status` + `ext.list` of the helper (the same calls as
«טלפונים»), our MAC list, the monitor's state and the history of where each number registered from. IP addresses and devices are as
sensitive as the phones list — the same permission (telephony.phones read)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission
from app.models.pbx import PbxExtState, PbxPhone, PbxRegSeen
from app.models.user import User
from app.services.pbx import devices, phones as phones_lib, security, store
from app.services.pbx.contract import PbxError

router = APIRouter()
lines_read = check_permission("telephony.phones", "read")
HISTORY_DAYS = 90


def _iso(v):
    return v.isoformat() if v else None


def _key(ext: str):
    return (0, int(ext)) if ext.isdigit() else (1, ext)


@router.get("/lines")
async def list_lines(db: AsyncSession = Depends(get_db), _u: User = Depends(lines_read)):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    client = store.build_client(row)
    stale, error = False, None
    try:
        status = await client.status()
        exts = await client.ext_list()
    except PbxError as e:                                   # the last answer the monitor kept, marked as old
        status, exts, stale, error = row.last_status or {}, [], True, e.message
    now = datetime.now(timezone.utc)
    ours = await devices.our_addresses(db, security.normalize(row.security), now)
    names = {e["ext"]: e.get("name") or "" for e in exts}
    regs = {r.get("ext"): r.get("contacts") or [] for r in status.get("registrations") or [] if r.get("ext")}
    fetched = {phones_lib.norm_mac(p.get("mac", "")): p.get("last_fetch") for p in status.get("phones") or []}
    phones: dict[str, list] = {}
    for p in (await db.execute(select(PbxPhone).order_by(PbxPhone.mac))).scalars().all():
        phones.setdefault(p.ext, []).append(p)
    users = {u.pbx_extension: u for u in (await db.execute(select(User).where(User.pbx_extension.isnot(None)))).scalars().all()}
    states = {s.ext: s for s in (await db.execute(select(PbxExtState))).scalars().all()}
    history: dict[str, list] = {}
    seen_rows = (await db.execute(select(PbxRegSeen).where(PbxRegSeen.last_seen >= now - timedelta(days=HISTORY_DAYS))
                                  .order_by(PbxRegSeen.last_seen.desc()))).scalars().all()
    for h in seen_rows:
        if len(history.setdefault(h.ext, [])) < 20:
            history[h.ext].append({"ip": h.ip, "where": devices.ip_kind(h.ip, ours), "agent": h.agent, "first_seen": _iso(h.first_seen),
                                   "last_seen": _iso(h.last_seen)})

    def phone_out(p: PbxPhone) -> dict:
        return {"mac": p.mac, "mac_text": phones_lib.pretty(p.mac), "model": p.model, "note": p.note, "last_fetch": fetched.get(p.mac)}

    out = []
    for ext in sorted(set(names) | set(regs) | set(phones), key=_key):
        mine = phones.get(ext, [])
        devs = []
        for c in regs.get(ext, []):
            info = devices.parse_agent(c.get("user_agent"))
            phone = next((p for p in mine if info["mac"] and p.mac == info["mac"]), None)
            if phone is None and info["kind"] == "desk" and len(mine) == 1:      # one desk phone on the number: it is that one (no MAC in its agent)
                phone = mine[0]
            devs.append({**info, "kind_label": devices.KIND_LABEL[info["kind"]], "ip": c.get("ip") or "", "where": devices.ip_kind(c.get("ip"), ours),
                         "expires_in": c.get("expires_in"), "mac_text": phones_lib.pretty(info["mac"]) if info["mac"] else "",
                         # helper v8 (asked 2026-11-18, docs/asterisc/PROMPT_PBX_AGENT_2026-11-18.md): shown when the PBX gives them
                         "port": c.get("port"), "registered_at": c.get("registered_at"), "rtt_ms": c.get("rtt_ms"), "qualify": c.get("status"),
                         "phone": phone_out(phone) if phone else None})
        st, u = states.get(ext), users.get(ext)
        out.append({"ext": ext, "name": names.get(ext, ""), "user": {"username": u.username, "full_name": u.full_name} if u else None,
                    "registered": len(devs), "devices": devs, "phones": [phone_out(p) for p in mine],
                    "last_registered_at": _iso(st.last_registered_at) if st else None,
                    "unregistered_since": _iso(st.unregistered_since) if st and not st.registered else None,
                    "history": history.get(ext, [])})
    return {"lines": out, "stale": stale, "error": error, "checked_at": _iso(row.last_check_at) if stale else _iso(now), "demo": row.simulate}
