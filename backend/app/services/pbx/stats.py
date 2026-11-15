"""Statistics of the PBX calls (docs/asterisc/INTEGRATION_ANALYSIS.md ideas F and G, stage 7): minutes per company, calls per technician and hour, the share of
missed ones, the average time to answer. Pure functions over the call rows (`summarize`) — one query in the router, the numbers are computed here, so they
can be tested without a database. Hours and weekdays are Israel time. Internal calls are not counted (they are not customers)."""
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional

from app.services.pbx.monitor import TZ

MAX_ROWS = 50000              # 12 months of one office is a few thousand; the cap only protects the page
TOP_COMPANIES = 20


def is_missed(c) -> bool:
    """An incoming call nobody answered. A call that went to the night announcement (Shidurit) or to «עוזר קולי» is a decision of the PBX, not a miss."""
    return c.direction == "in" and c.answered_at is None and c.state == "ended" and c.disposition not in ("shidurit", "ai")


def _local(dt: datetime) -> datetime:
    return dt.astimezone(TZ)


def month_range(month: str) -> tuple:
    """'2026-10' → (start, end) as UTC instants of the Israel calendar month (a call at 00:30 on the 1st belongs to the new month). ValueError when malformed."""
    y, m = (int(x) for x in month.split("-"))
    a = datetime(y, m, 1, tzinfo=TZ)
    b = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ)
    return a.astimezone(timezone.utc), b.astimezone(timezone.utc)


def summarize(calls: Iterable, names: Optional[dict] = None, top: Optional[int] = TOP_COMPANIES) -> dict:
    names = names or {}
    t = {"calls": 0, "in": 0, "out": 0, "answered": 0, "missed": 0, "shidurit": 0, "ai": 0, "talk_s": 0, "callbacks": 0}
    wait_total, wait_n = 0, 0
    hours = [{"hour": h, "in": 0, "missed": 0, "out": 0} for h in range(24)]
    weekdays = [{"weekday": d, "in": 0, "missed": 0, "out": 0} for d in range(7)]              # python weekday: Mon 0 … Sun 6
    by_ext: dict = defaultdict(lambda: {"answered": 0, "out": 0, "talk_s": 0})
    by_company: dict = defaultdict(lambda: {"calls": 0, "in": 0, "out": 0, "talk_s": 0, "missed": 0})
    for c in calls:
        if c.direction == "internal":
            continue
        t["calls"] += 1
        loc = _local(c.started_at)
        if c.direction == "out":
            t["out"] += 1
            hours[loc.hour]["out"] += 1
            weekdays[loc.weekday()]["out"] += 1
            if c.ext:
                e = by_ext[c.ext]
                e["out"] += 1
                e["talk_s"] += c.duration_s or 0
        else:
            t["in"] += 1
            hours[loc.hour]["in"] += 1
            weekdays[loc.weekday()]["in"] += 1
            if c.disposition == "shidurit":
                t["shidurit"] += 1
            elif c.disposition == "ai":
                t["ai"] += 1
            if c.answered_at is not None:
                t["answered"] += 1
                wait_total += max(int((c.answered_at - c.started_at).total_seconds()), 0)
                wait_n += 1
                if c.ext:
                    e = by_ext[c.ext]
                    e["answered"] += 1
                    e["talk_s"] += c.duration_s or 0
            elif is_missed(c):
                t["missed"] += 1
                hours[loc.hour]["missed"] += 1
                weekdays[loc.weekday()]["missed"] += 1
                if c.callback_at:
                    t["callbacks"] += 1
        t["talk_s"] += c.duration_s or 0
        if c.company_id:
            r = by_company[c.company_id]
            r["calls"] += 1
            r["in" if c.direction == "in" else "out"] += 1
            r["talk_s"] += c.duration_s or 0
            r["missed"] += 1 if is_missed(c) else 0
    t["missed_pct"] = round(100 * t["missed"] / t["in"], 1) if t["in"] else 0.0
    t["avg_answer_s"] = round(wait_total / wait_n) if wait_n else None
    companies = sorted(({"company_id": str(k), "name": names.get(k), **v} for k, v in by_company.items()), key=lambda r: (-r["talk_s"], -r["calls"]))[:top]
    exts = sorted(({"ext": k, **v} for k, v in by_ext.items()), key=lambda r: (-r["talk_s"], r["ext"]))
    return {"totals": t, "hours": hours, "weekdays": weekdays, "by_ext": exts, "by_company": companies}
