"""
A person's work on a ticket (stage 1B, docs/service_calls/CONCEPT.md §8–§9): «קח אליי» and the moves between the working
states. Everything happens in the portal at once; what Priority must know («סוג קריאה» CALLTYPECODE + TECHNICIANLOGIN, one PATCH —
never the status: Priority's rules move it by the call type, owner 2026-11-23) goes to
svc_outbox and is sent by Celery (services/service_calls/outbox.py) — never from the request itself.

* No overwrite (§2.4): every change carries the version the person saw; a stale one is 409 with who changed it.
* Only the owner moves a ticket (another technician takes it first, or — later — a manager reassigns it).
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcMessage, SvcOutbox, SvcTechnician, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg

CLOSED = ("closed", "final", "cancelled")
BULK_STATES = ("closed", "waiting")           # the queue's mass «שינוי מצב» (service_calls.bulk_state)
BULK_FROM_UNASSIGNED = {"closed", "waiting"}  # …also from «ממתינה להקצאה» (junk, duplicates; waiting — owner 2026-11-23: no owner needed)
EVENT_TEXT = {
    "taken": "נלקחה לטיפול",
    "state": "המצב השתנה",
    "duplicate": "קריאה כפולה נסגרה",
    "priority_written": "עודכן ב-Priority",
    "priority_failed": "העדכון ב-Priority נכשל",
    "wait_returned": "חזרה לתור מ«ממתינה» — הייתה בהמתנה יותר מהזמן שבהגדרות",
    "priority_unassigned": "השיבוץ ב-Priority בוטל לפני ביטול הקריאה (Priority לא מבטל קריאה עם טכנאים)",
    "helpers": "טכנאים נוספים השתנו",
    "helper_added": "נוסף טכנאי לקריאה",
    "priority_conflict": "לא עודכן ב-Priority: הסטטוס שם השתנה בינתיים",
    "reply": "נשלחה תשובה ללקוח",
    "note": "נוספה הערה פנימית",
    "released": "הקריאה שוחררה — חזרה ל«ממתינה להקצאה»",
    "assigned": "שובצה ע״י המנהל",
    "task_add": "נוספה משימה",
    "task_done": "משימה בוצעה",
    "task_undone": "משימה נפתחה מחדש",
    "task_delete": "משימה נמחקה",
    "transferred": "הקריאה הועברה",
    "transfer_offered": "הוצעה העברה — ממתינה לקבלה",
    "transfer_declined": "ההעברה נדחתה",
    "transfer_cancelled": "ההעברה בוטלה",
    "checklist_add": "נוסף צ'ק-ליסט",
    "action_template": "בוצעה פעולה מוכנה",
    "rule": "כלל אוטומטי",
    "sla_breach": "חריגה מיעד SLA",
    "call_linked": "שיחה קושרה לקריאה",
    "mention": "אזכור בהערה פנימית",
    "tags": "התוויות השתנו",
    "due": "מועד היעד השתנה",
    "file": "נוסף קובץ",
    "notice": "נשלח עדכון ללקוח",
    "reply_mail": "התשובה נשלחה גם במייל ללקוח",
    "survey": "הלקוח ענה על הסקר",
    "file_removed": "קובץ הוסר",
    "mention_answered": "נענה אזכור",
    "call_dialed": "התקשרות ללקוח דרך המרכזייה",
    "device_linked": "מכשיר קושר לקריאה",
    "incident_added": "צורפה לתקלה כללית",
    "incident_removed": "הוצאה מתקלה כללית",
    "incident_update": "נשלח עדכון של תקלה כללית ללקוח",
    "kms_created": "נוצר מאמר ב«מאגר מידע פנימי» (אישי, אחרי בדיקה)",
    "device_unlinked": "קישור המכשיר בוטל",
    "call_unlinked": "קישור השיחה בוטל",
    "time_call": "שיחה נרשמה כזמן «טלפון»",
    "call_missed_task": "שיחה שלא נענתה — נוספה משימה «לחזור»",
    "sla_explained": "נוסף הסבר לחריגה מ-SLA",
    "vip_company": "סומנה VIP: לחברה הסכם שירות VIP",
    "timer_start": "הטיימר התחיל",
    "timer_stop": "הטיימר נעצר",
    "time_manual": "נרשם זמן ידנית",
    "time_edit": "רשומת זמן תוקנה",
    "time_delete": "רשומת זמן נמחקה",
    "close_resent": "הסגירה נשלחה שוב ל-Priority",
    "urgency": "הדחיפות השתנתה",
}
MAX_TEXT = 8000


class ActionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


async def login_of(db: AsyncSession, user_id) -> Optional[str]:
    return (await db.execute(select(SvcTechnician.priority_login).where(SvcTechnician.user_id == user_id))).scalar()


async def _bump(db: AsyncSession, t: SvcTicket, version: int, **values) -> None:
    """Atomic «only if nobody changed it since the person looked» (409 otherwise)."""
    tid = t.id                       # read before a rollback expires the object
    res = await db.execute(update(SvcTicket).where(SvcTicket.id == tid, SvcTicket.version == version)
                           .values(version=version + 1, updated_at=datetime.now(timezone.utc), **values))
    if res.rowcount != 1:
        await db.rollback()
        fresh = await db.get(SvcTicket, tid, populate_existing=True)
        who = await db.get(User, fresh.owner_id) if fresh.owner_id else None
        # the card reloads by itself after a 409 (SvcTicketParts `run`) — the person sees the current state and presses again
        raise ActionError(409, "הקריאה עודכנה בינתיים — המצב עכשיו «" + cfg.STATES.get(fresh.state, fresh.state) + "»"
                          + (f", אצל {display_name(who)}" if who else "") + ". הכרטיס רוענן — נסו שוב")


SEND_FIELDS = ("CALLTYPECODE", "TECHNICIANLOGIN", "TECHNICIANLOGIN2", "TECHNICIANLOGIN3")   # never CALLSTATUSCODE (owner 2026-11-23)
HELPER_FIELDS = ("TECHNICIANLOGIN2", "TECHNICIANLOGIN3")     # «טכנאים נוספים» (owner 2026-11-29) — "" clears one
HELPERS_MAX = len(HELPER_FIELDS)


async def _expected(db: AsyncSession, t: SvcTicket) -> tuple[str, Optional[str]]:
    """(call type, technician) Priority will have when the writes still waiting are sent — the next write compares to these.
    "" = no call type. A write of the old kind (CALLSTATUSCODE, before 2026-11-23) does not count: `outbox.push` cancels it."""
    call_type, tech = t.call_type or "", t.prio_technician
    for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id, SvcOutbox.state == "pending",
                                                       SvcOutbox.action == "status").order_by(SvcOutbox.id))).scalars().all():
        p = o.payload or {}
        if o.expect_call_type is None or "CALLSTATUSCODE" in p:
            continue
        call_type = p.get("CALLTYPECODE", call_type)
        tech = p.get("TECHNICIANLOGIN", tech)
    return call_type, tech


def _plan(call_type: Optional[str], technician: Optional[str], exp_type: str, exp_tech: Optional[str]) -> dict:
    """The one write of a change: the call type and / or the technician that differ from what Priority will have. Priority's own
    rules move the status by the call type (and «a technician → תחילת טיפול») — the portal never writes the status."""
    payload: dict = {}
    if call_type and call_type != exp_type:
        payload["CALLTYPECODE"] = call_type
    if technician and technician != exp_tech:
        payload["TECHNICIANLOGIN"] = technician
    return payload


async def _enqueue(db: AsyncSession, t: SvcTicket, user: Optional[User], call_type: Optional[str], technician: Optional[str]) -> Optional[SvcOutbox]:
    """Queue the write for `outbox.push`; it expects the call type Priority has now (or will have after the writes before it)."""
    exp_type, exp_tech = await _expected(db, t)
    payload = _plan(call_type, technician, exp_type, exp_tech)
    if not payload:
        return None
    row = SvcOutbox(ticket_id=t.id, action="status", payload=payload, expect_status=None, expect_call_type=exp_type,
                    idem_key=uuid.uuid4().hex, state="pending", created_by=user.id if user else None, next_at=datetime.now(timezone.utc))
    db.add(row)
    return row


DOCNO_RE = re.compile(r"^[A-Z]{2,4}\d{6,10}$")


async def duplicate_original(db: AsyncSession, t: SvcTicket, docno: Optional[str]) -> Optional[SvcTicket]:
    """«קריאה כפולה» — the original ticket typed in the close window (optional): another ticket of the portal, never this one."""
    docno = (docno or "").strip().upper()
    if not docno:
        return None
    if not DOCNO_RE.match(docno):
        raise ActionError(422, "מספר הקריאה המקורית לא תקין (למשל SC26001234)")
    if docno == t.docno:
        raise ActionError(422, "הקריאה המקורית היא קריאה אחרת — לא הקריאה שנסגרת")
    original = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalar_one_or_none()
    if original is None:
        raise ActionError(422, f"הקריאה {docno} לא נמצאה בפורטל")
    return original


def _event(db: AsyncSession, t: SvcTicket, user: Optional[User], kind: str, data: dict) -> None:
    """`user` None = the portal itself (the automatic return from «ממתינה»)."""
    db.add(SvcEvent(ticket_id=t.id, kind=kind, source="portal", user_id=user.id if user else None, data=data, at=datetime.now(timezone.utc)))


async def set_helpers(db: AsyncSession, t: SvcTicket, actor: User, user_ids: list, commit: bool = True) -> Optional[SvcOutbox]:
    """«טכנאים נוספים» (owner 2026-11-29): up to HELPERS_MAX more technicians besides the owner — set by the owner or a manager
    (`manager.is_manager`). In Priority they are TECHNICIANLOGIN2 / TECHNICIANLOGIN3 («שם ב-Priority» of each; one without it stays
    only in the portal) — one queued write of the fields that differ. Each one added gets the «שובצת לקריאה» pop-up (`helper_added`)."""
    from app.services.service_calls.manager import is_manager
    if t.state in CLOSED or not t.prio_active:
        raise ActionError(409, "הקריאה סגורה")
    if actor.id != t.owner_id and not await is_manager(db, actor):
        raise ActionError(403, "טכנאים נוספים — מי שהקריאה אצלו או המנהל התורן")
    ids, seen = [], set()
    for x in user_ids or []:
        s = str(x)
        if s in seen or (t.owner_id and s == str(t.owner_id)):
            continue
        seen.add(s)
        ids.append(s)
    if len(ids) > HELPERS_MAX:
        raise ActionError(422, f"אפשר עד {HELPERS_MAX} טכנאים נוספים (כמו ב-Priority)")
    users = []
    for s in ids:
        try:
            u = await db.get(User, uuid.UUID(s))
        except ValueError:
            u = None
        if u is None or not u.is_active:
            raise ActionError(422, "משתמש לא פעיל או לא קיים")
        users.append(u)
    before = [str(x) for x in (t.helpers or [])]
    if before == ids:
        return None
    t.helpers = ids
    added = [u for u in users if str(u.id) not in before]
    removed = [s for s in before if s not in ids]
    names = {str(u.id): display_name(u) for u in (await db.execute(select(User).where(User.id.in_([uuid.UUID(s) for s in before + ids])))).scalars()} if before + ids else {}
    now = datetime.now(timezone.utc)
    _event(db, t, actor, "helpers", {"after": [names.get(s) for s in ids], "added": [display_name(u) for u in added], "removed": [names.get(s) for s in removed]})
    for u in added:
        if u.id != actor.id:
            db.add(SvcEvent(ticket_id=t.id, kind="helper_added", source="portal", user_id=actor.id, at=now, data={"to_id": str(u.id), "after": u.username}))
    # Priority: the logins in the order chosen ("" clears a slot); only the fields that differ from what it has now
    logins = [await login_of(db, u.id) or "" for u in users]
    want = {f: (logins[i] if i < len(logins) else "") for i, f in enumerate(HELPER_FIELDS)}
    have = list(t.prio_technicians or []) + ["", ""]
    for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id, SvcOutbox.state == "pending", SvcOutbox.action == "status")
                               .order_by(SvcOutbox.id))).scalars().all():
        for i, f in enumerate(HELPER_FIELDS):
            if f in (o.payload or {}):
                have[i] = o.payload[f]
    payload = {f: v for i, (f, v) in enumerate(want.items()) if (have[i] or "") != v}
    out = None
    if payload:
        exp_type, _ = await _expected(db, t)
        out = SvcOutbox(ticket_id=t.id, action="status", payload=payload, expect_status=None, expect_call_type=exp_type,
                        idem_key=uuid.uuid4().hex, state="pending", created_by=actor.id, next_at=now)
        db.add(out)
    if commit:
        await db.commit()
    return out


async def take(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict) -> Optional[SvcOutbox]:
    if t.state in CLOSED or not t.prio_active:
        raise ActionError(409, "הקריאה סגורה")
    if t.owner_id and t.owner_id != user.id:
        who = await db.get(User, t.owner_id)
        raise ActionError(409, f"הקריאה כבר נלקחה ע״י {display_name(who) if who else 'משתמש אחר'}")
    new_state = "assigned" if t.state == "unassigned" else t.state
    before = t.state
    await _bump(db, t, version, owner_id=user.id, state=new_state, last_tech_at=datetime.now(timezone.utc),
                state_since=datetime.now(timezone.utc) if new_state != before else t.state_since)
    await db.refresh(t)
    login = await login_of(db, user.id)
    call_type = cfg.call_type_for(rules, new_state) if new_state != before else None
    out = await _enqueue(db, t, user, call_type, login)
    _event(db, t, user, "taken", {"user": display_name(user), "before": cfg.STATES.get(before), "after": cfg.STATES.get(new_state),
                                  **({} if login else {"note": "למשתמש אין שם ב-Priority — הטכנאי ב-Priority לא ישתנה"})})
    await db.commit()
    return out


async def move(db: AsyncSession, t: SvcTicket, user: User, version: int, state: str, rules: dict,
               wait_reason: Optional[str] = None, follow_up_at: Optional[datetime] = None, close_code: Optional[str] = None,
               override_reason: str = "", bulk: bool = False, duplicate_of: Optional[str] = None) -> Optional[SvcOutbox]:
    """`duplicate_of`: «קריאה כפולה» (owner 2026-12-04 — a customer opened the same ticket twice): the original's number, optional;
    it must be another ticket of the portal; both tickets get an event that points to the other.
    `override_reason`: the manager of the day closes with an open required task (CONCEPT.md §9) — also a ticket of someone else.
    `bulk`: the queue's mass «שינוי מצב» (`queue.bulk`, permission `service_calls.bulk_state`, owner 2026-11-22) — only «נסגרה» /
    «ממתינה», also a ticket of someone else or of nobody (owner 2026-11-23), both also from «ממתינה להקצאה»; the ticket keeps its owner and its technician in
    Priority, and every other check of a single move stays (required task, the lab, the version)."""
    from app.services.service_calls import manager as mgr
    if bulk:
        from app.dependencies import user_can
        if not user_can(user, "service_calls.bulk_state", "write"):
            raise ActionError(403, "שינוי מצב לכמה קריאות — רק בהרשאה «שינוי מצב לכמה קריאות»")
        if state not in BULK_STATES:
            raise ActionError(422, "בשינוי לכמה קריאות — רק «נסגרה» או «ממתינה»")
    override_reason = (override_reason or "").strip()
    override = bool(override_reason) and state == "closed" and await mgr.is_manager(db, user)
    if override_reason and not override:
        raise ActionError(403, "סגירה למרות משימת חובה — רק המנהל התורן (או מי שיש לו «שיבוץ וניהול»)")
    if t.owner_id != user.id and not override and not bulk:
        raise ActionError(409, "קודם לוקחים את הקריאה («קח אליי»)")
    if state in ("onsite", "quote", "lab"):
        raise ActionError(422, "למצב הזה עוברים דרך הטופס שלו")
    if state == "closed":
        from app.services.service_calls.work import open_required
        req = await open_required(db, t.id)
        if req is not None and not override:
            raise ActionError(422, f"יש משימת חובה פתוחה: «{req.title[:80]}» — המנהל התורן יכול לסגור עם סיבה")
        override_task = req.title[:120] if req is not None else None
    if state == "closed" and t.state == "lab":
        from app.services.service_calls.routes import open_lab_job
        if await open_lab_job(db, t.id):
            raise ActionError(422, "המכשיר עוד במעבדה — קודם «הוחזר ללקוח»")
    if bulk and (t.state in CLOSED or not t.prio_active):
        raise ActionError(409, "הקריאה סגורה")
    if state not in cfg.PERSON_MOVES.get(t.state, set()) | (BULK_FROM_UNASSIGNED if bulk and t.state == "unassigned" else set()):
        raise ActionError(422, f"אי אפשר לעבור מ«{cfg.STATES.get(t.state, t.state)}» ל«{cfg.STATES.get(state, state)}»")
    values: dict = {"state": state, "state_since": datetime.now(timezone.utc), "wait_reason": None, "follow_up_at": None,
                    "last_tech_at": datetime.now(timezone.utc)}
    if state == "waiting":
        if wait_reason not in cfg.WAIT_REASONS:
            raise ActionError(422, "בוחרים סיבת המתנה")
        # the date is optional (owner 2026-11-23); when given — a future one, and «מועד מעקב הגיע» reminds on it
        if follow_up_at and follow_up_at <= datetime.now(timezone.utc):
            raise ActionError(422, "מועד החזרה לטיפול כבר עבר")
        values.update(wait_reason=wait_reason, follow_up_at=follow_up_at)
    original = None
    if state == "closed":
        if close_code not in cfg.CLOSE_CODES:
            raise ActionError(422, "בוחרים איך הקריאה נסגרה")
        original = await duplicate_original(db, t, duplicate_of) if close_code == "duplicate" else None
        values.update(close_code=close_code, closed_at=datetime.now(timezone.utc), closed_by_id=user.id)
    before = t.state
    await _bump(db, t, version, **values)
    await db.refresh(t)
    if before in cfg.ROUTES:              # one route at a time (owner 2026-11-23): its visit / quote ends; a device stays in the lab
        from app.services.service_calls.routes import end_routes, finish_visits
        if before == "onsite" and state == "closed":     # closed at the customer: the visit done, a device delivered (2026-11-24)
            await finish_visits(db, t, user)
        await end_routes(db, t, user, None, lab_out=False)
    if state == "closed":
        from app.services.service_calls.transfers import cancel_open
        await cancel_open(db, t.id, "הקריאה נסגרה")
    from app.services.service_calls import timer
    if state == "in_progress":
        if (await timer.running_of(db, user.id)) is None:      # a timer elsewhere keeps running — the card offers «השהה ועבור»
            await timer.start(db, t, user, commit=False)
    else:
        owner = (await db.get(User, t.owner_id)) if t.owner_id and t.owner_id != user.id else user
        await timer.stop_on_ticket(db, t, owner or user)
    # the manager closing someone else's ticket keeps its technician in Priority (only the call type changes); so does a mass change —
    # and a ticket nobody has keeps Priority's technician as it is (the call type only)
    tech_uid = t.owner_id if (override or bulk) and t.owner_id else (None if bulk else user.id)
    tech_login = await login_of(db, tech_uid) if tech_uid else None
    out = await _enqueue(db, t, user, cfg.call_type_for(rules, state, wait_reason, close_code), tech_login)
    data = {"before": cfg.STATES.get(before), "after": cfg.STATES.get(state)}
    if wait_reason:
        data.update(reason=cfg.WAIT_REASONS[wait_reason], **({"until": follow_up_at.isoformat()} if follow_up_at else {}))
    if close_code:
        data.update(code=cfg.CLOSE_CODES[close_code])
    if state == "closed" and original is not None:
        data.update(dup_of=original.docno)
        _event(db, original, user, "duplicate", {"note": f"{t.docno} נסגרה כקריאה כפולה של הקריאה הזאת", "docno": t.docno})
    if override:
        data.update(override=override_reason[:300], **({"task": override_task} if override_task else {}))
    if bulk:
        data.update(bulk=True)
    _event(db, t, user, "state", data)
    await db.commit()
    return out


async def close_resend_refusal(db: AsyncSession, t: SvcTicket, rules: dict, close_code: Optional[str] = None) -> Optional[str]:
    """Owner 2026-11-25: a ticket closed in the portal whose close never reached Priority (it is still open there — «כתיבה ל-Priority»
    was off, a write of the old kind was cancelled as `LEGACY`, it failed) gets its close call type queued again by «נסגרה» of the
    mass change. None = it can be queued; otherwise why not (the preview's text)."""
    if t.state != "closed" or not t.prio_active:
        return "סגורה"
    rows = (await db.execute(select(SvcOutbox.state).where(SvcOutbox.ticket_id == t.id, SvcOutbox.action == "status",
                                                           SvcOutbox.state.in_(("pending", "failed", "conflict"))))).scalars().all()
    if "failed" in rows or "conflict" in rows:
        return "נסגרה בפורטל; עדכון קודם שלה לא עבר ב-Priority — «שוב» או «ביטול» עליו בכרטיס"
    if "pending" in rows:
        return "נסגרה בפורטל; הסגירה כבר ממתינה לכתיבה ל-Priority"
    call_type = cfg.call_type_for(rules, "closed", None, t.close_code or close_code)
    if not call_type:
        return "נסגרה בפורטל; בהגדרות אין «סוג קריאה» לסגירה — סוגרים ב-Priority"
    if call_type == (t.call_type or ""):
        return f"נסגרה בפורטל; ב-Priority כבר «{call_type}» והסטטוס שם «{t.prio_status or '—'}» — הסגירה עצמה ב-Priority"
    return None


async def resend_close(db: AsyncSession, t: SvcTicket, user: User, rules: dict, close_code: Optional[str] = None) -> Optional[SvcOutbox]:
    """Queue the close call type again for a ticket closed only in the portal (`close_resend_refusal` first). The ticket, its owner
    and Priority's technician stay; the write goes through the outbox like every other (only while «כתיבה ל-Priority» is on)."""
    why = await close_resend_refusal(db, t, rules, close_code)
    if why:
        raise ActionError(409, why)
    call_type = cfg.call_type_for(rules, "closed", None, t.close_code or close_code)
    out = await _enqueue(db, t, user, call_type, None)
    _event(db, t, user, "close_resent", {"call_type": call_type, "status": t.prio_status})
    await db.commit()
    return out


def display_name(user: User) -> str:
    return (user.full_name or user.username or "").strip()[:60]


async def reply(db: AsyncSession, t: SvcTicket, user: User, text: str) -> SvcMessage:
    """A reply to the customer: kept at once, appended to the Priority body through the outbox (owner's answer: right away)."""
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "התשובה ריקה")
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"התשובה ארוכה מדי (עד {MAX_TEXT} תווים)")
    if t.owner_id != user.id:
        raise ActionError(409, "קודם לוקחים את הקריאה («קח אליי»)")
    return await append_reply(db, t, user, text)


