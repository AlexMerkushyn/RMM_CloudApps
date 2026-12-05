"""
The special routes of a ticket (CONCEPT.md §6, stage 2a) — states that Priority does not have, so by default nothing is
written there (rules.write_call_type onsite / quote / lab = ""; owner: nothing changes in Priority when a device enters the lab):

* «הגעה ללקוח» — svc_visits: the ticket waits in the pool, a trip is planned (date, technician, order: the ticket goes to that
  technician, their Priority login through the outbox), the technician arrives / leaves (timer «באתר») and records the outcome;
  visits of a past day still «planned» go back to the pool by themselves (`return_stale_visits`, from the sync tick).
* «הצעת מחיר» — svc_quotes: prepare → sent (the Priority number; made in Priority and e-mailed as a PDF — owner) →
  approved / declined / expired; the answer brings the ticket back to its owner (to the lab when a device is there).
* «מעבדה» — svc_lab_jobs + svc_assets: received → «הכנה / תיקון» (diagnosis) → optionally waiting for parts / a supplier or an
  external lab → ready → returned; «נסגרה» only after «הוחזר ללקוח». No device password is ever stored (owner).

Owner 2026-11-23:
* a route needs no owner — also a ticket of nobody («ממתינה להקצאה») goes on a route, and keeps its owner (or none); someone else's
  ticket — only its owner or the manager (`can_route`);
* a ticket is on ONE route at a time and moves from any to any: entering one ends what waits on the others (`end_routes`: an open
  visit «בוטלה», an open quote «בוטלה»; the lab job «יצא מהמעבדה» when the device goes out with a visit or back to the queue — to a
  quote it stays, the device waits for the answer); the boards show a record only while its ticket is in that state;
* «החזרה לתור» (`back_to_queue`) takes a ticket off its route: «משויכת» (its owner) or «ממתינה להקצאה»;
* what was typed is editable (`edit_visit` / `edit_quote` / `edit_lab`) while the record is open;
* an approved quote sends the ticket to the lab by itself (a lab job «לפי הצעת מחיר», `quote_id`), and its PDF is read from
  Priority (`prio_files.fetch_quote_pdfs`) when none was attached; the boards show the way a ticket went (`path_of`).

Owner 2026-11-24:
* «החזרה ללקוח» from the lab goes to «יציאות לשטח»: the visit takes the device back (`svc_visits.lab_job_id`, the job «יצא מהמעבדה»),
  waits for planning, and the technician closes the ticket when it is delivered («נמסר ללקוח», a summary he edits) — the job then
  «הוחזר ללקוח» (`deliver_device`); closing the ticket from its card does the same;
* from every stage to every stage: the boards move a ticket to the other routes or back to the queue, and who writes on the board
  the ticket is on may do it (`can_route`); a planned visit goes back to the waiting ones (`unplan`); a lab job moves to any step,
  a quote back to «להכנה».

Owner 2026-11-25:
* moving the quote here asks only «מה מציעים» (and «הערות») — it is a hand-over to who prepares quotes; the amount and «לשלוח עד»
  are filled on the quotes board (עריכה / «סימון כנשלחה»); «בתוקף עד» is a week from sending when nothing else is chosen;
* «נדחתה» keeps the declined quote (history) and opens a new one in «להכנה» on the same ticket — the customer may want something
  cheaper (`quote_step`); the ticket stays on «הצעות מחיר»;
* the lab's main step is «הכנה / תיקון»; whoever moves a device there takes the ticket — its owner, «בטיפול» in Priority (the call
  type and his login through the outbox), the portal state stays «מעבדה» (`lab_step`).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcAsset, SvcEvent, SvcLabJob, SvcQuote, SvcTicket, SvcVisit
from app.models.user import User
from app.services.service_calls import prio_files
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError, _bump, _enqueue, display_name, login_of

EVENT_TEXT = {
    "visit_unplanned": "התכנון בוטל — הביקור חזר לממתינות",
    "lab_delivered": "המכשיר נמסר ללקוח",
    "onsite": "נדרשת הגעה ללקוח",
    "visit_planned": "תוכננה יציאה",
    "trip_assigned": "שובצה לטכנאי היוצא",
    "visit_arrived": "הטכנאי הגיע ללקוח",
    "visit_left": "הטכנאי יצא מהלקוח",
    "visit_outcome": "סיכום הביקור",
    "visit_back": "הביקור לא בוצע — חזר לרשימת היציאות",
    "quote": "נדרשת הצעת מחיר",
    "quote_step": "הצעת המחיר עודכנה",
    "quote_again": "ההצעה נדחתה — הצעה חדשה ב«להכנה»",
    "lab": "התקבל למעבדה",
    "lab_step": "המעבדה: שלב חדש",
    "visit_cancelled": "היציאה בוטלה — הקריאה עברה למקום אחר",
    "quote_cancelled": "הצעת המחיר בוטלה — הקריאה עברה למקום אחר",
    "lab_out": "המכשיר יצא מהמעבדה",
    "route_back": "הוחזרה לתור הקריאות",
    "visit_edited": "פרטי היציאה עודכנו",
    "quote_edited": "פרטי הצעת המחיר עודכנו",
    "lab_edited": "פרטי המעבדה עודכנו",
}
ROUTE_STEP = {"onsite": "יציאות לשטח", "quote": "הצעות מחיר", "lab": "מעבדה"}
BOARD_PERM = {"onsite": "service_calls.field", "quote": "service_calls.quotes", "lab": "service_calls.lab"}
DELIVERY = "בביקור"                    # svc_lab_jobs.return_how of a device a technician takes back


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _event(db: AsyncSession, t: SvcTicket, user: Optional[User], kind: str, data: dict) -> None:
    db.add(SvcEvent(ticket_id=t.id, kind=kind, source="portal" if user else "system", user_id=user.id if user else None, data=data, at=_now()))


def _s(v, n: int) -> Optional[str]:
    v = (str(v).strip() if v is not None else "")
    return v[:n] or None


def need(label: str) -> ActionError:
    """A required field left empty — its label as the form shows it (owner 2026-11-23: no «Field required»)."""
    return ActionError(422, f"חסר שדה חובה: «{label}»")


def _minutes(v) -> Optional[int]:
    if v in (None, ""):
        return None
    if not str(v).strip().isdigit() or int(str(v).strip()) > 24 * 60:
        raise ActionError(422, "«משך משוער» — מספר דקות, עד 1440")
    return int(str(v).strip())


async def can_route(db: AsyncSession, t: SvcTicket, user: User) -> bool:
    """Who sends a ticket on a route: its owner, anybody while nobody has it (owner 2026-11-23), the manager — and who writes on the
    board the ticket is on now (owner 2026-11-24: from every stage to every stage)."""
    from app.dependencies import user_can
    if not user_can(user, "service_calls.work", "write"):
        return False
    if t.owner_id in (None, user.id):
        return True
    if t.state in BOARD_PERM and user_can(user, BOARD_PERM[t.state], "write"):
        return True
    from app.services.service_calls import manager
    return await manager.is_manager(db, user)


async def end_routes(db: AsyncSession, t: SvcTicket, user: Optional[User], keep: Optional[str], lab_out: bool) -> None:
    """One route at a time (owner 2026-11-23): what waits on the other boards ends. `lab_out`: the device leaves the lab (with a
    visit, or the ticket goes back to the queue); to a quote — it stays."""
    if keep != "onsite":
        for v in (await db.execute(select(SvcVisit).where(SvcVisit.ticket_id == t.id, SvcVisit.status.in_(cfg.VISIT_OPEN)))).scalars().all():
            v.status, v.order_no = "cancelled", None
            _event(db, t, user, "visit_cancelled", {})
    if keep != "quote":
        for q in (await db.execute(select(SvcQuote).where(SvcQuote.ticket_id == t.id, SvcQuote.step.in_(cfg.QUOTE_OPEN)))).scalars().all():
            q.step = "cancelled"
            _event(db, t, user, "quote_cancelled", {})
    if keep != "lab" and lab_out:
        for j in (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == t.id, SvcLabJob.step.not_in(cfg.LAB_DONE)))).scalars().all():
            j.step, j.step_since = "out", _now()
            _event(db, t, user, "lab_out", {"to": cfg.STATES.get(keep or "", "תור הקריאות")})


async def _enter(db: AsyncSession, t: SvcTicket, user: User, version: int, state: str, rules: dict) -> None:
    if t.state not in cfg.ROUTE_FROM or not t.prio_active:
        raise ActionError(422, f"אי אפשר לעבור מ«{cfg.STATES.get(t.state, t.state)}» ל«{cfg.STATES[state]}»")
    if t.state == state:
        raise ActionError(422, f"הקריאה כבר ב«{cfg.STATES[state]}»")
    if not await can_route(db, t, user):
        who = await db.get(User, t.owner_id) if t.owner_id else None
        raise ActionError(403, f"הקריאה אצל {display_name(who) if who else 'משתמש אחר'} — רק הוא או המנהל התורן מעבירים אותה")
    await _bump(db, t, version, state=state, state_since=_now(), wait_reason=None, follow_up_at=None, last_tech_at=_now())
    await db.refresh(t)
    await end_routes(db, t, user, state, lab_out=state == "onsite")
    from app.services.service_calls import timer
    await timer.stop_on_ticket(db, t, user)
    await _enqueue(db, t, user, cfg.call_type_for(rules, state), None)


async def back_to_queue(db: AsyncSession, t: SvcTicket, user: User, rules: dict) -> str:
    """«החזרה לתור» (owner 2026-11-23): off the route — «משויכת» to its owner, else «ממתינה להקצאה». The router checks the permission
    of the board. The device of a lab job «יצא מהמעבדה»."""
    if t.state not in cfg.ROUTES or not t.prio_active:
        raise ActionError(409, f"הקריאה כבר לא ביציאות, במעבדה או בהצעת מחיר — היא «{cfg.STATES.get(t.state, t.state)}»")
    before = t.state
    state = "assigned" if t.owner_id else "unassigned"
    await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state=state, state_since=_now(), wait_reason=None, follow_up_at=None,
                                                                           version=SvcTicket.version + 1, updated_at=_now()))
    await db.refresh(t)
    await end_routes(db, t, user, None, lab_out=True)
    if t.owner_id:
        from app.services.service_calls import timer
        owner = await db.get(User, t.owner_id)
        if owner:
            await timer.stop_on_ticket(db, t, owner)
    await _enqueue(db, t, user, cfg.call_type_for(rules, state), None)
    _event(db, t, user, "route_back", {"before": cfg.STATES.get(before), "after": cfg.STATES.get(state)})
    return state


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
        raise need("כתובת")
    if not _s(f.get("what"), 2000):
        raise need("מה לעשות במקום")
    minutes = _minutes(f.get("duration_min"))
    # from the lab — the device goes back to the customer with this visit (owner 2026-11-24: «החזרה ללקוח» → «יציאות לשטח»)
    job = await open_lab_job(db, t.id) if t.state == "lab" else None
    bring = _s(f.get("bring"), 2000)
    if job is not None and not bring:
        bring = await device_text(db, job)
    await _enter(db, t, user, version, "onsite", rules)
    v = SvcVisit(ticket_id=t.id, status="pool", address=address, what=_s(f.get("what"), 2000), bring=bring,
                 duration_min=minutes, window=_s(f.get("window"), 200), due_date=f.get("due_date"), notes=_s(f.get("notes"), 4000), created_by=user.id,
                 lab_job_id=job.id if job is not None else None)
    if job is not None:
        job.return_how = DELIVERY
    db.add(v)
    _event(db, t, user, "onsite", {"address": address, **({"device": "המכשיר חוזר ללקוח"} if job is not None else {})})
    await db.commit()
    return v


async def device_text(db: AsyncSession, job: SvcLabJob) -> Optional[str]:
    """What the technician takes back: the device and what came with it."""
    a = await db.get(SvcAsset, job.asset_id) if job.asset_id else None
    dev = " ".join(x for x in ((a.kind, a.model, a.serial) if a else ()) if x)
    parts = [f"המכשיר: {dev}" if dev else "המכשיר מהמעבדה", f"עם: {job.received_items}" if job.received_items else ""]
    return _s(" · ".join(p for p in parts if p), 2000)


async def deliver_device(db: AsyncSession, t: SvcTicket, v: SvcVisit, user: Optional[User]) -> None:
    """The device of a «החזרה ללקוח» visit reached the customer: its lab job «הוחזר ללקוח» (owner 2026-11-24)."""
    if not v.lab_job_id:
        return
    j = await db.get(SvcLabJob, v.lab_job_id)
    if j is None or j.step == "returned":
        return
    j.step, j.step_since, j.returned_at, j.return_how = "returned", _now(), _now(), DELIVERY
    j.returned_to = j.returned_to or _s(t.contact_name, 120) or _s(t.cust_des, 120)
    _event(db, t, user, "lab_delivered", {})


async def finish_visits(db: AsyncSession, t: SvcTicket, user: User) -> None:
    """The ticket is closed from its card while on «הגעה ללקוח»: a planned visit counts as done («נפתר במקום»), and a device on
    its way back counts as delivered (owner 2026-11-24). A visit still waiting — `end_routes` cancels it, its device is delivered."""
    for v in (await db.execute(select(SvcVisit).where(SvcVisit.ticket_id == t.id, SvcVisit.status.in_(cfg.VISIT_OPEN)))).scalars().all():
        if v.status == "planned":
            v.status, v.outcome = "done", "solved"
            v.outcome_note = v.outcome_note or "נסגרה מכרטיס הקריאה"
        await deliver_device(db, t, v, user)


async def unplan(db: AsyncSession, vid: int, user: User) -> SvcVisit:
    """A planned visit back to the waiting ones (owner 2026-11-24: every stage back to any stage). The ticket stays with its owner."""
    v = await db.get(SvcVisit, vid)
    if not v:
        raise ActionError(404, "הביקור לא נמצא")
    if v.status != "planned":
        raise ActionError(409, "הביקור לא מתוכנן")
    t = await db.get(SvcTicket, v.ticket_id)
    from app.services.service_calls import timer
    if v.technician_id and v.arrived_at and not v.left_at:
        tech = await db.get(User, v.technician_id)
        if tech:
            await timer.stop(db, tech, commit=False, only_ticket=t.id, kind="onsite")
    v.status, v.trip_date, v.technician_id, v.order_no, v.arrived_at, v.left_at = "pool", None, None, None, None, None
    _event(db, t, user, "visit_unplanned", {})
    await db.commit()
    return v


async def _give(db: AsyncSession, t: SvcTicket, to: User, why: str, timer_note: str):
    """The ticket becomes `to`'s (not committed): a hand-over waiting on it is cancelled, the former owner's timer on it stops.
    Returns the former owner (None — nobody had it), or False when it was already `to`'s."""
    if t.owner_id == to.id:
        return False
    from app.services.service_calls import timer
    from app.services.service_calls.transfers import cancel_open
    before = await db.get(User, t.owner_id) if t.owner_id else None
    await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(owner_id=to.id, version=SvcTicket.version + 1, updated_at=_now()))
    await db.refresh(t)
    await cancel_open(db, t.id, why)
    if before is not None:
        await timer.stop(db, before, commit=False, only_ticket=t.id, note=timer_note)
    return before


