"""
The special routes of a ticket (CONCEPT.md §6, stage 2a) — states that Priority does not have, so by default nothing is
written there (rules.write_call_type onsite / quote / lab = ""; owner: nothing changes in Priority when a device enters the lab):

* «הגעה ללקוח» — svc_visits: the ticket waits in the pool, a trip is planned (date, technician, order: the ticket goes to that
  technician, their Priority login through the outbox), the technician arrives / leaves (timer «באתר») and records the outcome;
  visits of a past day still «planned» go back to the pool by themselves (`return_stale_visits`, from the sync tick).
* «הצעת מחיר» — svc_quotes: prepare → sent (the Priority number; made in Priority and e-mailed as a PDF — owner) →
  approved / declined / expired; the answer brings the ticket back to its owner (to the lab when a device is there).
* «מעבדה» — svc_lab_jobs + svc_assets: received → diagnosis → waiting for parts → repair → ready → returned; «נסגרה» only after
  «הוחזר ללקוח». No device password is ever stored (owner).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcAsset, SvcEvent, SvcLabJob, SvcQuote, SvcTicket, SvcVisit
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError, _bump, _enqueue, login_of

EVENT_TEXT = {
    "onsite": "נדרשת הגעה ללקוח",
    "visit_planned": "תוכננה יציאה",
    "visit_arrived": "הטכנאי הגיע ללקוח",
    "visit_left": "הטכנאי יצא מהלקוח",
    "visit_outcome": "סיכום הביקור",
    "visit_back": "הביקור לא בוצע — חזר לרשימת היציאות",
    "quote": "נדרשת הצעת מחיר",
    "quote_step": "הצעת המחיר עודכנה",
    "lab": "התקבל למעבדה",
    "lab_step": "המעבדה: שלב חדש",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _event(db: AsyncSession, t: SvcTicket, user: Optional[User], kind: str, data: dict) -> None:
    db.add(SvcEvent(ticket_id=t.id, kind=kind, source="portal" if user else "system", user_id=user.id if user else None, data=data, at=_now()))


def _s(v, n: int) -> Optional[str]:
    v = (str(v).strip() if v is not None else "")
    return v[:n] or None


async def _enter(db: AsyncSession, t: SvcTicket, user: User, version: int, state: str, rules: dict) -> None:
    if t.owner_id != user.id:
        raise ActionError(409, "קודם לוקחים את הקריאה («קח אליי»)")
    if t.state not in cfg.ROUTE_FROM or not t.prio_active:
        raise ActionError(422, f"אי אפשר לעבור מ«{cfg.STATES.get(t.state, t.state)}» ל«{cfg.STATES[state]}»")
    await _bump(db, t, version, state=state, state_since=_now(), wait_reason=None, follow_up_at=None, last_tech_at=_now())
    await db.refresh(t)
    from app.services.service_calls import timer
    await timer.stop_on_ticket(db, t, user)
    await _enqueue(db, t, user, cfg.call_type_for(rules, state), None)


# ---------------------------------------------------------------- «הגעה ללקוח»

async def default_address(db: AsyncSession, company_id) -> Optional[str]:
    """The address on the company's «דף הבית» (a field whose label says «כתובת»)."""
    if not company_id:
        return None
    from app.models.company import Company
    from app.services import portfolio_home as ph
    c = await db.get(Company, company_id)
    if not c:
        return None
    for s in ph.normalize(c.portfolio_data)["sections"]:
        if s["kind"] != "fields":
            continue
        for f in s["fields"]:
            if "כתובת" in (f.get("label") or "") and (f.get("value") or "").strip() and "@" not in f["value"]:
                return f["value"].strip()[:300]
    return None


async def to_onsite(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict, f: dict) -> SvcVisit:
    address = _s(f.get("address"), 300) or await default_address(db, t.company_id)
    if not address:
        raise ActionError(422, "חסרה כתובת")
    if not _s(f.get("what"), 2000):
        raise ActionError(422, "מה צריך לעשות במקום?")
    await _enter(db, t, user, version, "onsite", rules)
    v = SvcVisit(ticket_id=t.id, status="pool", address=address, what=_s(f.get("what"), 2000), bring=_s(f.get("bring"), 2000),
                 duration_min=int(f["duration_min"]) if str(f.get("duration_min") or "").isdigit() else None,
                 window=_s(f.get("window"), 200), due_date=f.get("due_date"), created_by=user.id)
    db.add(v)
    _event(db, t, user, "onsite", {"address": address})
    await db.commit()
    return v


