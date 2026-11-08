"""The monitor «a desk phone is not on the PBX» (docs/asterisc/INTEGRATION_PLAN.md stage 5, PBX report 2026-11-07 §1.5: the office phones were off for days
and nobody saw it). Every 5 minutes (Celery `pbx_monitor_tick`) one `status` call records who is registered; a number that has a desk phone in the list
and no device for `minutes` — counted from the start of today's working hours at the earliest — shows in the bell. Mobile Linphone numbers (no desk phone)
are not watched: an app that is closed is not a fault. Pure functions here; the DB part is `record`."""
import re
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Jerusalem")
DEFAULT = {"enabled": True, "minutes": 30, "start": "08:00", "end": "18:00", "days": [6, 0, 1, 2, 3], "ignore": []}     # Sun–Thu (python weekday: Mon 0 … Sun 6)
FAILS_TO_ALERT = 3                                                                                                       # 3 failed checks (~15 minutes) = «no connection»
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def normalize(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT)
    out["enabled"] = bool(r.get("enabled", True))
    try:
        out["minutes"] = min(max(int(r.get("minutes", 30)), 5), 720)
    except (TypeError, ValueError):
        pass
    start, end = str(r.get("start", DEFAULT["start"])), str(r.get("end", DEFAULT["end"]))
    if _HHMM.match(start) and _HHMM.match(end) and start < end:
        out["start"], out["end"] = start, end
    days = r.get("days")
    if isinstance(days, list):
        d = sorted({int(x) for x in days if isinstance(x, (int, str)) and str(x).isdigit() and 0 <= int(x) <= 6})
        if d:
            out["days"] = d
    ign = r.get("ignore")
    if isinstance(ign, list):
        out["ignore"] = sorted({str(x) for x in ign if re.fullmatch(r"[0-9]{2,6}", str(x))})
    return out


def _t(hhmm: str) -> time:
    return time(int(hhmm[:2]), int(hhmm[3:]))


def window_start(now: datetime, cfg: dict) -> Optional[datetime]:
    """Start of today's working window (Israel time) when `now` is inside it, else None."""
    local = now.astimezone(TZ)
    if local.weekday() not in cfg["days"]:
        return None
    start = datetime.combine(local.date(), _t(cfg["start"]), TZ)
    end = datetime.combine(local.date(), _t(cfg["end"]), TZ)
    return start.astimezone(timezone.utc) if start <= local < end else None


def alerts(states: dict, desk_exts: set, cfg: dict, now: datetime) -> list[dict]:
    """The numbers to report: {ext, since, offline_min}. `states` is ext → an object with `registered` and `unregistered_since`."""
    if not cfg["enabled"]:
        return []
    ws = window_start(now, cfg)
    if ws is None:
        return []
    out = []
    for ext in sorted(desk_exts - set(cfg["ignore"])):
        st = states.get(ext)
        if st is None or st.registered:
            continue
        since = st.unregistered_since or now
        eff = max(since.astimezone(timezone.utc), ws)
        off = (now - eff).total_seconds() / 60
        if off >= cfg["minutes"]:
            out.append({"ext": ext, "since": since.astimezone(timezone.utc), "offline_min": int(off)})
    return out


async def record(db, status: dict, now: Optional[datetime] = None) -> None:
    """Writes what one `status` answer says into `pbx_ext_state` (the caller commits). A number first seen without a device starts its clock now —
    never earlier, so a portal that was down does not raise an alarm for what it did not see."""
    from sqlalchemy import select
    from app.models.pbx import PbxExtState
    now = now or datetime.now(timezone.utc)
    rows = {r.ext: r for r in (await db.execute(select(PbxExtState))).scalars().all()}
    for reg in status.get("registrations") or []:
        ext = str(reg.get("ext") or "")
        if not ext:
            continue
        n = len(reg.get("contacts") or [])
        row = rows.get(ext)
        if row is None:
            row = PbxExtState(ext=ext, registered=False, devices=0)
            db.add(row)
            rows[ext] = row
        if n:
            row.registered, row.devices, row.last_registered_at, row.unregistered_since = True, n, now, None
        else:
            if row.registered or row.unregistered_since is None:
                row.unregistered_since = now
            row.registered, row.devices = False, 0
