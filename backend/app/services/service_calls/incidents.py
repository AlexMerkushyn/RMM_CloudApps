"""
«תקלה כללית» (CONCEPT.md §17 stage 4, Т37; stage 4d): one problem (an outage, a provider) behind tickets of several customers.
* Only a manager (`manager.is_manager`: service_calls.assign or today's «מנהל תורן») opens one, adds / removes tickets, sends an
  update and closes it. A ticket is in at most one open incident.
* An update is ONE base text sent to EACH open ticket separately — a reply through the outbox (`actions.append_reply`, the one
  writer of replies), rendered with that ticket's own fields only ({customer}, {contact}, {docno}, {details}, {technician}).
  No customer sees another: the base text is refused when it names another customer of the incident (its company / Priority
  name), and the rendering never uses another ticket. A closed / inactive ticket is skipped with the reason.
* Closing the incident does not close the tickets (each owner closes his own). Internal notes of the incident never leave the portal.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcEvent, SvcIncident, SvcIncidentTicket, SvcIncidentUpdate, SvcTicket
from app.models.user import User
from app.services.service_calls import actions, manager, work
from app.services.service_calls.actions import CLOSED, ActionError

PREVIEW = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def must_manage(db: AsyncSession, user: User) -> None:
    if not await manager.is_manager(db, user):
        raise ActionError(403, "רק המנהל התורן (או מי שיש לו «שיבוץ וניהול») מנהל תקלה כללית")


async def tickets_of(db: AsyncSession, inc: SvcIncident) -> list[SvcTicket]:
    return (await db.execute(select(SvcTicket).join(SvcIncidentTicket, SvcIncidentTicket.ticket_id == SvcTicket.id)
                             .where(SvcIncidentTicket.incident_id == inc.id).order_by(SvcTicket.docno))).scalars().all()


async def open_of_ticket(db: AsyncSession, ticket_id: int) -> Optional[SvcIncident]:
    return (await db.execute(select(SvcIncident).join(SvcIncidentTicket, SvcIncidentTicket.incident_id == SvcIncident.id)
                             .where(SvcIncidentTicket.ticket_id == ticket_id, SvcIncident.state == "open"))).scalars().first()


async def add_tickets(db: AsyncSession, inc: SvcIncident, user: User, docnos: list[str]) -> dict:
    if inc.state != "open":
        raise ActionError(409, "התקלה סגורה")
    added, skipped = [], []
    for d in dict.fromkeys(x.strip().upper()[:16] for x in docnos if x and x.strip()):
        t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == d))).scalars().first()
        if t is None:
            skipped.append({"docno": d, "why": "לא נמצאה"})
            continue
        other = await open_of_ticket(db, t.id)
        if other is not None:
            skipped.append({"docno": d, "why": "כבר בתקלה זו" if other.id == inc.id else f"כבר בתקלה «{other.title}»"})
            continue
        db.add(SvcIncidentTicket(incident_id=inc.id, ticket_id=t.id, added_by=user.id))
        db.add(SvcEvent(ticket_id=t.id, kind="incident_added", source="portal", user_id=user.id, at=_now(), data={"title": inc.title}))
        added.append(d)
    await db.commit()
    return {"added": added, "skipped": skipped}


async def create(db: AsyncSession, user: User, title: str, notes: str, docnos: list[str]) -> tuple[SvcIncident, dict]:
    await must_manage(db, user)
    if not (title or "").strip():
        raise ActionError(422, "כותרת — חובה")
    inc = SvcIncident(title=title.strip()[:200], notes=(notes or "").strip()[:4000] or None, created_by=user.id)
    db.add(inc)
    await db.flush()
    res = await add_tickets(db, inc, user, docnos or [])
    return inc, res


async def remove_ticket(db: AsyncSession, inc: SvcIncident, user: User, t: SvcTicket) -> None:
    row = await db.get(SvcIncidentTicket, (inc.id, t.id))
    if row is None:
        raise ActionError(404, "הקריאה לא בתקלה הזאת")
    await db.delete(row)
    db.add(SvcEvent(ticket_id=t.id, kind="incident_removed", source="portal", user_id=user.id, at=_now(), data={"title": inc.title}))
    await db.commit()


async def _names(db: AsyncSession, tickets: list[SvcTicket]) -> dict[int, set[str]]:
    """Per ticket: the names its customer is known by (portal company, Priority name / number) — to find a leak in a base text."""
    cos = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_({t.company_id for t in tickets if t.company_id})))).scalars()} if tickets else {}
    return {t.id: {n.strip() for n in (cos.get(t.company_id), t.cust_des, t.custname) if n and len(n.strip()) >= 3} for t in tickets}


async def post_update(db: AsyncSession, inc: SvcIncident, user: User, text: str, dry_run: bool) -> dict:
    """One base text → a reply to each open ticket, rendered with its own fields. dry_run: what would go (nothing is sent)."""
    if inc.state != "open":
        raise ActionError(409, "התקלה סגורה")
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "כותבים את העדכון")
    work.check_template("עדכון", text)
    tickets = await tickets_of(db, inc)
    if not tickets:
        raise ActionError(409, "אין קריאות בתקלה")
    low = text.lower()
    names = await _names(db, tickets)
    for t in tickets:
        for n in names[t.id]:
            if n.lower() in low:
                raise ActionError(422, f"העדכון מזכיר לקוח («{n}») — כל לקוח רואה את העדכון; משתמשים ב-{{customer}} במקום שם")
    cos = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_({t.company_id for t in tickets if t.company_id})))).scalars()}
    plan, skipped = [], []
    for t in tickets:
        if t.state in CLOSED or not t.prio_active:
            skipped.append({"docno": t.docno, "why": "הקריאה סגורה"})
            continue
        plan.append((t, work.render(text, t, cos.get(t.company_id), user)))
    if dry_run:
        return {"dry_run": True, "send": len(plan), "skipped": skipped,
                "preview": [{"docno": t.docno, "text": body} for t, body in plan[:PREVIEW]]}
    sent = []
    for t, body in plan:
        msg = await actions.append_reply(db, t, user, body, event="incident_update", commit=False)
        sent.append(msg.outbox_id)
    db.add(SvcIncidentUpdate(incident_id=inc.id, text=text, sent=len(plan), skipped=skipped, by=user.username))
    await db.commit()
    return {"dry_run": False, "send": len(plan), "skipped": skipped, "outbox": [o for o in sent if o]}


async def close(db: AsyncSession, inc: SvcIncident, user: User) -> None:
    if inc.state != "open":
        raise ActionError(409, "התקלה כבר סגורה")
    inc.state, inc.closed_by, inc.closed_at = "closed", user.username, _now()
    await db.commit()


async def listing(db: AsyncSession, state: Optional[str] = None) -> list[dict]:
    q = select(SvcIncident, func.count(SvcIncidentTicket.ticket_id)).outerjoin(SvcIncidentTicket, SvcIncidentTicket.incident_id == SvcIncident.id).group_by(SvcIncident.id)
    if state:
        q = q.where(SvcIncident.state == state)
    rows = (await db.execute(q.order_by(SvcIncident.state.desc(), SvcIncident.created_at.desc()).limit(100))).all()
    return [{"id": i.id, "title": i.title, "state": i.state, "tickets": n, "created_at": i.created_at.isoformat(),
             "closed_at": i.closed_at.isoformat() if i.closed_at else None} for i, n in rows]


async def detail(db: AsyncSession, inc: SvcIncident) -> dict:
    tickets = await tickets_of(db, inc)
    ups = (await db.execute(select(SvcIncidentUpdate).where(SvcIncidentUpdate.incident_id == inc.id).order_by(SvcIncidentUpdate.at.desc()))).scalars().all()
    from app.services.service_calls import settings as cfg
    return {"id": inc.id, "title": inc.title, "notes": inc.notes, "state": inc.state, "created_at": inc.created_at.isoformat(),
            "closed_at": inc.closed_at.isoformat() if inc.closed_at else None, "closed_by": inc.closed_by,
            "tickets": [{"docno": t.docno, "company": t.cust_des, "details": t.details, "state": t.state, "state_label": cfg.STATES.get(t.state, t.state),
                         "open": t.state not in CLOSED and t.prio_active} for t in tickets],
            "updates": [{"id": u.id, "text": u.text, "sent": u.sent, "skipped": u.skipped, "by": u.by, "at": u.at.isoformat()} for u in ups]}


async def card(db: AsyncSession, t: SvcTicket) -> Optional[dict]:
    inc = await open_of_ticket(db, t.id)
    if inc is None:
        return None
    ups = (await db.execute(select(SvcIncidentUpdate).where(SvcIncidentUpdate.incident_id == inc.id).order_by(SvcIncidentUpdate.at.desc()).limit(5))).scalars().all()
    n = (await db.execute(select(func.count()).select_from(SvcIncidentTicket).where(SvcIncidentTicket.incident_id == inc.id))).scalar() or 0
    return {"id": inc.id, "title": inc.title, "tickets": n, "updates": [{"text": u.text, "at": u.at.isoformat(), "by": u.by} for u in ups]}