async def plan_trip(db: AsyncSession, planner: User, day: date, tech: User, visit_ids: list[int]) -> int:
    """The chosen visits go to `tech` on `day` in this order; their tickets become theirs (Priority: their login).
    Owner 2026-11-24: choosing who goes out IS «משויכת» to him — the same as the manager's «שיבוץ ל…» (`manager.assign`): a hand-over
    waiting on the ticket is cancelled, the former owner's timer stops, the timeline says «שובצה לטכנאי היוצא» and the technician gets
    the pop-up «שובצה אליך קריאה» (`manager.ASSIGN_EVENTS`; it counts as taken for the SLA). The ticket stays on «יציאות לשטח»."""
    if not visit_ids:
        raise ActionError(422, "לא נבחרו ביקורים")
    visits = {v.id: v for v in (await db.execute(select(SvcVisit).where(SvcVisit.id.in_(visit_ids)))).scalars().all()}
    login = await login_of(db, tech.id)
    # the order goes on after what this technician already has that day (owner 2026-11-24, «Service Calls Boards»: the new ones are added
    # at the end of his lane) — the chosen visits themselves do not count
    base = (await db.execute(select(func.max(SvcVisit.order_no)).where(SvcVisit.technician_id == tech.id, SvcVisit.trip_date == day,
                                                                       SvcVisit.status.in_(("planned", "done")), SvcVisit.id.not_in(visit_ids)))).scalar() or 0
    for n, vid in enumerate(visit_ids, start=base + 1):
        v = visits.get(vid)
        if v is None or v.status not in ("pool", "planned"):
            raise ActionError(409, "אחד הביקורים כבר לא ברשימה — רעננו")
        v.status, v.trip_date, v.technician_id, v.order_no = "planned", day, tech.id, n
        t = await db.get(SvcTicket, v.ticket_id)
        before = await _give(db, t, tech, "הקריאה שובצה ליציאה", "הקריאה שובצה ליציאה של טכנאי אחר")
        if before is not False:
            _event(db, t, planner, "trip_assigned", {"before": before.username if before else None, "after": tech.username, "to_id": str(tech.id),
                                                "note": f"יציאה ללקוח {day.strftime('%d/%m/%Y')}"})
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
        raise ActionError(422, "חסר שדה חובה: «הערה» — כותבים למה")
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
        await deliver_device(db, t, v, user)
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="closed", state_since=_now(), close_code="solved",
                                                                               closed_at=_now(), closed_by_id=user.id, last_tech_at=_now(), version=SvcTicket.version + 1))
        await db.refresh(t)
        await _enqueue(db, t, user, cfg.call_type_for(rules, "closed", close_code="solved"), None)
    elif what == "lab":
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="lab", state_since=_now(), version=SvcTicket.version + 1))
        await db.refresh(t)
        await end_routes(db, t, user, "lab", lab_out=False)
        if await open_lab_job(db, t.id) is None:
            db.add(SvcLabJob(ticket_id=t.id, how_arrived="נלקח בביקור", complaint=t.details, received_by=user.id, step="received", step_since=_now()))
        _event(db, t, user, "lab", {"how": "נלקח בביקור"})
        await _enqueue(db, t, user, cfg.call_type_for(rules, "lab"), None)
    elif what == "quote":
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state="quote", state_since=_now(), version=SvcTicket.version + 1))
        await db.refresh(t)
        await end_routes(db, t, user, "quote", lab_out=False)
        db.add(SvcQuote(ticket_id=t.id, step="prepare", description=_s(note, 2000), preparer_id=user.id, created_by=user.id))
        _event(db, t, user, "quote", {})
        await _enqueue(db, t, user, cfg.call_type_for(rules, "quote"), None)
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


