"""
A person's work on a ticket (stage 1B, docs/service_calls/CONCEPT.md §8–§9): «קח אליי» and the moves between the working
states. Everything happens in the portal at once; what Priority must know (status + TECHNICIANLOGIN, one PATCH) goes to
svc_outbox and is sent by Celery (services/service_calls/outbox.py) — never from the request itself.

* No overwrite (§2.4): every change carries the version the person saw; a stale one is 409 with who changed it.
* Only the owner moves a ticket (another technician takes it first, or — later — a manager reassigns it).
"""
from __future__ import annotations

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
BULK_FROM_UNASSIGNED = {"closed"}             # …which may also close a ticket nobody has taken (junk, duplicates)
EVENT_TEXT = {
    "taken": "נלקחה לטיפול",
    "state": "המצב השתנה",
    "priority_written": "עודכן ב-Priority",
    "priority_failed": "העדכון ב-Priority נכשל",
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
        raise ActionError(409, "הקריאה עודכנה בינתיים" + (f" — היא אצל {who.username}" if who else "") + ". רעננו ונסו שוב")


def _after(payload: dict, status: Optional[str], rules: Optional[dict]) -> Optional[str]:
    """Priority's status after one write: its status, or — a technician without a status — the status Priority's own rule sets."""
    if payload.get("CALLSTATUSCODE"):
        return payload["CALLSTATUSCODE"]
    if payload.get("TECHNICIANLOGIN") and rules and rules.get("technician_sets_status") \
            and payload["TECHNICIANLOGIN"] not in rules.get("unassigned_logins", []):     # «מעבדה» does not fire it (live, 2026-11-22)
        return rules["technician_sets_status"]
    return status


async def _expected(db: AsyncSession, t: SvcTicket, rules: Optional[dict] = None) -> tuple[Optional[str], Optional[str]]:
    """(status, technician) Priority will have when the writes still waiting are sent — the next write compares to these."""
    status, tech = t.prio_status, t.prio_technician
    for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id, SvcOutbox.state == "pending")
                               .order_by(SvcOutbox.id))).scalars().all():
        status = _after(o.payload or {}, status, rules)
        tech = (o.payload or {}).get("TECHNICIANLOGIN", tech)
    return status, tech


def _plan(status: Optional[str], technician: Optional[str], exp_status: Optional[str], exp_tech: Optional[str], rules: dict) -> list[dict]:
    """The writes for a change (owner 2026-11-22, Priority's rule «a technician → תחילת טיפול» — `technician_sets_status`):
    * no rule, or no technician change: one write with what changed;
    * the end status IS the rule's status: one write with both (Priority allows it — SC26000016);
    * a real technician and an end status before the work starts («לביצוע», «החזרה לשיבוץ»…): the technician waits for «תחילת טיפול»;
    * any other end status: the technician first (Priority moves to the rule's status), then the status."""
    payload: dict = {}
    if status and status != exp_status:
        payload["CALLSTATUSCODE"] = status
    tech_change = bool(technician) and technician != exp_tech
    if tech_change:
        payload["TECHNICIANLOGIN"] = technician
    rule = rules.get("technician_sets_status") or ""
    if not payload or not rule or not tech_change:
        return [payload] if payload else []
    end = status or exp_status
    if end == rule:
        return [payload]
    before_start = {rules["write_status"].get("assigned"), rules["write_status"].get("unassigned")} - {"", None}
    if end in before_start and technician not in rules.get("unassigned_logins", []):
        return [{"CALLSTATUSCODE": status}] if status and status != exp_status else []
    return [{"TECHNICIANLOGIN": technician}, {"CALLSTATUSCODE": end}] if end else [{"TECHNICIANLOGIN": technician}]


