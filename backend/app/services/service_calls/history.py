"""
The one-time history import (CONCEPT.md §14, stage 3d): closed tickets of Priority from `months` before «מעקב מתאריך» up to it,
so the statistics have a base from the first day. Only on a person's «ייבוא היסטוריה» (it only marks the run as queued);
the reading runs in Celery (`service_calls_tick`, under the lock `svc:sync`) through `sync.Reader` — GET only, every call
counted — at most `PAGES_PER_TICK` pages a tick; it waits while the daily call limit is reached and while «סנכרון אוטומטי» is off.
* Only `ACTIVEFLAG eq 'N'` tickets with STARTDATE in [from, «מעקב מתאריך»): newer ones are the normal sync's.
* A ticket already in the portal is never touched; a new one gets `imported = True`, its Priority fields, the state by the
  status map (closed / final / cancelled) since STATUSDATE, VIP by the rules, and one event — no body, no time, no routes,
  no SLA terms (closed tickets are not measured).
State (`svc_settings.history`): state idle / queued / running / done / failed / cancelled, from, to, skip (the cursor),
imported, skipped, pages, calls, started_at, finished_at, by, error.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcSettings, SvcTicket
from app.services.service_calls import settings as cfg
from app.services.service_calls import sync

PAGES_PER_TICK = 3
MONTHS_DEFAULT, MONTHS_MAX = 12, 36
STATE_LABELS = {"idle": "לא הופעל", "queued": "ממתין להתחלה", "running": "רץ", "done": "הסתיים", "failed": "נכשל", "cancelled": "בוטל"}


class HistoryError(ValueError):
    pass


def public(row: SvcSettings) -> dict:
    h = dict(row.history or {})
    h.setdefault("state", "idle")
    h["state_label"] = STATE_LABELS.get(h["state"], h["state"])
    return h


def start(row: SvcSettings, months: int, by: str, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if not row.monitor_from:
        raise HistoryError("קודם קובעים «מעקב מתאריך» — ההיסטוריה היא מה שלפניו")
    if not 1 <= int(months) <= MONTHS_MAX:
        raise HistoryError(f"חודשים: בין 1 ל-{MONTHS_MAX}")
    if (row.history or {}).get("state") in ("queued", "running"):
        raise HistoryError("הייבוא כבר רץ")
    to = row.monitor_from
    y, m = to.year, to.month - months
    while m <= 0:
        m, y = m + 12, y - 1
    frm = date(y, m, min(to.day, 28))
    row.history = {"state": "queued", "from": frm.isoformat(), "to": to.isoformat(), "months": int(months), "skip": 0, "imported": 0, "skipped": 0,
                   "pages": 0, "calls": 0, "by": by, "queued_at": now.isoformat(), "started_at": None, "finished_at": None, "error": None}
    return row.history


def cancel(row: SvcSettings, now: Optional[datetime] = None) -> dict:
    h = dict(row.history or {})
    if h.get("state") not in ("queued", "running"):
        raise HistoryError("אין ייבוא שרץ")
    h.update(state="cancelled", finished_at=(now or datetime.now(timezone.utc)).isoformat())
    row.history = h
    return h


async def step(db: AsyncSession, reader: "sync.Reader", now: Optional[datetime] = None, used_today: Optional[int] = None) -> Optional[dict]:
    """One batch of the import (the tick). Returns the counts of this batch, or None when nothing is to be done."""
    now = now or datetime.now(timezone.utc)
    row = await sync.get_or_create(db)
    h = dict(row.history or {})
    if h.get("state") not in ("queued", "running"):
        return None
    used = sync.calls_today() if used_today is None else used_today
    if row.daily_call_limit and used + PAGES_PER_TICK > row.daily_call_limit:
        return {"waiting": "daily limit"}
    frm, to = cfg.day_start(date.fromisoformat(h["from"])), cfg.day_start(date.fromisoformat(h["to"]))
    flt = f"ACTIVEFLAG eq 'N' and STARTDATE ge {sync._odata_time(frm)} and STARTDATE lt {sync._odata_time(to)}"
    status_map, rules = cfg.normalize_status_map(row.status_map), cfg.normalize_rules(row.rules)
    companies = await sync._company_map(db)
    if h["state"] == "queued":
        h.update(state="running", started_at=now.isoformat())
    batch = {"imported": 0, "skipped": 0, "pages": 0}
    calls0 = reader.calls
    try:
        for _ in range(PAGES_PER_TICK):
            page = reader.get("svc_history", "DOCUMENTS_Q", {"$select": sync.FIELDS, "$filter": flt, "$orderby": "DOC",
                                                             "$top": str(sync.PAGE), "$skip": str(h["skip"])}).get("value", [])
            batch["pages"] += 1
            docnos = [sync._s(r.get("DOCNO"), 16) for r in page if r.get("DOCNO")]
            have = set((await db.execute(select(SvcTicket.docno).where(SvcTicket.docno.in_(docnos)))).scalars()) if docnos else set()
            for r in page:
                docno = sync._s(r.get("DOCNO"), 16)
                if not docno or docno in have:
                    batch["skipped"] += 1
                    continue
                f = sync.fields_of(r)
                if f["prio_active"]:                      # the filter says closed — never trust it blindly
                    batch["skipped"] += 1
                    continue
                t = SvcTicket(docno=docno, **f, prio_hash=sync._hash(f), synced_at=now, imported=True,
                              company_id=companies.get((f["custname"] or "").upper()),
                              state=cfg.state_for(f["prio_status"], status_map, False), state_since=f["prio_status_at"] or f["started_at"] or now,
                              version=1)
                if cfg.is_vip(f["prio_status"], f["call_type"], rules):
                    t.vip, t.vip_source = True, "priority"
                db.add(t)
                await db.flush()
                db.add(SvcEvent(ticket_id=t.id, kind="imported", source="priority", at=now, data={"status": f["prio_status"]}))
                have.add(docno)
                batch["imported"] += 1
            h["skip"] += len(page)
            if len(page) < sync.PAGE:
                h.update(state="done", finished_at=now.isoformat())
                break
        for k in ("imported", "skipped", "pages"):
            h[k] = h.get(k, 0) + batch[k]
        h["calls"] = h.get("calls", 0) + reader.calls - calls0
        row.history = h
        await db.commit()
    except Exception as exc:   # noqa: BLE001 — the text goes to the panel
        await db.rollback()
        row = await sync.get_or_create(db)
        h = dict(row.history or {})
        h.update(state="failed", error=str(exc)[:300], finished_at=now.isoformat(), calls=h.get("calls", 0) + reader.calls - calls0)
        row.history = h
        await db.commit()
    return batch