VISIT_FIELDS = {"address": "כתובת", "what": "מה לעשות במקום", "bring": "מה לקחת", "duration_min": "משך משוער", "window": "מתי הלקוח במקום",
                "due_date": "עד תאריך", "notes": "הערות"}


def _sent(values: dict, f: dict) -> dict:
    """An edit changes only the fields it sends (owner 2026-11-25: «הערות» may be added alone, before or after the technician is chosen)."""
    return {k: v for k, v in values.items() if k in f}


def _changed(obj, values: dict, labels: dict) -> list[str]:
    out = []
    for k, v in values.items():
        if getattr(obj, k) != v:
            setattr(obj, k, v)
            out.append(labels[k])
    return out


async def edit_visit(db: AsyncSession, vid: int, user: User, f: dict) -> SvcVisit:
    """Owner 2026-11-23: what was typed (also the address) is editable while the visit waits or is planned."""
    v = await db.get(SvcVisit, vid)
    if not v:
        raise ActionError(404, "הביקור לא נמצא")
    if v.status not in cfg.VISIT_OPEN:
        raise ActionError(409, "הביקור כבר סוכם או בוטל — אין מה לערוך")
    values = {"address": _s(f.get("address"), 300), "what": _s(f.get("what"), 2000), "bring": _s(f.get("bring"), 2000),
              "duration_min": _minutes(f.get("duration_min")), "window": _s(f.get("window"), 200), "due_date": f.get("due_date") or None,
              "notes": _s(f.get("notes"), 4000)}
    values = _sent(values, f)
    if "address" in values and not values["address"]:
        raise need("כתובת")
    if "what" in values and not values["what"]:
        raise need("מה לעשות במקום")
    changed = _changed(v, values, VISIT_FIELDS)
    if changed:
        _event(db, await db.get(SvcTicket, v.ticket_id), user, "visit_edited", {"fields": ", ".join(changed)})
    await db.commit()
    return v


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
        raise need("מה מציעים")
    amount = _amount(f.get("amount"))
    preparer = f.get("preparer_id") or user.id
    await _enter(db, t, user, version, "quote", rules)
    q = SvcQuote(ticket_id=t.id, step="prepare", description=_s(f.get("description"), 4000), amount=amount, preparer_id=preparer,
                 due_date=f.get("due_date"), notes=_s(f.get("notes"), 4000), created_by=user.id)
    db.add(q)
    _event(db, t, user, "quote", {})
    await db.commit()
    return q