async def append_reply(db: AsyncSession, t: SvcTicket, user: User, text: str, event: str = "reply", commit: bool = True) -> SvcMessage:
    """The one writer of a reply to the customer (the outbox APPEND + the message). Callers check who may send it:
    `reply` — the owner; `incidents.post_update` — the manager, per ticket. Written as a technician's entry (`body.tech_entry`:
    blue, on the right, «בברכה,» + the full name, a line — owner 2026-11-23); `find` is its whole plain text (how a retry finds it)."""
    from app.services.service_calls import body as bd
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "התשובה ריקה")
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"התשובה ארוכה מדי (עד {MAX_TEXT} תווים)")
    if not t.prio_active:
        raise ActionError(409, "הקריאה לא פעילה ב-Priority")
    now = datetime.now(timezone.utc)
    html = bd.tech_entry(display_name(user) or "טכנאי", now.astimezone(cfg.TZ), text)
    find = bd.plain(html)
    header = bd.split(find)[0].header
    out = SvcOutbox(ticket_id=t.id, action="append", payload={"TEXT": html, "header": header, "find": find}, expect_status=None,
                    idem_key=uuid.uuid4().hex, state="pending", created_by=user.id, next_at=now)
    db.add(out)
    await db.flush()
    msg = SvcMessage(ticket_id=t.id, kind="reply", source="portal", author=display_name(user), text=text, header_key=header,
                     user_id=user.id, outbox_id=out.id, at=now)
    db.add(msg)
    t.last_tech_at = now
    _event(db, t, user, event, {})
    if commit:
        await db.commit()
    return msg