async def plan_trip(db: AsyncSession, planner: User, day: date, tech: User, visit_ids: list[int]) -> int:
    """The chosen visits go to `tech` on `day` in this order; their tickets become theirs (Priority: their login)."""
    if not visit_ids:
        raise ActionError(422, "לא נבחרו ביקורים")
    visits = {v.id: v for v in (await db.execute(select(SvcVisit).where(SvcVisit.id.in_(visit_ids)))).scalars().all()}
    login = await login_of(db, tech.id)
    for n, vid in enumerate(visit_ids, start=1):
        v = visits.get(vid)
        if v is None or v.status not in ("pool", "planned"):
            raise ActionError(409, "אחד הביקורים כבר לא ברשימה — רעננו")
        v.status, v.trip_date, v.technician_id, v.order_no = "planned", day, tech.id, n
        t = await db.get(SvcTicket, v.ticket_id)
        if t.owner_id != tech.id:
            await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(owner_id=tech.id, version=SvcTicket.version + 1))
            await db.refresh(t)
        await _enqueue(db, t, planner, None, login)
        _event(db, t, planner, "visit_planned", {"date": day.isoformat(), "technician": tech.username, "order": n})
    await db.commit()
    return len(visit_ids)


async def _visit(db: AsyncSession, vid: int, user: User) -> tuple[SvcVisit, SvcTicket]:
    v = await db.get(SvcVisit, vid)
    if not v:
        raise ActionError(404, "הביקור לא נמצא")
    t = await db.get(SvcTicket, v.ticket_id)
    if user.id not in (v.technician_id, t.owner_id):
        raise ActionError(403, "רק הטכנאי של היציאה")
    return v, t


async def arrive(db: AsyncSession, vid: int, user: User) -> SvcVisit:
    from app.services.service_calls import timer
    v, t = await _visit(db, vid, user)
    if v.status != "planned":
        raise ActionError(409, "הביקור לא מתוכנן")
    v.arrived_at = _now()
    await timer.start(db, t, user, switch=True, kind="onsite", commit=False)
    from app.services.service_calls import presence
    await presence.at_customer(db, user)          # «אצל לקוח» (stage 2d); back to «זמין למענה» only by the person
    _event(db, t, user, "visit_arrived", {})
    await db.commit()
    return v


async def leave(db: AsyncSession, vid: int, user: User) -> SvcVisit:
    from app.services.service_calls import timer
    v, t = await _visit(db, vid, user)
    v.left_at = _now()
    await timer.stop(db, user, commit=False, only_ticket=t.id, kind="onsite")
    _event(db, t, user, "visit_left", {})
    await db.commit()
    return v


async def outcome(db: AsyncSession, vid: int, user: User, what: str, note: str, rules: dict) -> SvcVisit:
    from app.services.service_calls import timer
    if what not in cfg.VISIT_OUTCOMES:
        raise ActionError(422, "בוחרים סיכום לביקור")
    v, t = await _visit(db, vid, user)
    if v.status != "planned":
        raise ActionError(409, "הביקור לא מתוכנן")
    if what in ("not_done", "again") and not (note or "").strip():
        raise ActionError(422, "כותבים למה")
    if what == "solved":
        from app.services.service_calls.work import open_required
        req = await open_required(db, t.id)
        if req is not None:
            raise ActionError(422, f"יש משימת חובה פתוחה: «{req.title[:80]}»")
    await timer.stop(db, user, commit=False, only_ticket=t.id, kind="onsite")
    v.outcome, v.outcome_note = what, _s(note, 2000)
    _event(db, t, user, "visit_outcome", {"outcome": cfg.VISIT_OUTCOMES[what], **({"note": note.strip()[:300]} if (note or "").strip() else {})})
    if what == "not_done":
        v.status, v.trip_date, v.technician_id, v.order_no = "pool", None, None, None
        _event(db, t, user, "visit_back", {"note": note.strip()[:300]})
    else:
        v.status = "done"
    if what == "again":
        db.add(SvcVisit(ticket_id=t.id, status="pool", address=v.address, what=v.what, bring=v.bring, duration_min=v.duration_min,
                        window=v.window, due_date=v.due_date, created_by=user.id))
    elif what == "solved":
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="closed", state_since=_now(), close_code="solved",
                                                                               closed_at=_now(), last_tech_at=_now(), version=SvcTicket.version + 1))
        await db.refresh(t)
        await _enqueue(db, t, user, cfg.call_type_for(rules, "closed", close_code="solved"), None)
    elif what == "lab":
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="lab", state_since=_now(), version=SvcTicket.version + 1))
        db.add(SvcLabJob(ticket_id=t.id, how_arrived="נלקח בביקור", complaint=t.details, received_by=user.id, step="received", step_since=_now()))
        _event(db, t, user, "lab", {"how": "נלקח בביקור"})
    elif what == "quote":
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="quote", state_since=_now(), version=SvcTicket.version + 1))
        db.add(SvcQuote(ticket_id=t.id, step="prepare", description=_s(note, 2000), preparer_id=user.id, created_by=user.id))
        _event(db, t, user, "quote", {})
    await db.commit()
    return v