# owner 2026-11-24: also back — a sent / expired quote to «להכנה» again
QUOTE_NEXT = {"prepare": {"sent"}, "sent": {"approved", "declined", "expired", "prepare"}, "expired": {"sent", "prepare"}}
QUOTE_FIELDS = {"description": "מה מציעים", "amount": "סכום", "due_date": "לשלוח עד", "prio_number": "מספר ההצעה ב-Priority",
                "valid_until": "בתוקף עד", "notes": "הערות"}


async def edit_quote(db: AsyncSession, qid: int, user: User, f: dict) -> SvcQuote:
    q = await db.get(SvcQuote, qid)
    if not q:
        raise ActionError(404, "ההצעה לא נמצאה")
    if q.step not in cfg.QUOTE_OPEN:
        raise ActionError(409, f"ההצעה «{cfg.QUOTE_STEPS.get(q.step, q.step)}» — אין מה לערוך")
    values = {"description": _s(f.get("description"), 4000), "amount": _amount(f.get("amount")), "due_date": f.get("due_date") or None,
              "notes": _s(f.get("notes"), 4000)}
    if q.step != "prepare":
        values.update(prio_number=_s(f.get("prio_number"), 32), valid_until=f.get("valid_until") or None)
    values = _sent(values, f)
    if "description" in values and not values["description"]:
        raise need("מה מציעים")
    if "prio_number" in values and not values["prio_number"]:
        raise need("מספר ההצעה ב-Priority")
    changed = _changed(q, values, QUOTE_FIELDS)
    if "מספר ההצעה ב-Priority" in changed:
        q.pdf_state, q.pdf_error = None, None
    if changed:
        _event(db, await db.get(SvcTicket, q.ticket_id), user, "quote_edited", {"fields": ", ".join(changed)})
    await db.commit()
    return q


