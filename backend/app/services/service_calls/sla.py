"""
SLA of «קריאות שירות» (CONCEPT.md §11, stage 3a) — everything in the portal, nothing in Priority.

* The terms (`settings.normalize_terms`) come from the company's agreement valid on the day the ticket arrived (the newest
  `valid_from`), else from the default policy — «vip» for a VIP ticket, «default» otherwise. They are copied into
  `svc_tickets.sla` once, with the agreement's version (`snapshot`) — a later change of the agreement / policy never rewrites
  a ticket that already has its terms. Tickets closed before they got terms are not measured.
* Level: Priority's PRIORITY through `sla.priority_map` (a setting). Empty target = «אין יעד» (no status, no alert).
* Clock: working minutes of the portal calendar (or 24/7), from STARTDATE. A wait whose reason is in the terms' `stops`
  («ממתין ללקוח», «ממתין לחלק», «מועד מוסכם», «הצעת מחיר» by default) stops it. The stretches are kept in `svc_sla_pauses`,
  reconciled by the tick from the ticket's own state and `state_since` (`sync_pauses`) — so a wait started anywhere (a person,
  a route, Priority) is seen without every writer knowing about SLA. A hand-over never resets the clock; an automatic
  reply is not a first response (only a technician's message, `kind == "reply"`).
* First response: the first technician's message to the customer, or (a setting) the first move out of «ממתינה להקצאה».
  Resolve: the ticket reached «נסגרה» / «סגורה סופית». Visit / lab: working days from the first visit / receiving the
  device to the first arrival / «מוכן להחזרה».
* A target once met is frozen. Warnings at `warn_pct` (VIP: `vip_warn_pct`) and the breach at 100 % are `svc_sla_marks`,
  once each, never deleted; a breach adds an event «חריגה מיעד SLA» with what the ticket was at that moment and may be
  explained («הסבר חריגה») — the explanation is shown in the reports, the breach stays.
* Only records and notifies: never changes a ticket's state / owner, never writes to Priority.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import JSONPATH, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import (SvcAgreement, SvcEvent, SvcLabJob, SvcMessage, SvcSettings, SvcSlaMark, SvcSlaPause,
                                      SvcTicket, SvcVisit)
from app.services.service_calls import settings as cfg

DONE = ("closed", "final", "cancelled")
MAX_DAYS = 800                     # a walk over the calendar never goes further (a calendar without working hours)
TAKE_EVENTS = ("taken", "assigned", "transferred", "trip_assigned")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- the calendar ----------

def _periods(cal: dict, d: date) -> list[tuple[datetime, datetime]]:
    if d.isoformat() in {h["date"] for h in cal.get("holidays", [])}:
        return []
    out = []
    for a, b in cal.get("days", {}).get(cfg.DAYS[(d.weekday() + 1) % 7], []):
        ah, am = (int(x) for x in a.split(":"))
        bh, bm = (int(x) for x in b.split(":"))
        start = datetime.combine(d, time(ah, am), cfg.TZ)
        end = datetime.combine(d + timedelta(days=1), time(0, 0), cfg.TZ) if (bh, bm) == (24, 0) else datetime.combine(d, time(bh, bm), cfg.TZ)
        if end > start:
            out.append((start, end))
    return out


def work_minutes(cal: dict, hours: str, start: datetime, end: datetime) -> float:
    if end <= start:
        return 0.0
    if hours == "24x7":
        return (end - start).total_seconds() / 60
    total, d, last, n = 0.0, start.astimezone(cfg.TZ).date(), end.astimezone(cfg.TZ).date(), 0
    while d <= last and n < MAX_DAYS:
        for a, b in _periods(cal, d):
            span = (min(b, end) - max(a, start)).total_seconds()
            if span > 0:
                total += span
        d, n = d + timedelta(days=1), n + 1
    return total / 60


def add_work_minutes(cal: dict, hours: str, start: datetime, minutes: float) -> Optional[datetime]:
    """The moment `minutes` working minutes after `start` (None: the calendar has no working time ahead)."""
    if minutes <= 0:
        return start
    if hours == "24x7":
        return start + timedelta(minutes=minutes)
    left, d = minutes * 60, start.astimezone(cfg.TZ).date()
    for _ in range(MAX_DAYS):
        for a, b in _periods(cal, d):
            a = max(a, start)
            span = (b - a).total_seconds()
            if span <= 0:
                continue
            if span >= left:
                return (a + timedelta(seconds=left)).astimezone(timezone.utc)
            left -= span
        d += timedelta(days=1)
    return None


def is_work_day(cal: dict, hours: str, d: date) -> bool:
    return hours == "24x7" or bool(_periods(cal, d))


def days_due(cal: dict, hours: str, start: datetime, n: int) -> Optional[datetime]:
    """The end of the n-th working day after the day of `start` (Israel's date)."""
    d, got = start.astimezone(cfg.TZ).date(), 0
    for _ in range(MAX_DAYS):
        d += timedelta(days=1)
        if is_work_day(cal, hours, d):
            got += 1
            if got >= n:
                return datetime.combine(d + timedelta(days=1), time(0, 0), cfg.TZ).astimezone(timezone.utc)
    return None


# ---------- the terms of a ticket ----------

async def agreement_for(db: AsyncSession, company_id, day: date) -> Optional[SvcAgreement]:
    if company_id is None:
        return None
    return (await db.execute(select(SvcAgreement).where(
        SvcAgreement.company_id == company_id, SvcAgreement.valid_from <= day,
        or_(SvcAgreement.valid_to.is_(None), SvcAgreement.valid_to >= day)).order_by(SvcAgreement.valid_from.desc(), SvcAgreement.id.desc()))).scalars().first()


def snapshot_of(t: SvcTicket, sla_cfg: dict, ag: Optional[SvcAgreement], plan_name: Optional[str], now: datetime) -> dict:
    level = cfg.level_of(t.prio_priority, sla_cfg)
    if ag is not None:
        terms, src = cfg.normalize_terms(ag.terms), {"source": "agreement", "agreement_id": ag.id, "version": ag.version,
                                                    "name": ag.title or plan_name or "הסכם שירות"}
    else:
        key = "vip" if t.vip else "default"
        terms, src = sla_cfg["policies"][key], {"source": "policy", "policy": key, "name": "מדיניות VIP" if key == "vip" else "מדיניות ברירת מחדל"}
    row = terms["targets"][level]
    return {**src, "level": level, "hours": terms["hours"], "stops": terms["stops"], "at": now.isoformat(), "lab_stop_parts": terms["lab_stop_parts"],
            "targets": {"response": row["response_min"], "resolve": row["resolve_min"], "visit": terms["visit_days"], "lab": terms["lab_days"]}}


def pause_reason(t: SvcTicket) -> Optional[str]:
    if t.state == "waiting":
        return t.wait_reason if t.wait_reason in cfg.WAIT_REASONS else "other"
    if t.state == "quote":
        return "quote"
    return None


async def sync_pauses(db: AsyncSession, t: SvcTicket, open_pause: Optional[SvcSlaPause], now: datetime) -> None:
    """Make the open pause match the ticket now. The moment of the change is `state_since` (when the ticket entered its
    current state) when it is not older than the open pause, else now: close the pause there, open the new one there."""
    want = pause_reason(t) if t.state not in DONE else None
    if open_pause is not None and open_pause.reason == want:
        return
    floor = open_pause.started_at if open_pause is not None else None
    moved = t.state_since if (t.state_since and (floor is None or t.state_since >= floor)) else now
    moved = min(moved, now)
    if open_pause is not None:
        open_pause.ended_at = moved
    if want is not None:
        db.add(SvcSlaPause(ticket_id=t.id, reason=want, started_at=moved))


def _merged(ivs: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    out: list[list[datetime]] = []
    for a, b in sorted(ivs):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


async def first_response(db: AsyncSession, t: SvcTicket, formula: str, unassigned_logins: list) -> Optional[datetime]:
    if formula == "take":
        at = (await db.execute(select(SvcEvent.at).where(SvcEvent.ticket_id == t.id, SvcEvent.kind.in_(TAKE_EVENTS)).order_by(SvcEvent.at).limit(1))).scalar()
        prio = [e for e in (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id, SvcEvent.kind == "technician").order_by(SvcEvent.at))).scalars()
                if (e.data or {}).get("after") and (e.data or {}).get("after") not in unassigned_logins]
        cands = [x for x in (at, prio[0].at if prio else None) if x]
        return min(cands) if cands else None
    from app.models.service_calls import SvcOutbox
    rows = (await db.execute(select(SvcMessage.at, SvcOutbox.state, SvcOutbox.sent_at).outerjoin(SvcOutbox, SvcOutbox.id == SvcMessage.outbox_id)
                             .where(SvcMessage.ticket_id == t.id, SvcMessage.kind == "reply"))).all()
    cands = [(sent if outbox_state is not None else at) for at, outbox_state, sent in rows
             if outbox_state is None or (outbox_state == "sent" and sent)]
    return min(cands) if cands else None