async def return_stale_visits(db: AsyncSession, today: date) -> int:
    """Visits of a past day still «planned» (nobody recorded an outcome) go back to the pool — first in the next plan."""
    rows = (await db.execute(select(SvcVisit).where(SvcVisit.status == "planned", SvcVisit.trip_date < today))).scalars().all()
    for v in rows:
        t = await db.get(SvcTicket, v.ticket_id)
        v.status, v.trip_date, v.technician_id, v.order_no = "pool", None, None, None
        v.outcome_note = "לא סוכם ביום היציאה"
        if t:
            _event(db, t, None, "visit_back", {"note": "לא סוכם ביום היציאה"})
    if rows:
        await db.commit()
    return len(rows)


# ---------------------------------------------------------------- «הצעת מחיר»

def _amount(v) -> Optional[Decimal]:
    if v in (None, ""):
        return None
    try:
        d = Decimal(str(v).replace(",", ""))
    except InvalidOperation:
        raise ActionError(422, "סכום לא תקין")
    if d < 0 or d > Decimal("100000000"):
        raise ActionError(422, "סכום לא תקין")
    return d.quantize(Decimal("0.01"))


async def to_quote(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict, f: dict) -> SvcQuote:
    if not _s(f.get("description"), 4000):
        raise ActionError(422, "מה מציעים?")
    amount = _amount(f.get("amount"))
    preparer = f.get("preparer_id") or user.id
    await _enter(db, t, user, version, "quote", rules)
    q = SvcQuote(ticket_id=t.id, step="prepare", description=_s(f.get("description"), 4000), amount=amount, preparer_id=preparer,
                 due_date=f.get("due_date"), created_by=user.id)
    db.add(q)
    _event(db, t, user, "quote", {})
    await db.commit()
    return q


QUOTE_NEXT = {"prepare": {"sent"}, "sent": {"approved", "declined", "expired"}, "expired": {"sent"}}


async def quote_step(db: AsyncSession, qid: int, user: User, step: str, f: dict) -> SvcQuote:
    q = await db.get(SvcQuote, qid)
    if not q:
        raise ActionError(404, "ההצעה לא נמצאה")
    if step not in QUOTE_NEXT.get(q.step, set()):
        raise ActionError(422, f"אי אפשר לעבור מ«{cfg.QUOTE_STEPS.get(q.step)}» ל«{cfg.QUOTE_STEPS.get(step, step)}»")
    t = await db.get(SvcTicket, q.ticket_id)
    if step == "sent":
        if not _s(f.get("prio_number"), 32):
            raise ActionError(422, "חסר מספר ההצעה ב-Priority")
        q.prio_number, q.valid_until, q.sent_at = _s(f.get("prio_number"), 32), f.get("valid_until"), _now()
    if step in ("approved", "declined"):
        q.answered_at, q.answer_by, q.answer_how = _now(), _s(f.get("answer_by"), 120), _s(f.get("answer_how"), 60)
        if step == "declined":
            if not _s(f.get("decline_reason"), 2000):
                raise ActionError(422, "למה נדחתה?")
            q.decline_reason = _s(f.get("decline_reason"), 2000)
    q.step = step
    _event(db, t, user, "quote_step", {"after": cfg.QUOTE_STEPS[step], **({"number": q.prio_number} if step == "sent" else {})})
    if step in ("approved", "declined") and t.state == "quote":
        # back to the owner: to the lab when the device is there, else «משויכת» — the owner chooses the next step
        in_lab = (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == t.id, SvcLabJob.step != "returned"))).scalars().first()
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="lab" if in_lab else "assigned", state_since=_now(),
                                                                               version=SvcTicket.version + 1))
    await db.commit()
    return q


