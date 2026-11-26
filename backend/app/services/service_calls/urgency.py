"""«דחיפות» of a ticket (owner 2026-11-25) — the queue's column, three levels in the portal's three colours.

Automatic (computed on every read, never stored):
* SLA — an open target past the warning threshold → 2 (brown), breached → 3 (red); only while `sla` is on in the settings;
* the waiting time — hours since the ticket was opened: from `yellow_hours` → 2, from `red_hours` → 3 (the settings);
* VIP — one level up (only while `vip` is on).
The level is the highest of SLA and waiting time, then the VIP step. A person with «קביעת דחיפות» (`service_calls.urgency`) may set
it by hand (`svc_tickets.urgency`) — then that level is shown until he puts it back to «אוטומטית». Closed tickets have none.
The settings are `svc_settings.options.urgency` (`settings.normalize_options`). The sort of the queue uses `sql_level` — the same
rules in SQL; keep the two equal (`tests/test_service_calls.py::test_urgency`).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import case, func

from app.models.service_calls import SvcTicket

LEVELS = {1: "רגילה", 2: "גבוהה", 3: "בהול"}          # owner 2026-11-26: green / brown / red
CLOSED = ("closed", "final", "cancelled")


def auto_level(t: Any, opts: dict, warn_pct: int, now: Optional[datetime] = None) -> tuple[int, list[str]]:
    """(level, the reasons in Hebrew) without the manual mark."""
    from app.services.service_calls import sla
    now = now or datetime.now(timezone.utc)
    level, why = 1, []
    if opts.get("sla", True):
        b = sla.brief(t.sla_status)
        if b and b.get("open_breach"):
            level = 3
            why.append("חריגה מ-SLA")
        elif b and b.get("pct") is not None and b["pct"] >= warn_pct:
            level = 2
            why.append(f"SLA בסיכון ({b['pct']}%)")
    if t.started_at:
        hours = (now - t.started_at).total_seconds() / 3600
        w = 3 if hours >= opts["red_hours"] else 2 if hours >= opts["yellow_hours"] else 1
        if w > 1:
            why.append(f"פתוחה {int(hours)} שעות")
        level = max(level, w)
    if opts.get("vip", True) and t.vip:
        if level < 3:
            why.append("VIP — דרגה אחת למעלה")
        level = min(3, level + 1)
    return level, why


def of(t: Any, opts: dict, warn_pct: int, by: Optional[str] = None, now: Optional[datetime] = None) -> Optional[dict]:
    """The queue row's / the card's «דחיפות»: {level, label, auto, manual, why}; None for a closed ticket."""
    if t.state in CLOSED or not t.prio_active:
        return None
    auto, why = auto_level(t, opts, warn_pct, now)
    level = t.urgency if t.urgency in LEVELS else auto
    return {"level": level, "label": LEVELS[level], "auto": auto, "manual": t.urgency in LEVELS, "why": why,
            **({"by": by} if t.urgency in LEVELS and by else {})}


def sql_level(opts: dict, warn_pct: int, now: Optional[datetime] = None):
    """The same level in SQL, for the queue's sort (the list is paged on the server)."""
    from app.services.service_calls import sla
    now = now or datetime.now(timezone.utc)
    lvl = case((SvcTicket.started_at <= now - timedelta(hours=opts["red_hours"]), 3),
               (SvcTicket.started_at <= now - timedelta(hours=opts["yellow_hours"]), 2), else_=1)
    if opts.get("sla", True):
        s = case((sla.queue_cond("breached"), 3), (sla.queue_cond("risk", warn_pct), 2), else_=1)
        lvl = func.greatest(lvl, s)
    if opts.get("vip", True):
        lvl = func.least(3, lvl + case((SvcTicket.vip.is_(True), 1), else_=0))
    return func.coalesce(SvcTicket.urgency, lvl)