async def _enqueue(db: AsyncSession, t: SvcTicket, user: User, status: Optional[str], technician: Optional[str]) -> Optional[SvcOutbox]:
    from app.services.service_calls.sync import get_or_create
    rules = cfg.normalize_rules((await get_or_create(db)).rules)
    exp_status, exp_tech = await _expected(db, t, rules)
    row = None
    for i, payload in enumerate(_plan(status, technician, exp_status, exp_tech, rules)):
        # the second step of a pair («status_next») has no expectation of its own: what Priority does after the technician is its rule's
        # business (the live test: a real technician → «תחילת טיפול», «מעבדה» → no change); it goes right after the first one was sent
        row = SvcOutbox(ticket_id=t.id, action="status" if i == 0 else "status_next", payload=payload, expect_status=exp_status if i == 0 else None,
                        idem_key=uuid.uuid4().hex, state="pending", created_by=user.id, next_at=datetime.now(timezone.utc))
        db.add(row)
        exp_status = _after(payload, exp_status, rules)
    return row


def _event(db: AsyncSession, t: SvcTicket, user: User, kind: str, data: dict) -> None:
    db.add(SvcEvent(ticket_id=t.id, kind=kind, source="portal", user_id=user.id, data=data, at=datetime.now(timezone.utc)))


async def take(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict) -> Optional[SvcOutbox]:
    if t.state in CLOSED or not t.prio_active:
        raise ActionError(409, "הקריאה סגורה")
    if t.owner_id and t.owner_id != user.id:
        who = await db.get(User, t.owner_id)
        raise ActionError(409, f"הקריאה כבר נלקחה ע״י {who.username if who else 'משתמש אחר'}")
    new_state = "assigned" if t.state == "unassigned" else t.state
    before = t.state
    await _bump(db, t, version, owner_id=user.id, state=new_state, last_tech_at=datetime.now(timezone.utc),
                state_since=datetime.now(timezone.utc) if new_state != before else t.state_since)
    await db.refresh(t)
    login = await login_of(db, user.id)
    status = rules["write_status"].get("assigned") if before == "unassigned" else None
    out = await _enqueue(db, t, user, status, login)
    _event(db, t, user, "taken", {"user": user.username, "before": cfg.STATES.get(before), "after": cfg.STATES.get(new_state),
                                  **({} if login else {"note": "למשתמש אין שם ב-Priority — הטכנאי ב-Priority לא ישתנה"})})
    await db.commit()
    return out


async def move(db: AsyncSession, t: SvcTicket, user: User, version: int, state: str, rules: dict,
               wait_reason: Optional[str] = None, follow_up_at: Optional[datetime] = None, close_code: Optional[str] = None,
               override_reason: str = "", bulk: bool = False) -> Optional[SvcOutbox]:
    """`override_reason`: the manager of the day closes with an open required task (CONCEPT.md §9) — also a ticket of someone else.
    `bulk`: the queue's mass «שינוי מצב» (`queue.bulk`, permission `service_calls.bulk_state`, owner 2026-11-22) — only «נסגרה» /
    «ממתינה», also a ticket of someone else, «נסגרה» also from «ממתינה להקצאה»; the ticket keeps its owner and its technician in
    Priority, and every other check of a single move stays (required task, the lab, the version)."""
    from app.services.service_calls import manager as mgr
    if bulk:
        from app.dependencies import user_can
        if not user_can(user, "service_calls.bulk_state", "write"):
            raise ActionError(403, "שינוי מצב לכמה קריאות — רק בהרשאה «שינוי מצב לכמה קריאות»")
        if state not in BULK_STATES:
            raise ActionError(422, "בשינוי לכמה קריאות — רק «נסגרה» או «ממתינה»")
        if state == "waiting" and not t.owner_id:
            raise ActionError(422, "אין לה מטפל — ל«ממתינה» עוברת רק קריאה שמישהו מטפל בה")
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
        if not follow_up_at:
            raise ActionError(422, "קובעים עד מתי ממתינים")
        if follow_up_at <= datetime.now(timezone.utc):
            raise ActionError(422, "מועד החזרה לטיפול כבר עבר")
        values.update(wait_reason=wait_reason, follow_up_at=follow_up_at)
    if state == "closed":
        if close_code not in cfg.CLOSE_CODES:
            raise ActionError(422, "בוחרים איך הקריאה נסגרה")
        values.update(close_code=close_code, closed_at=datetime.now(timezone.utc))
    before = t.state
    await _bump(db, t, version, **values)
    await db.refresh(t)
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
    # the manager closing someone else's ticket keeps its technician in Priority (only the status changes); so does a mass change —
    # and a ticket nobody has keeps Priority's technician as it is (status only)
    tech_uid = t.owner_id if (override or bulk) and t.owner_id else (None if bulk else user.id)
    tech_login = await login_of(db, tech_uid) if tech_uid else None
    out = await _enqueue(db, t, user, rules["write_status"].get(state) or None, tech_login)
    data = {"before": cfg.STATES.get(before), "after": cfg.STATES.get(state)}
    if wait_reason:
        data.update(reason=cfg.WAIT_REASONS[wait_reason], until=follow_up_at.isoformat())
    if close_code:
        data.update(code=cfg.CLOSE_CODES[close_code])
    if override:
        data.update(override=override_reason[:300], **({"task": override_task} if override_task else {}))
    if bulk:
        data.update(bulk=True)
    _event(db, t, user, "state", data)
    await db.commit()
    return out