async def has_pdf(db: AsyncSession, q: SvcQuote) -> bool:
    from app.models.service_calls import SvcFile
    return bool((await db.execute(select(SvcFile.id).where(SvcFile.quote_id == q.id, SvcFile.kind == "quote", SvcFile.removed_at.is_(None)).limit(1))).scalar())


def ask_pdf(q: SvcQuote, user: User) -> None:
    """The quote's PDF from Priority (CPROF attachments) — the worker reads it (`prio_files.fetch_quote_pdfs`, one counted GET)."""
    if not q.prio_number:
        raise ActionError(422, "קודם רושמים את מספר ההצעה ב-Priority")
    q.pdf_state, q.pdf_error, q.pdf_by, q.pdf_at = "pending", None, user.id, _now()


async def quote_step(db: AsyncSession, qid: int, user: User, step: str, f: dict, rules: Optional[dict] = None) -> SvcQuote:
    q = await db.get(SvcQuote, qid)
    if not q:
        raise ActionError(404, "ההצעה לא נמצאה")
    if step not in QUOTE_NEXT.get(q.step, set()):
        raise ActionError(422, f"אי אפשר לעבור מ«{cfg.QUOTE_STEPS.get(q.step)}» ל«{cfg.QUOTE_STEPS.get(step, step)}»")
    t = await db.get(SvcTicket, q.ticket_id)
    if step == "sent":
        if not _s(f.get("prio_number"), 32):
            raise need("מספר ההצעה ב-Priority")
        if q.prio_number != _s(f.get("prio_number"), 32):
            q.pdf_state, q.pdf_error = None, None
        q.prio_number, q.sent_at = _s(f.get("prio_number"), 32), _now()
        q.valid_until = f.get("valid_until") or today_il() + timedelta(days=cfg.QUOTE_VALID_DAYS)     # a week unless chosen (owner 2026-11-25)
        if f.get("amount") not in (None, ""):
            q.amount = _amount(f.get("amount"))
    if step in ("approved", "declined"):
        if step == "declined" and not _s(f.get("decline_reason"), 2000):
            raise need("למה נדחתה")
        q.answered_at, q.answer_by, q.answer_how = _now(), _s(f.get("answer_by"), 120), _s(f.get("answer_how"), 60)
        if step == "declined":
            q.decline_reason = _s(f.get("decline_reason"), 2000)
    q.step = step
    _event(db, t, user, "quote_step", {"after": cfg.QUOTE_STEPS[step], **({"number": q.prio_number} if step == "sent" else {})})
    if step in ("approved", "declined") and t.state == "quote":
        job = await open_lab_job(db, t.id)
        if step == "approved":
            # owner 2026-11-23: an approved quote goes to the lab by itself — to be prepared as it says
            if job is None:
                job = SvcLabJob(ticket_id=t.id, step="received", how_arrived="לפי הצעת מחיר", complaint=q.description, received_by=user.id,
                                step_since=_now(), quote_id=q.id)
                db.add(job)
                _event(db, t, user, "lab", {"how": "לפי הצעת מחיר" + (f" {q.prio_number}" if q.prio_number else "")})
            else:
                job.quote_id = q.id
            state = "lab"
            if q.prio_number and not await has_pdf(db, q):
                if await prio_files.cprof_blocked(db):     # Priority closed the quotes screen — no paid call (owner 2026-11-24)
                    q.pdf_state, q.pdf_error, q.pdf_by, q.pdf_at = "unavailable", prio_files.CPROF_BLOCKED, user.id, None   # no pdf_at: does not prolong the block
                else:
                    ask_pdf(q, user)
        else:
            # owner 2026-11-25: declined → a new quote «להכנה» (maybe something cheaper); the declined one stays as history, a device
            # in the lab stays there, the ticket stays on «הצעות מחיר»
            why = f"ההצעה הקודמת{f' ({q.prio_number})' if q.prio_number else ''} נדחתה: {q.decline_reason}"
            db.add(SvcQuote(ticket_id=t.id, step="prepare", description=q.description, preparer_id=q.preparer_id, created_by=user.id,
                            notes=_s(f"{why}\n{q.notes}" if q.notes else why, 4000)))
            _event(db, t, user, "quote_again", {"reason": q.decline_reason})
            await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(version=SvcTicket.version + 1, updated_at=_now()))
            await db.commit()
            return q
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(state=state, state_since=_now(), version=SvcTicket.version + 1))
        await db.refresh(t)
        if rules is not None:
            await _enqueue(db, t, user, cfg.call_type_for(rules, state), None)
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
                    notes=_s(f.get("notes"), 4000), received_by=user.id, step_since=_now())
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