async def reply_with_files(db: AsyncSession, t: SvcTicket, user: User, text: str, uploads: list[tuple[str, bytes]]) -> SvcMessage:
    """A reply to the customer with files (owner 2026-11-25): the text (optional when there are files) is APPENDed as `reply` does;
    each file is kept (`svc_files` kind «reply», tied to the message) and queued for the ticket's attachments in Priority — one
    outbox row «file» per file, after the text. Every file is checked before anything is kept. Only the ticket's owner."""
    from app.services.service_calls import files as fl
    text = (text or "").strip()
    if t.owner_id != user.id:
        raise ActionError(409, "קודם לוקחים את הקריאה («קח אליי»)")
    if not t.prio_active:
        raise ActionError(409, "הקריאה לא פעילה ב-Priority")
    if not uploads:
        return await reply(db, t, user, text)
    if len(uploads) > fl.REPLY_MAX_FILES:
        raise ActionError(422, f"עד {fl.REPLY_MAX_FILES} קבצים בתשובה אחת")
    for name, data in uploads:                       # all or nothing
        fl.check("reply", fl.clean_name(name), data)
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"התשובה ארוכה מדי (עד {MAX_TEXT} תווים)")
    if text:
        msg = await append_reply(db, t, user, text, commit=False)
        await db.flush()
    else:
        now = datetime.now(timezone.utc)
        msg = SvcMessage(ticket_id=t.id, kind="reply", source="portal", author=display_name(user), text="", user_id=user.id, at=now)
        db.add(msg)
        t.last_tech_at = now
        _event(db, t, user, "reply", {"files": len(uploads)})
        await db.flush()
    first = None
    for name, data in uploads:
        f = await fl.save(db, user, "reply", name, data, ticket_id=t.id, message_id=msg.id, commit=False)
        row = SvcOutbox(ticket_id=t.id, action="file", payload={"file_id": f.id, "des": f.filename[:FILE_DES_MAX]}, expect_status=None,
                        idem_key=uuid.uuid4().hex, state="pending", created_by=user.id, next_at=datetime.now(timezone.utc))
        db.add(row)
        await db.flush()
        first = first or row
    if msg.outbox_id is None and first is not None:
        msg.outbox_id = first.id
    await db.commit()
    return msg