def compute(t: SvcTicket, cal: dict, pauses: list[SvcSlaPause], visit: tuple, lab: tuple, now: datetime) -> dict:
    """The status of every target with a value. visit / lab = (start, met_at) or (None, None)."""
    snap, prev = t.sla or {}, t.sla_status or {}
    hours, stops, tg = snap.get("hours", "calendar"), set(snap.get("stops") or []), snap.get("targets") or {}
    done = t.state in DONE
    end_all = (t.state_since or t.closed_at or now) if done else now
    start = t.started_at or now
    ivs = _merged((max(p.started_at, start), p.ended_at or now) for p in pauses if p.reason in stops)
    paused_now = (not done) and any(p.ended_at is None and p.reason in stops for p in pauses)

    def elapsed(end: datetime) -> float:
        total = work_minutes(cal, hours, start, end)
        for a, b in ivs:
            total -= work_minutes(cal, hours, a, min(b, end))
        return max(total, 0.0)

    out: dict = {}
    resolved = (t.state_since or t.closed_at) if t.state in ("closed", "final") else None
    for key, met in (("response", t.first_response_at), ("resolve", resolved)):
        target = tg.get(key)
        if not target:
            continue
        if (prev.get(key) or {}).get("met_at") or (prev.get(key) or {}).get("final"):
            out[key] = prev[key]
            continue
        end = met or end_all
        el = elapsed(end)
        row = {"target": target, "unit": "min", "elapsed": round(el), "pct": int(el * 100 // target), "met_at": met.isoformat() if met else None,
               "breached": el >= target, "paused": paused_now and not met, "due_at": None, "final": bool(done and not met)}
        if not met and not done and not paused_now and el < target:
            due = add_work_minutes(cal, hours, now, target - el)
            row["due_at"] = due.isoformat() if due else None
        out[key] = row
    for key, (st, met, held) in (("visit", (*visit[:2], [])), ("lab", (*lab[:2], lab[2] if len(lab) > 2 else []))):
        n = tg.get(key)
        if not n or st is None:
            continue
        if (prev.get(key) or {}).get("met_at") or (prev.get(key) or {}).get("final"):
            out[key] = prev[key]
            continue
        if key == "lab" and snap.get("lab_stop_parts") and held:      # «ממתין לחלקים» days move the due date (old terms: not)
            n = n + paused_work_days(cal, hours, st, held, met or end_all)
        due = days_due(cal, hours, st, n)
        end = met or end_all
        span = (due - st).total_seconds() if due else 0
        pct = int(max((end - st).total_seconds(), 0) * 100 // span) if span > 0 else 0
        out[key] = {"target": n, "unit": "days", "pct": pct, "met_at": met.isoformat() if met else None, "breached": bool(due and end > due),
                    "paused": False, "due_at": due.isoformat() if (due and not met and not done) else None, "final": bool(done and not met)}
    out["done"] = done
    if not any(tg.get(k) for k in cfg.SLA_TARGETS):
        out["empty"] = True                 # «אין יעד»: nothing to measure — the tick leaves it alone
    return out


def paused_work_days(cal: dict, hours: str, start: datetime, held: list[tuple[datetime, Optional[datetime]]], until: datetime) -> int:
    """The working days (after the start day) touched by «ממתין לחלקים» stretches — each counted once."""
    days: set = set()
    first = start.astimezone(cfg.TZ).date()
    for a, b in held:
        d, last = a.astimezone(cfg.TZ).date(), min(b or until, until).astimezone(cfg.TZ).date()
        for _ in range(MAX_DAYS):
            if d > last:
                break
            if d > first and is_work_day(cal, hours, d):
                days.add(d)
            d += timedelta(days=1)
    return len(days)


async def lab_held(db: AsyncSession, ticket_ids: list[int]) -> dict:
    """ticket_id → [(from, to|None)] of «ממתין לחלקים», rebuilt from the lab's step events (`routes.lab_step`)."""
    waiting = cfg.LAB_STEPS["waiting_parts"]
    out: dict = {}
    for e in (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id.in_(ticket_ids), SvcEvent.kind == "lab_step").order_by(SvcEvent.at))).scalars():
        lst = out.setdefault(e.ticket_id, [])
        data = e.data or {}
        held = data.get("step") == "waiting_parts" or data.get("after") in (waiting, cfg.LAB_WAITING_OLD)   # the key since 2026-11-25
        if lst and lst[-1][1] is None and not held:
            lst[-1] = (lst[-1][0], e.at)
        if held and not (lst and lst[-1][1] is None):
            lst.append((e.at, None))
    return out