# ---------------------------------------------------------------- «מעבדה»

async def to_lab(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict, f: dict) -> SvcLabJob:
    serial = _s(f.get("serial"), 80)
    asset = None
    if serial and t.company_id:
        asset = (await db.execute(select(SvcAsset).where(SvcAsset.company_id == t.company_id, SvcAsset.serial == serial))).scalars().first()
    if asset is None and (serial or _s(f.get("model"), 120) or _s(f.get("name"), 120)):
        asset = SvcAsset(company_id=t.company_id, kind=_s(f.get("kind"), 40), model=_s(f.get("model"), 120), serial=serial, name=_s(f.get("name"), 120))
        db.add(asset)
    await _enter(db, t, user, version, "lab", rules)
    if asset is not None:
        await db.flush()
    job = SvcLabJob(ticket_id=t.id, asset_id=asset.id if asset else None, step="received", received_items=_s(f.get("received_items"), 2000),
                    condition=_s(f.get("condition"), 2000), complaint=_s(f.get("complaint"), 2000) or t.details, how_arrived=_s(f.get("how_arrived"), 40),
                    received_by=user.id, step_since=_now())
    db.add(job)
    if asset is not None:                 # the device is tied to the ticket (stage 4b) — its history gathers by itself
        from app.models.service_calls import SvcTicketAsset
        if not (await db.execute(select(SvcTicketAsset.id).where(SvcTicketAsset.ticket_id == t.id, SvcTicketAsset.source == "portal",
                                                                SvcTicketAsset.key == str(asset.id)))).scalar():
            db.add(SvcTicketAsset(ticket_id=t.id, source="portal", key=str(asset.id), serial=asset.serial, user_id=user.id,
                                  label={"name": asset.name or asset.model or "—", "model": asset.model, "user": None, "os": asset.kind}))
    _event(db, t, user, "lab", {"device": " ".join(x for x in (asset.kind, asset.model, asset.serial) if x) if asset else None})
    await db.commit()
    return job


async def lab_step(db: AsyncSession, jid: int, user: User, step: str, f: dict) -> SvcLabJob:
    if step not in cfg.LAB_STEPS:
        raise ActionError(422, "שלב לא מוכר")
    j = await db.get(SvcLabJob, jid)
    if not j:
        raise ActionError(404, "העבודה לא נמצאה")
    if j.step == "returned":
        raise ActionError(409, "המכשיר כבר הוחזר ללקוח")
    t = await db.get(SvcTicket, j.ticket_id)
    if step == "waiting_parts":
        if not _s(f.get("part"), 2000):
            raise ActionError(422, "איזה חלק?")
        j.part, j.part_eta = _s(f.get("part"), 2000), f.get("part_eta")
    if step == "returned":
        if not _s(f.get("returned_to"), 120):
            raise ActionError(422, "למי הוחזר?")
        j.returned_to, j.return_how, j.returned_at = _s(f.get("returned_to"), 120), _s(f.get("return_how"), 40), _now()
    j.step, j.step_since = step, _now()
    _event(db, t, user, "lab_step", {"after": cfg.LAB_STEPS[step], **({"part": j.part} if step == "waiting_parts" else {})})
    await db.commit()
    return j


async def open_lab_job(db: AsyncSession, ticket_id: int) -> Optional[SvcLabJob]:
    return (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == ticket_id, SvcLabJob.step != "returned"))).scalars().first()


def today_il() -> date:
    return datetime.now(cfg.TZ).date()


def days_ago(n: int) -> datetime:
    return _now() - timedelta(days=n)
