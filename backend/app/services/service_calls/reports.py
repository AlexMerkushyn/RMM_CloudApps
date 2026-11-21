"""
Reports of «קריאות שירות» (CONCEPT.md §14, stage 3c) — computed only from our own copy (tickets, events, time, visits, quotes,
lab, transfers, SLA status), never from Priority. Every number has a definition here and a drill-down (`tickets`):

* received   — STARTDATE in the period;  closed — «נסגרה» / «סגורה סופית» whose closing moment (`closed_at`, else
  `state_since`) is in the period;  cancelled — «בוטלה» in the period (apart).
* backlog    — open now (active in Priority, not closed / cancelled), by age (< 1 d, 1–3, 3–7, > 7) and by state.
* first response / resolve — working minutes of the portal calendar (one yardstick for every ticket): from STARTDATE to the
  first response (`first_response_at`) / to closing; resolve takes the SLA clock (pauses out) when the ticket has one. Median, P90.
* SLA        — per target, tickets that started in the period and whose target ended: on time / late; open breaches apart.
* worked time — time entries that started in the period, by technician / kind / company (a segment counts on its start day).
* visits / quotes / lab / transfers — rows created in the period. Waiting by reason — the SLA pauses in the period.
Filters: the period (Israel's dates), company, technician (the owner; for time — who worked), VIP only.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import (SvcEvent, SvcLabJob, SvcQuote, SvcSettings, SvcSlaPause, SvcTicket, SvcTimeEntry, SvcTransfer,
                                      SvcVisit)
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import sla

DONE = ("closed", "final")
OPEN_EXCLUDE = ("closed", "final", "cancelled")
AGES = (("lt1", "פחות מיום", 0, 1), ("d1_3", "1–3 ימים", 1, 3), ("d3_7", "3–7 ימים", 3, 7), ("gt7", "יותר מ-7 ימים", 7, None))
MAX_DAYS = 366
DRILL_LIMIT = 500
METRICS = {"received": "נפתחו", "closed": "נסגרו", "cancelled": "בוטלו", "backlog_age": "פתוחות לפי גיל", "backlog_state": "פתוחות לפי מצב",
           "sla_met": "עמדו ביעד", "sla_late": "לא עמדו ביעד", "sla_open": "בחריגה עכשיו", "company": "לקוח", "technician": "אצל",
           "reopened": "נפתחו מחדש", "vip": "VIP"}


class ReportError(ValueError):
    pass


@dataclass
class Filters:
    date_from: date
    date_to: date
    company_id: Optional[UUID] = None
    owner_id: Optional[UUID] = None
    vip: bool = False

    @property
    def start(self) -> datetime:
        return cfg.day_start(self.date_from)

    @property
    def end(self) -> datetime:
        return cfg.day_start(self.date_to + timedelta(days=1))

    def ticket_conds(self) -> list:
        out = []
        if self.company_id:
            out.append(SvcTicket.company_id == self.company_id)
        if self.owner_id:
            out.append(SvcTicket.owner_id == self.owner_id)
        if self.vip:
            out.append(SvcTicket.vip.is_(True))
        return out


def make_filters(date_from: Optional[date], date_to: Optional[date], company_id=None, owner_id=None, vip: bool = False,
                 today: Optional[date] = None) -> Filters:
    today = today or datetime.now(cfg.TZ).date()
    date_to = date_to or today
    date_from = date_from or (date_to - timedelta(days=29))
    if date_from > date_to:
        raise ReportError("«מתאריך» אחרי «עד תאריך»")
    if (date_to - date_from).days >= MAX_DAYS:
        raise ReportError(f"תקופה עד {MAX_DAYS} ימים")
    return Filters(date_from, date_to, company_id, owner_id, bool(vip))


def closed_moment():
    return func.coalesce(SvcTicket.closed_at, SvcTicket.state_since)


def _stats(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "median": None, "p90": None}
    v = sorted(values)
    def pick(q: float) -> int:
        return int(round(v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]))
    return {"count": len(v), "median": pick(0.5), "p90": pick(0.9)}


def _local_day(d: datetime) -> str:
    return d.astimezone(cfg.TZ).date().isoformat()


async def summary(db: AsyncSession, f: Filters, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    srow = await db.get(SvcSettings, 1)
    cal = cfg.normalize_calendar(srow.calendar if srow else None)
    tc = f.ticket_conds()
    in_period = lambda col: and_(col >= f.start, col < f.end)          # noqa: E731
    received = (await db.execute(select(SvcTicket).where(*tc, in_period(SvcTicket.started_at)))).scalars().all()
    closed = (await db.execute(select(SvcTicket).where(*tc, SvcTicket.state.in_(DONE), in_period(closed_moment())))).scalars().all()
    cancelled = (await db.execute(select(func.count()).select_from(SvcTicket).where(*tc, SvcTicket.state == "cancelled",
                                                                                     in_period(SvcTicket.state_since)))).scalar() or 0
    days = [(f.date_from + timedelta(days=i)).isoformat() for i in range((f.date_to - f.date_from).days + 1)]
    by_day = {d: {"day": d, "received": 0, "closed": 0} for d in days}
    for t in received:
        k = _local_day(t.started_at)
        if k in by_day:
            by_day[k]["received"] += 1
    for t in closed:
        k = _local_day(t.closed_at or t.state_since)
        if k in by_day:
            by_day[k]["closed"] += 1
    # backlog now
    open_rows = (await db.execute(select(SvcTicket.state, SvcTicket.started_at).where(*tc, SvcTicket.prio_active.is_(True),
                                                                                       SvcTicket.state.not_in(OPEN_EXCLUDE)))).all()
    ages = {k: 0 for k, *_ in AGES}
    states: dict = {}
    for st, started in open_rows:
        days_old = (now - (started or now)).total_seconds() / 86400
        for k, _l, lo, hi in AGES:
            if days_old >= lo and (hi is None or days_old < hi):
                ages[k] += 1
                break
        states[st] = states.get(st, 0) + 1
    # response / resolve in working minutes
    resp = [sla.work_minutes(cal, "calendar", t.started_at, t.first_response_at) for t in received if t.started_at and t.first_response_at]
    resolve = []
    for t in closed:
        el = ((t.sla_status or {}).get("resolve") or {}).get("elapsed")
        if el is not None:
            resolve.append(float(el))
        elif t.started_at:
            resolve.append(sla.work_minutes(cal, "calendar", t.started_at, t.closed_at or t.state_since))
    # SLA of tickets that started in the period
    compliance = {k: {"label": v, "met": 0, "late": 0, "open_breach": 0} for k, v in cfg.SLA_TARGETS.items()}
    for t in received:
        for k, v in (t.sla_status or {}).items():
            if not isinstance(v, dict) or k not in compliance:
                continue
            if v.get("met_at") or v.get("final"):
                compliance[k]["late" if v.get("breached") else "met"] += 1
            elif v.get("breached"):
                compliance[k]["open_breach"] += 1
    # waiting by reason (SLA pauses in the period, real hours)
    waits: dict = {}
    for p in (await db.execute(select(SvcSlaPause).join(SvcTicket, SvcTicket.id == SvcSlaPause.ticket_id).where(
            *tc, SvcSlaPause.started_at < f.end, or_(SvcSlaPause.ended_at.is_(None), SvcSlaPause.ended_at > f.start)))).scalars():
        a, b = max(p.started_at, f.start), min(p.ended_at or now, f.end, now)
        if b > a:
            waits[p.reason] = waits.get(p.reason, 0) + int((b - a).total_seconds() // 60)
    # worked time
    tconds = [*([SvcTicket.company_id == f.company_id] if f.company_id else []), *([SvcTicket.vip.is_(True)] if f.vip else []),
              *([SvcTimeEntry.user_id == f.owner_id] if f.owner_id else []), in_period(SvcTimeEntry.started_at)]
    entries = (await db.execute(select(SvcTimeEntry, SvcTicket.company_id).join(SvcTicket, SvcTicket.id == SvcTimeEntry.ticket_id).where(*tconds))).all()
    by_user: dict = {}
    by_kind: dict = {}
    by_company_min: dict = {}
    for e, cid in entries:
        m = int(((e.ended_at or now) - e.started_at).total_seconds() // 60)
        by_user[e.user_id] = by_user.get(e.user_id, 0) + m
        by_kind[e.kind] = by_kind.get(e.kind, 0) + m
        by_company_min[cid] = by_company_min.get(cid, 0) + m
    users = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User))).scalars()}
    owners_open = dict((await db.execute(select(SvcTicket.owner_id, func.count()).where(
        *tc, SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(OPEN_EXCLUDE), SvcTicket.owner_id.isnot(None)).group_by(SvcTicket.owner_id))).all())
    owners_closed: dict = {}
    for t in closed:
        if t.owner_id:
            owners_closed[t.owner_id] = owners_closed.get(t.owner_id, 0) + 1
    tech_ids = set(by_user) | set(owners_open) | set(owners_closed)
    technicians = sorted(({"user_id": str(u), "name": users.get(u, "—"), "open": owners_open.get(u, 0), "closed": owners_closed.get(u, 0),
                           "worked_min": by_user.get(u, 0)} for u in tech_ids if u), key=lambda x: (-x["worked_min"], -x["open"], x["name"]))
    # customers
    by_company: dict = {}
    for t in received:
        by_company[t.company_id] = by_company.get(t.company_id, 0) + 1
    names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_([c for c in set(by_company) | set(by_company_min) if c])))).scalars()}
    companies = sorted(({"company_id": str(c) if c else None, "name": names.get(c, "לא מקושר"), "received": n, "worked_min": by_company_min.get(c, 0)}
                        for c, n in by_company.items()), key=lambda x: -x["received"])[:15]
    # routes and hand-overs (rows created in the period)
    def join_t(model):
        return select(model).join(SvcTicket, SvcTicket.id == model.ticket_id).where(*tc)
    visits = (await db.execute(join_t(SvcVisit).where(in_period(SvcVisit.created_at)))).scalars().all()
    arrive = [(v.arrived_at - v.created_at).total_seconds() / 86400 for v in visits if v.arrived_at]
    quotes = (await db.execute(join_t(SvcQuote).where(in_period(SvcQuote.created_at)))).scalars().all()
    labs = (await db.execute(join_t(SvcLabJob).where(in_period(SvcLabJob.received_at)))).scalars().all()
    lab_days = [((j.step_since if j.step == "ready" else j.returned_at) - j.received_at).total_seconds() / 86400
                for j in labs if (j.step == "ready" and j.step_since) or j.returned_at]
    trs = (await db.execute(join_t(SvcTransfer).where(in_period(SvcTransfer.created_at)))).scalars().all()
    accept_min = [(tr.decided_at - tr.created_at).total_seconds() / 60 for tr in trs if tr.state == "accepted" and tr.decided_at]
    reopened = (await db.execute(select(func.count()).select_from(SvcEvent).join(SvcTicket, SvcTicket.id == SvcEvent.ticket_id)
                                 .where(*tc, SvcEvent.kind == "reopened", in_period(SvcEvent.at)))).scalar() or 0
    last = (srow.last_sync or {}) if srow else {}
    partial = bool(srow is None or not srow.monitor_from or srow.monitor_from > f.date_from or last.get("ok") is False)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None          # noqa: E731
    return {
        "filters": {"date_from": f.date_from.isoformat(), "date_to": f.date_to.isoformat(), "company_id": str(f.company_id) if f.company_id else None,
                    "owner_id": str(f.owner_id) if f.owner_id else None, "vip": f.vip},
        "totals": {"received": len(received), "closed": len(closed), "cancelled": cancelled, "open_now": len(open_rows), "reopened": reopened,
                   "vip_received": sum(1 for t in received if t.vip)},
        "by_day": list(by_day.values()),
        "backlog": {"ages": [{"key": k, "label": lbl, "count": ages[k]} for k, lbl, *_ in AGES],
                    "states": [{"key": s, "label": cfg.STATES.get(s, s), "count": n} for s, n in sorted(states.items(), key=lambda x: -x[1])]},
        "response": _stats(resp), "resolve": _stats(resolve), "sla": compliance,
        "waits": [{"key": k, "label": cfg.SLA_STOPS.get(k, k), "minutes": m} for k, m in sorted(waits.items(), key=lambda x: -x[1])],
        "time": {"total_min": sum(by_user.values()),
                 "by_kind": [{"key": k, "label": cfg.WORK_KINDS.get(k, k), "minutes": m} for k, m in sorted(by_kind.items(), key=lambda x: -x[1])]},
        "technicians": technicians, "companies": companies,
        "visits": {"created": len(visits), "done": sum(1 for v in visits if v.status == "done"), "not_done": sum(1 for v in visits if v.outcome == "not_done"),
                   "waiting": sum(1 for v in visits if v.status == "pool"), "avg_days_to_arrive": avg(arrive)},
        "quotes": {"created": len(quotes), "by_step": {s: sum(1 for q in quotes if q.step == s) for s in cfg.QUOTE_STEPS},
                   "approved_amount": float(sum((q.amount or 0) for q in quotes if q.step == "approved")),
                   "declined_amount": float(sum((q.amount or 0) for q in quotes if q.step == "declined")), "step_labels": cfg.QUOTE_STEPS},
        "lab": {"received": len(labs), "returned": sum(1 for j in labs if j.step == "returned"), "in_lab": sum(1 for j in labs if j.step != "returned"),
                "avg_days_to_ready": avg(lab_days)},
        "transfers": {"created": len(trs), "accepted": sum(1 for t in trs if t.state == "accepted"), "declined": sum(1 for t in trs if t.state == "declined"),
                      "avg_min_to_accept": avg(accept_min)},
        "freshness": {"synced_at": last.get("at"), "sync_ok": last.get("ok"), "monitor_from": srow.monitor_from.isoformat() if srow and srow.monitor_from else None,
                      "partial": partial},
        "metrics": METRICS,
    }


async def tickets(db: AsyncSession, f: Filters, metric: str, key: Optional[str] = None, now: Optional[datetime] = None) -> list[SvcTicket]:
    """The tickets behind one number of `summary` (the same definition), at most DRILL_LIMIT."""
    now = now or datetime.now(timezone.utc)
    if metric not in METRICS:
        raise ReportError("מדד לא מוכר")
    tc = f.ticket_conds()
    period = lambda col: and_(col >= f.start, col < f.end)          # noqa: E731
    open_q = and_(SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(OPEN_EXCLUDE))
    q = select(SvcTicket).where(*tc)
    if metric in ("received", "sla_met", "sla_late", "sla_open", "company", "vip"):
        q = q.where(period(SvcTicket.started_at))
    if metric == "closed":
        q = q.where(SvcTicket.state.in_(DONE), period(closed_moment()))
    elif metric == "cancelled":
        q = q.where(SvcTicket.state == "cancelled", period(SvcTicket.state_since))
    elif metric == "backlog_age":
        age = next((a for a in AGES if a[0] == key), None)
        if age is None:
            raise ReportError("קבוצת גיל לא מוכרת")
        _k, _l, lo, hi = age
        q = q.where(open_q, SvcTicket.started_at <= now - timedelta(days=lo))
        if hi is not None:
            q = q.where(SvcTicket.started_at > now - timedelta(days=hi))
    elif metric == "backlog_state":
        if key not in cfg.STATES:
            raise ReportError("מצב לא מוכר")
        q = q.where(open_q, SvcTicket.state == key)
    elif metric == "technician":
        try:
            q = q.where(open_q, SvcTicket.owner_id == UUID(str(key)))
        except ValueError:
            raise ReportError("טכנאי לא תקין")
    elif metric == "company":
        if key in (None, "", "none"):
            q = q.where(SvcTicket.company_id.is_(None))
        else:
            try:
                q = q.where(SvcTicket.company_id == UUID(str(key)))
            except ValueError:
                raise ReportError("לקוח לא תקין")
    elif metric == "vip":
        q = q.where(SvcTicket.vip.is_(True))
    elif metric == "reopened":
        q = q.where(SvcTicket.id.in_(select(SvcEvent.ticket_id).where(SvcEvent.kind == "reopened", period(SvcEvent.at))))
    rows = (await db.execute(q.order_by(SvcTicket.started_at.desc().nullslast()).limit(DRILL_LIMIT * 3 if metric.startswith("sla_") else DRILL_LIMIT))).scalars().all()
    if metric.startswith("sla_"):
        if key not in cfg.SLA_TARGETS:
            raise ReportError("יעד לא מוכר")

        def keep(t: SvcTicket) -> bool:
            v = (t.sla_status or {}).get(key)
            if not isinstance(v, dict):
                return False
            ended = bool(v.get("met_at") or v.get("final"))
            return {"sla_met": ended and not v.get("breached"), "sla_late": ended and bool(v.get("breached")),
                    "sla_open": not ended and bool(v.get("breached"))}[metric]
        rows = [t for t in rows if keep(t)][:DRILL_LIMIT]
    return rows


async def time_rows(db: AsyncSession, f: Filters) -> list[tuple]:
    """Worked time of the period for the export: (entry, ticket, company name, user name)."""
    conds = [SvcTimeEntry.started_at >= f.start, SvcTimeEntry.started_at < f.end]
    if f.company_id:
        conds.append(SvcTicket.company_id == f.company_id)
    if f.owner_id:
        conds.append(SvcTimeEntry.user_id == f.owner_id)
    if f.vip:
        conds.append(SvcTicket.vip.is_(True))
    return (await db.execute(select(SvcTimeEntry, SvcTicket, Company.name, func.coalesce(User.full_name, User.username))
                             .join(SvcTicket, SvcTicket.id == SvcTimeEntry.ticket_id).outerjoin(Company, Company.id == SvcTicket.company_id)
                             .join(User, User.id == SvcTimeEntry.user_id).where(*conds).order_by(SvcTimeEntry.started_at))).all()