FILE_DES_MAX = 80        # Priority's EXTFILEDES


async def note(db: AsyncSession, t: SvcTicket, user: User, text: str) -> SvcMessage:
    """An internal note: only in the portal, never sent anywhere."""
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "ההערה ריקה")
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"ההערה ארוכה מדי (עד {MAX_TEXT} תווים)")
    now = datetime.now(timezone.utc)
    msg = SvcMessage(ticket_id=t.id, kind="internal", source="internal", author=display_name(user), text=text, user_id=user.id, at=now)
    db.add(msg)
    t.last_tech_at = now
    _event(db, t, user, "note", {})
    await db.commit()
    return msg


async def release(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict, reason: str = "") -> Optional[SvcOutbox]:
    """«שחרור»: the ticket goes back to the pool — no owner, «ממתינה להקצאה»; in Priority the call type of «unassigned»
    («לשיבוץ») and the first «nobody yet» login (the bots' «מעבדה») in one write."""
    if t.owner_id != user.id:
        raise ActionError(409, "רק מי שהקריאה אצלו משחרר אותה")
    if t.state in CLOSED:
        raise ActionError(409, "הקריאה סגורה")
    before = t.state
    return await _to_pool(db, t, user, version, rules, "released", {"before": cfg.STATES.get(before), **({"reason": reason.strip()[:300]} if reason.strip() else {})},
                          "הקריאה שוחררה", last_tech_at=datetime.now(timezone.utc))