def display_name(user: User) -> str:
    return (user.full_name or user.username or "").strip()[:60]


async def reply(db: AsyncSession, t: SvcTicket, user: User, text: str) -> SvcMessage:
    """A reply to the customer: kept at once, appended to the Priority body through the outbox (owner's answer: right away)."""
    from app.services.mail2priority.body_extractor import format_ticket_entry
    from app.services.service_calls import body as bd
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
    `reply` — the owner; `incidents.post_update` — the manager, per ticket."""
    from app.services.mail2priority.body_extractor import format_ticket_entry
    from app.services.service_calls import body as bd
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "התשובה ריקה")
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"התשובה ארוכה מדי (עד {MAX_TEXT} תווים)")
    if not t.prio_active:
        raise ActionError(409, "הקריאה לא פעילה ב-Priority")
    now = datetime.now(timezone.utc)
    html = format_ticket_entry(display_name(user), now.astimezone(cfg.TZ), text)
    header = bd.plain(html).splitlines()[0]
    out = SvcOutbox(ticket_id=t.id, action="append", payload={"TEXT": html, "header": header}, expect_status=None,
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
    """«שחרור»: the ticket goes back to the pool — no owner, «ממתינה להקצאה»; in Priority the status of «unassigned» and the
    first «nobody yet» login (the bots' «מעבדה»)."""
    if t.owner_id != user.id:
        raise ActionError(409, "רק מי שהקריאה אצלו משחרר אותה")
    if t.state in CLOSED:
        raise ActionError(409, "הקריאה סגורה")
    before = t.state
    await _bump(db, t, version, owner_id=None, state="unassigned", state_since=datetime.now(timezone.utc), wait_reason=None, follow_up_at=None,
                last_tech_at=datetime.now(timezone.utc))
    await db.refresh(t)
    from app.services.service_calls.transfers import cancel_open
    await cancel_open(db, t.id, "הקריאה שוחררה")
    from app.services.service_calls import timer
    await timer.stop_on_ticket(db, t, user)
    nobody = (rules.get("unassigned_logins") or [None])[0]
    from app.services.service_calls.sync import get_or_create
    status_map = cfg.normalize_status_map((await get_or_create(db)).status_map)
    exp_status, _ = await _expected(db, t, rules)
    # Priority already «waiting for assignment» (e.g. the bots' «שיבוץ לטכנאי»): the status stays — its workflow refuses
    # «שיבוץ לטכנאי» → «החזרה לשיבוץ» (live test SC26000068, 2026-11-22)
    status = None if exp_status and cfg.state_for(exp_status, status_map, True) == "unassigned" else (rules["write_status"].get("unassigned") or None)
    via = rules.get("release_via") or ""
    if status and via and exp_status != via:
        # through «תחילת טיפול» first: Priority's workflow refuses «הקפאה» → «החזרה לשיבוץ» (live test 2026-11-22)
        await _enqueue(db, t, user, via, None)
    out = await _enqueue(db, t, user, status, nobody)
    _event(db, t, user, "released", {"before": cfg.STATES.get(before), **({"reason": reason.strip()[:300]} if reason.strip() else {})})
    await db.commit()
    return out