async def _visit_lab(db: AsyncSession, ticket_ids: list[int]) -> tuple[dict, dict]:
    visits: dict = {}
    for v in (await db.execute(select(SvcVisit).where(SvcVisit.ticket_id.in_(ticket_ids), SvcVisit.status != "cancelled").order_by(SvcVisit.created_at))).scalars():
        st, met = visits.get(v.ticket_id, (None, None))
        visits[v.ticket_id] = (st or v.created_at, min(x for x in (met, v.arrived_at) if x) if (met or v.arrived_at) else None)
    labs: dict = {}
    for j in (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id.in_(ticket_ids)).order_by(SvcLabJob.received_at))).scalars():
        ready = (j.step_since if j.step == "ready" else (j.returned_at or j.step_since) if j.step in ("returned", "out") else None)
        st, met = labs.get(j.ticket_id, (None, None))
        labs[j.ticket_id] = (st or j.received_at, min(x for x in (met, ready) if x) if (met or ready) else None)
    held = await lab_held(db, list(labs)) if labs else {}
    labs = {k: (*v, held.get(k, [])) for k, v in labs.items()}
    return visits, labs


def _due_of(status: dict) -> Optional[datetime]:
    dues = [datetime.fromisoformat(v["due_at"]) for k, v in status.items() if isinstance(v, dict) and v.get("due_at")]
    return min(dues) if dues else None