async def _to_pool(db: AsyncSession, t: SvcTicket, actor: Optional[User], version: int, rules: dict, kind: str, data: dict, why: str,
                   **values) -> Optional[SvcOutbox]:
    """The one way a ticket goes back to the pool: no owner, «ממתינה להקצאה», the wait / hand-over / owner's timer ended; in Priority
    the call type of «unassigned» («לשיבוץ») and the first «nobody yet» login (the bots' «מעבדה») in one write. `actor` None = the
    portal itself (`return_from_wait`)."""
    owner = await db.get(User, t.owner_id) if t.owner_id else None
    now = datetime.now(timezone.utc)
    await _bump(db, t, version, owner_id=None, state="unassigned", state_since=now, wait_reason=None, follow_up_at=None, **values)
    await db.refresh(t)
    from app.services.service_calls.transfers import cancel_open
    await cancel_open(db, t.id, why)
    from app.services.service_calls import timer
    if owner:
        await timer.stop_on_ticket(db, t, owner)
    nobody = (rules.get("unassigned_logins") or [None])[0]
    out = await _enqueue(db, t, actor, cfg.call_type_for(rules, "unassigned"), nobody)
    _event(db, t, actor, kind, data)
    await db.commit()
    return out


async def return_from_wait(db: AsyncSession, t: SvcTicket, rules: dict, hours: int) -> Optional[SvcOutbox]:
    """Owner 2026-12-01: a ticket waiting more than `hours` goes back to «ממתינה להקצאה» by itself (`wait_return.run`) — the same
    way as «שחרור» (`_to_pool`), with the mark `wait_returned` (shown while it is still in the pool since then) and the event
    `wait_returned` (the manager of the day's pop-up, `manager.wait_returned_for`)."""
    if t.state != "waiting":
        raise ActionError(409, "הקריאה כבר לא ממתינה")
    owner = await db.get(User, t.owner_id) if t.owner_id else None
    now = datetime.now(timezone.utc)
    mark = {"at": now.isoformat(), "reason": t.wait_reason, "reason_label": cfg.WAIT_REASONS.get(t.wait_reason or "", t.wait_reason),
            "since": t.state_since.isoformat() if t.state_since else None, "until": t.follow_up_at.isoformat() if t.follow_up_at else None,
            "owner_id": str(owner.id) if owner else None, "owner": display_name(owner) if owner else None, "hours": hours}
    out = await _to_pool(db, t, None, t.version, rules, "wait_returned", mark, "הקריאה חזרה מ«ממתינה» לתור", wait_returned=mark)
    from app.services.service_calls import task_reminders
    await task_reminders.clear_ticket(db, t)           # the wait's «חלון תזכורת» is over with the wait
    return out