async def lab_step(db: AsyncSession, jid: int, user: User, step: str, f: dict, rules: Optional[dict] = None) -> SvcLabJob:
    if step not in cfg.LAB_STEPS or step == "out":
        raise ActionError(422, "שלב לא מוכר")
    j = await db.get(SvcLabJob, jid)
    if not j:
        raise ActionError(404, "העבודה לא נמצאה")
    if j.step in cfg.LAB_DONE:
        raise ActionError(409, f"המכשיר כבר «{cfg.LAB_STEPS[j.step]}»")
    t = await db.get(SvcTicket, j.ticket_id)
    if step == "waiting_parts":
        if not _s(f.get("part"), 2000):
            raise need("איזה חלק")
        j.part, j.part_eta = _s(f.get("part"), 2000), f.get("part_eta")
    if step == "returned":
        if not _s(f.get("returned_to"), 120):
            raise need("למי הוחזר")
        j.returned_to, j.return_how, j.returned_at = _s(f.get("returned_to"), 120), _s(f.get("return_how"), 40), _now()
    took = step == "diagnosis" and j.step != "diagnosis"
    j.step, j.step_since = step, _now()
    _event(db, t, user, "lab_step", {"after": cfg.LAB_STEPS[step], "step": step, **({"part": j.part} if step == "waiting_parts" else {})})
    if took:
        # owner 2026-11-25: who starts «הכנה / תיקון» takes the ticket — his, «בטיפול» in Priority; it stays on the lab board
        before = await _give(db, t, user, "המכשיר בהכנה / תיקון במעבדה", "הקריאה נלקחה לטיפול במעבדה")
        if before is not False:
            _event(db, t, user, "taken", {"user": display_name(user), "before": cfg.STATES.get(t.state), "after": cfg.STATES.get(t.state),
                                          "note": "התחיל הכנה / תיקון במעבדה"})
        await db.execute(update(SvcTicket).where(SvcTicket.id == t.id).values(last_tech_at=_now()))
        if rules is not None:
            await _enqueue(db, t, user, cfg.call_type_for(rules, "in_progress"), await login_of(db, user.id))
    await db.commit()
    return j