async def _vip_companies(db: AsyncSession, day: date) -> set:
    rows = (await db.execute(select(SvcAgreement.company_id).where(SvcAgreement.vip.is_(True), SvcAgreement.valid_from <= day,
                                                                    or_(SvcAgreement.valid_to.is_(None), SvcAgreement.valid_to >= day)))).scalars()
    return set(rows)


async def evaluate(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list[int]] = None) -> dict:
    """The tick: VIP from agreements, terms for new open tickets, pauses, statuses, marks. Records only.
    `only` (tests): these ticket ids and nothing else — a test must never stamp the server's real tickets."""
    from app.models.service_calls import SvcPlan
    now = now or _now()
    srow = await db.get(SvcSettings, 1)
    if srow is None:
        return {"snap": 0, "eval": 0, "marks": 0}
    sla_cfg, cal, rules = cfg.normalize_sla(srow.sla), cfg.normalize_calendar(srow.calendar), cfg.normalize_rules(srow.rules)
    today = now.astimezone(cfg.TZ).date()
    open_q = and_(SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(DONE))
    scope = SvcTicket.id.in_(only) if only is not None else True
    # VIP of the whole company (agreement switch, §5.3) — only a mark, with its source
    vipc = await _vip_companies(db, today)
    if vipc:
        for t in (await db.execute(select(SvcTicket).where(scope, open_q, SvcTicket.vip.is_(False), SvcTicket.company_id.in_(vipc)))).scalars():
            t.vip, t.vip_source = True, "company"
            db.add(SvcEvent(ticket_id=t.id, kind="vip_company", source="system", at=now, data={}))
    # the terms, once, for open tickets that have none
    plans = {p.id: p.name for p in (await db.execute(select(SvcPlan))).scalars()}
    n_snap = 0
    for t in (await db.execute(select(SvcTicket).where(scope, open_q, SvcTicket.sla.is_(None)).limit(500))).scalars().all():
        day = (t.started_at or now).astimezone(cfg.TZ).date()
        ag = await agreement_for(db, t.company_id, day)
        t.sla = snapshot_of(t, sla_cfg, ag, plans.get(ag.plan_id) if ag else None, now)
        n_snap += 1
    await db.flush()
    # pauses, then the status of every ticket still measured
    flag = lambda k: func.coalesce(SvcTicket.sla_status[k].astext, "false")          # noqa: E731
    rows = (await db.execute(select(SvcTicket).where(scope, SvcTicket.sla.isnot(None), or_(
        SvcTicket.sla_status.is_(None),
        and_(flag("empty") != "true", or_(flag("done") != "true", open_q)))))).scalars().all()      # a reopened ticket is measured again
    if not rows:
        await db.commit()
        return {"snap": n_snap, "eval": 0, "marks": 0}
    ids = [t.id for t in rows]
    open_p = {p.ticket_id: p for p in (await db.execute(select(SvcSlaPause).where(SvcSlaPause.ticket_id.in_(ids), SvcSlaPause.ended_at.is_(None)))).scalars()}
    for t in rows:
        await sync_pauses(db, t, open_p.get(t.id), now)
    await db.flush()
    pauses: dict = {}
    for p in (await db.execute(select(SvcSlaPause).where(SvcSlaPause.ticket_id.in_(ids)))).scalars():
        pauses.setdefault(p.ticket_id, []).append(p)
    visits, labs = await _visit_lab(db, ids)
    n_marks = 0
    for t in rows:
        if t.first_response_at is None:
            t.first_response_at = await first_response(db, t, sla_cfg["response_formula"], rules["unassigned_logins"])
        status = compute(t, cal, pauses.get(t.id, []), visits.get(t.id, (None, None)), labs.get(t.id, (None, None, [])), now)
        prev = t.sla_status or {}
        warn = sla_cfg["vip_warn_pct"] if t.vip else sla_cfg["warn_pct"]
        for key, st in status.items():
            if not isinstance(st, dict) or st is prev.get(key):
                continue
            for pct in [*warn, 100]:
                if st["pct"] < pct or (pct < 100 and st.get("met_at")):
                    continue
                data = {"state": t.state, "state_label": cfg.STATES.get(t.state), "wait_reason": t.wait_reason, "owner_id": str(t.owner_id) if t.owner_id else None,
                        "target": st["target"], "unit": st["unit"], "level": (t.sla or {}).get("level")}
                res = await db.execute(pg_insert(SvcSlaMark).values(ticket_id=t.id, target=key, pct=pct, at=now, data=data)
                                       .on_conflict_do_nothing(constraint="uq_svc_sla_mark").returning(SvcSlaMark.id))
                if res.scalar() is not None:
                    n_marks += 1
                    if pct == 100:
                        db.add(SvcEvent(ticket_id=t.id, kind="sla_breach", source="system", at=now,
                                        data={"target": key, "label": cfg.SLA_TARGETS[key], **data}))
        t.sla_status = status
        t.sla_due_at = _due_of(status)
    await db.commit()
    return {"snap": n_snap, "eval": len(rows), "marks": n_marks}


