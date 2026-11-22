"""
Automatic rules with a journal (CONCEPT.md §9, stage 2g). Run by Celery (`service_calls_tick`, every tick) over our copy only.
A rule ONLY records and notifies: one `svc_rule_hits` row per occurrence (`fp` — e.g. the moment the ticket stopped moving), an
event «כלל אוטומטי» in the ticket's timeline, and the bell (services/notifications.py). A rule never changes a ticket, never takes
or assigns it and never writes to Priority. Every rule and threshold is a setting (`settings.normalize_auto_rules`).
* unassigned_long — nobody took it for `unassigned_alert_min` (the last 30 days, like the bell);
* vip_untaken — a VIP nobody took for `vip_untaken_min`;
* follow_up_due — «ממתינה» and its follow-up time came;
* stale — «משויכת» / «בטיפול» with an owner and no movement (state change or a technician's action) for `stale_hours`, no timer running;
  for a VIP ticket «בלי מטפל» and «בלי תנועה» fire at `vip_factor_pct` % of the threshold (§5.3, default 50 %);
* pool_old — a trip waiting in «ממתינות להגעה» for `pool_days`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcRuleHit, SvcSettings, SvcTicket, SvcTimeEntry, SvcVisit
from app.services.service_calls import settings as cfg

FRESH_DAYS = 30
JOURNAL_LIMIT = 100


def moved_at():
    """The last movement of a ticket: its state changed, or a technician did something in the portal."""
    return func.greatest(func.coalesce(SvcTicket.state_since, SvcTicket.started_at), func.coalesce(SvcTicket.last_tech_at, SvcTicket.state_since, SvcTicket.started_at))


def stale_query(now: datetime, hours: int, vip_factor_pct: int = 100):
    """«בלי תנועה»: a VIP ticket at `vip_factor_pct` % of the hours (§5.3)."""
    running = select(SvcTimeEntry.ticket_id).where(SvcTimeEntry.ended_at.is_(None))
    old = or_(and_(SvcTicket.vip.is_(False), moved_at() <= now - timedelta(hours=hours)),
              and_(SvcTicket.vip.is_(True), moved_at() <= now - timedelta(hours=hours * vip_factor_pct / 100)))
    return (select(SvcTicket, moved_at()).where(SvcTicket.prio_active.is_(True), SvcTicket.owner_id.isnot(None),
                                                 SvcTicket.state.in_(("assigned", "in_progress")), old, SvcTicket.id.not_in(running)))


def unassigned_cond(now: datetime, minutes: int, vip_factor_pct: int = 100):
    """Started more than `minutes` ago — a VIP one at `vip_factor_pct` % of them (§5.3)."""
    return or_(and_(SvcTicket.vip.is_(False), SvcTicket.started_at <= now - timedelta(minutes=minutes)),
               and_(SvcTicket.vip.is_(True), SvcTicket.started_at <= now - timedelta(minutes=minutes * vip_factor_pct / 100)))


async def evaluate(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list[int]] = None) -> dict:
    """`only` (tests): these ticket ids and nothing else — a test must never record rule hits on the server's real tickets."""
    now = now or datetime.now(timezone.utc)
    srow = await db.get(SvcSettings, 1)
    if srow is None:
        return {"found": 0, "new": 0}
    ar = cfg.normalize_auto_rules(srow.auto_rules)
    act, fresh = SvcTicket.prio_active.is_(True), SvcTicket.started_at >= now - timedelta(days=FRESH_DAYS)
    unassigned = (act, fresh, SvcTicket.owner_id.is_(None), SvcTicket.state == "unassigned")
    found: list[tuple[str, SvcTicket, str, dict]] = []
    if ar["unassigned_long"]:
        mins = srow.unassigned_alert_min or 60
        for t in (await db.execute(select(SvcTicket).where(*unassigned, unassigned_cond(now, mins, ar["vip_factor_pct"])))).scalars():
            found.append(("unassigned_long", t, t.started_at.isoformat(), {"minutes": round(cfg.vip_threshold(mins, t.vip, ar))}))
    if ar["vip_untaken"]:
        mins = ar["vip_untaken_min"]
        for t in (await db.execute(select(SvcTicket).where(*unassigned, SvcTicket.vip.is_(True), SvcTicket.started_at <= now - timedelta(minutes=mins)))).scalars():
            found.append(("vip_untaken", t, t.started_at.isoformat(), {"minutes": mins}))
    if ar["follow_up_due"]:
        for t in (await db.execute(select(SvcTicket).where(act, SvcTicket.state == "waiting", SvcTicket.follow_up_at <= now))).scalars():
            found.append(("follow_up_due", t, t.follow_up_at.isoformat(), {}))
    if ar["stale"]:
        for t, at in (await db.execute(stale_query(now, ar["stale_hours"], ar["vip_factor_pct"]))).all():
            found.append(("stale", t, at.isoformat(), {"hours": round(cfg.vip_threshold(ar["stale_hours"], t.vip, ar), 1)}))
    if ar["pool_old"]:
        for v, t in (await db.execute(select(SvcVisit, SvcTicket).join(SvcTicket, SvcTicket.id == SvcVisit.ticket_id)
                                      .where(act, SvcVisit.status == "pool", SvcVisit.created_at <= now - timedelta(days=ar["pool_days"])))).all():
            found.append(("pool_old", t, f"visit:{v.id}", {"days": ar["pool_days"]}))
    new = 0
    if only is not None:
        found = [x for x in found if x[1].id in only]
    for rule, t, fp, data in found:
        res = await db.execute(pg_insert(SvcRuleHit).values(rule=rule, ticket_id=t.id, fp=fp[:64], at=now, data=data)
                               .on_conflict_do_nothing(constraint="uq_svc_rule_hit").returning(SvcRuleHit.id))
        if res.scalar() is not None:
            new += 1
            db.add(SvcEvent(ticket_id=t.id, kind="rule", source="system", at=now, data={"rule": rule, "reason": cfg.RULES_AUTO[rule], **data}))
    await db.commit()
    return {"found": len(found), "new": new}


async def journal(db: AsyncSession, limit: int = JOURNAL_LIMIT, rule: Optional[str] = None) -> list[dict]:
    q = select(SvcRuleHit, SvcTicket).join(SvcTicket, SvcTicket.id == SvcRuleHit.ticket_id)
    if rule:
        q = q.where(SvcRuleHit.rule == rule)
    rows = (await db.execute(q.order_by(SvcRuleHit.at.desc(), SvcRuleHit.id.desc()).limit(limit))).all()
    return [{"id": h.id, "rule": h.rule, "label": cfg.RULES_AUTO.get(h.rule, h.rule), "at": h.at.isoformat(), "docno": t.docno,
             "company": t.cust_des, "details": (t.details or "")[:80], "vip": t.vip, "data": h.data or {}} for h, t in rows]