async def open_lab_job(db: AsyncSession, ticket_id: int) -> Optional[SvcLabJob]:
    return (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == ticket_id, SvcLabJob.step.not_in(cfg.LAB_DONE)))).scalars().first()


LAB_FIELDS = {"received_items": "מה התקבל איתו", "condition": "מצב חיצוני", "complaint": "התקלה", "how_arrived": "איך הגיע", "notes": "הערות"}
ASSET_FIELDS = {"kind": "סוג המכשיר", "model": "יצרן / דגם", "serial": "מספר סידורי", "name": "שם המחשב"}


async def edit_lab(db: AsyncSession, jid: int, user: User, f: dict) -> SvcLabJob:
    j = await db.get(SvcLabJob, jid)
    if not j:
        raise ActionError(404, "העבודה לא נמצאה")
    if j.step in cfg.LAB_DONE:
        raise ActionError(409, f"המכשיר כבר «{cfg.LAB_STEPS[j.step]}» — אין מה לערוך")
    t = await db.get(SvcTicket, j.ticket_id)
    changed = _changed(j, _sent({"received_items": _s(f.get("received_items"), 2000), "condition": _s(f.get("condition"), 2000),
                                 "complaint": _s(f.get("complaint"), 2000), "how_arrived": _s(f.get("how_arrived"), 40),
                                 "notes": _s(f.get("notes"), 4000)}, f), LAB_FIELDS)
    dev = _sent({"kind": _s(f.get("kind"), 40), "model": _s(f.get("model"), 120), "serial": _s(f.get("serial"), 80), "name": _s(f.get("name"), 120)}, f)
    asset = await db.get(SvcAsset, j.asset_id) if j.asset_id else None
    if asset is not None:
        changed += _changed(asset, dev, ASSET_FIELDS)
    elif any(dev.values()):
        asset = SvcAsset(company_id=t.company_id, **dev)
        db.add(asset)
        await db.flush()
        j.asset_id = asset.id
        changed += [ASSET_FIELDS[k] for k, v in dev.items() if v]
    if changed:
        _event(db, t, user, "lab_edited", {"fields": ", ".join(changed)})
    await db.commit()
    return j