async def explain(db: AsyncSession, mark: SvcSlaMark, t: SvcTicket, user, text: str) -> SvcSlaMark:
    from app.services.service_calls.actions import ActionError
    text = (text or "").strip()
    if mark.pct != 100:
        raise ActionError(422, "מסבירים רק חריגה (100%)")
    if not text:
        raise ActionError(422, "כותבים את ההסבר")
    mark.explanation, mark.explained_by, mark.explained_at = text[:2000], user.username, _now()
    db.add(SvcEvent(ticket_id=t.id, kind="sla_explained", source="portal", user_id=user.id, at=_now(),
                    data={"target": mark.target, "label": cfg.SLA_TARGETS.get(mark.target), "text": text[:300]}))
    await db.commit()
    return mark


async def card(db: AsyncSession, t: SvcTicket) -> Optional[dict]:
    if not t.sla:
        return None
    marks = (await db.execute(select(SvcSlaMark).where(SvcSlaMark.ticket_id == t.id).order_by(SvcSlaMark.at, SvcSlaMark.pct))).scalars().all()
    snap = t.sla
    return {"snapshot": {**snap, "level_label": cfg.SLA_LEVELS.get(snap.get("level"), snap.get("level")),
                         "stop_labels": [cfg.SLA_STOPS.get(s, s) for s in snap.get("stops") or []], "hours_label": cfg.SLA_HOURS.get(snap.get("hours"))},
            "status": t.sla_status or {}, "labels": cfg.SLA_TARGETS,
            "breaches": [{"id": m.id, "target": m.target, "label": cfg.SLA_TARGETS.get(m.target), "at": m.at.isoformat(), "data": m.data or {},
                          "explanation": m.explanation, "explained_by": m.explained_by,
                          "explained_at": m.explained_at.isoformat() if m.explained_at else None} for m in marks if m.pct == 100]}


def brief(status: Optional[dict]) -> Optional[dict]:
    """The queue's chip: the worst open target (pct), any breach, the nearest due, «paused»."""
    if not status or status.get("empty"):
        return None
    rows = [v for v in status.values() if isinstance(v, dict)]
    if not rows:
        return None
    open_rows = [v for v in rows if not v.get("met_at") and not v.get("final")]
    dues = [v["due_at"] for v in open_rows if v.get("due_at")]
    return {"pct": max((v["pct"] for v in open_rows), default=None), "breached": any(v.get("breached") for v in rows),
            "open_breach": any(v.get("breached") for v in open_rows), "due_at": min(dues) if dues else None,
            "paused": any(v.get("paused") for v in open_rows), "done": bool(status.get("done"))}


def queue_cond(kind: str, risk_pct: int = 80):
    """«חריגה מ-SLA»: an open target past 100 %; «בסיכון SLA»: an open target past `risk_pct` and not yet breached."""
    if kind == "breached":
        path = '$.* ? (@.breached == true && @.met_at == null && @.final == false)'
    else:
        path = f'$.* ? (@.breached == false && @.met_at == null && @.final == false && @.pct >= {int(risk_pct)})'
    return SvcTicket.sla_status.op("@?")(func.cast(path, JSONPATH))


async def reapply_empty(db: AsyncSession, only: Optional[list[int]] = None) -> int:
    """«החלת היעדים על קריאות פתוחות בלי יעד»: open tickets whose terms had no target at all get their terms again on the next
    tick (from the agreement / policy of today's settings). A ticket that has a target is never touched."""
    from sqlalchemy import null, update
    conds = [SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(DONE), SvcTicket.sla.isnot(None),
             func.coalesce(SvcTicket.sla_status["empty"].astext, "false") == "true"]
    if only is not None:
        conds.append(SvcTicket.id.in_(only))
    res = await db.execute(update(SvcTicket).where(*conds).values(sla=null(), sla_status=null(), sla_due_at=None).execution_options(synchronize_session=False))
    await db.commit()
    return res.rowcount or 0