async def path_of(db: AsyncSession, ticket_ids) -> dict:
    """The way each ticket went through the routes, in order (owner 2026-11-23: «came from the quote and the lab», without clutter):
    ticket id → ["quote", "lab", "onsite"]; a cancelled visit / quote is left out, repeats are one."""
    ids = set(ticket_ids)
    if not ids:
        return {}
    marks: dict = {}
    for tid, at in (await db.execute(select(SvcQuote.ticket_id, SvcQuote.created_at).where(SvcQuote.ticket_id.in_(ids), SvcQuote.step != "cancelled"))).all():
        marks.setdefault(tid, []).append((at, "quote"))
    for tid, at in (await db.execute(select(SvcLabJob.ticket_id, SvcLabJob.received_at).where(SvcLabJob.ticket_id.in_(ids)))).all():
        marks.setdefault(tid, []).append((at, "lab"))
    for tid, at in (await db.execute(select(SvcVisit.ticket_id, SvcVisit.created_at).where(SvcVisit.ticket_id.in_(ids), SvcVisit.status != "cancelled"))).all():
        marks.setdefault(tid, []).append((at, "onsite"))
    out = {}
    for tid, rows in marks.items():
        seq: list[str] = []
        for _, kind in sorted(rows, key=lambda r: r[0]):
            if not seq or seq[-1] != kind:
                seq.append(kind)
        out[tid] = seq
    return out


def today_il() -> date:
    return datetime.now(cfg.TZ).date()


def days_ago(n: int) -> datetime:
    return _now() - timedelta(days=n)
