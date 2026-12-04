"""«משימות» — the tasks module of «קריאות שירות» (owner 2026-11-28; the page /service-calls/tasks, «היום שלי» → «המשימות שלי»).

Every task of the portal is one `svc_tasks` row:
  * made by a person — on the tasks page (`create`, any active user may be the assignee, a ticket / a company optional) or inside a
    ticket (work.add_task, checklists, «פעולה מוכנה»);
  * made by the portal — `sweep` (in the tick, every minute) turns what must not be forgotten into a task, once per `source_key`, and
    closes it by itself («נסגרה אוטומטית») when its reason is gone: «ממתינה» (with the description typed with «המתנה» — `on_wait`),
    the late records of «יציאות, מעבדה והצעות», and the important notifications (the customer answered and nobody replied, «מועד יעד»,
    SLA breach, a write to Priority that did not pass, a low survey rating, a question asked of someone, a hand-over waiting to be
    accepted, a VIP ticket nobody took). Every automatic source is a switch (`settings.options.tasks.auto`).

Who a task belongs to: `assignee_id`; an automatic one without it follows the ticket (`follow = owner` — whoever has it now; nobody →
the manager of the day) or the manager of the day (`follow = manager`). «טופל» (`resolve`) moves a task to the archive — with a ticket,
optionally closing the ticket through the normal `actions.move` (its checks stay: only the owner, the close code, the lab…).
A task is never deleted (the database refuses it, migration v9y1a3c5e7g9): «ביטול» is the archive with `outcome = cancelled`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcEvent, SvcTask, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import CLOSED, ActionError

log = logging.getLogger(__name__)

KINDS = {
    "manual": "משימה", "ticket": "משימה בקריאה", "call": "לחזור ללקוח",
    "wait": "ממתינה", "visit_late": "יציאה באיחור", "quote_late": "הצעת מחיר לא נשלחה", "quote_noanswer": "אין תשובה להצעת מחיר",
    "lab_part": "הגיע מועד החלק", "lab_stuck": "מכשיר במעבדה בלי התקדמות", "replied": "הלקוח השיב", "due": "עבר מועד היעד",
    "sla": "חריגה מ-SLA", "outbox": "עדכון ל-Priority לא עבר", "survey": "דירוג נמוך בסקר", "mention": "נדרשת תשובה",
    "transfer": "העברה ממתינה לקבלה", "vip": "קריאת VIP בלי מטפל",
    # 2nd round (owner 2026-11-28): a recurring task, and the other modules' problems (task_sources.py)
    "recurring": "משימה קבועה",
    "acronis_fail": "גיבוי Acronis נכשל", "acronis_stale": "אין גיבוי Acronis", "fw_offline": "FortiGate לא מדווח",
    "fw_firmware": "עדכון FortiOS מומלץ", "fw_vuln": "FortiOS פגיע", "domain_expiry": "רישום דומיין עומד לפוג",
    "ssl_expiry": "תעודת SSL עומדת לפוג", "m365_alert": "התראת אבטחה Microsoft 365", "missed": "שיחה שלא נענתה",
}
TICKET_AUTO_KINDS = ("wait", "visit_late", "quote_late", "quote_noanswer", "lab_part", "lab_stuck", "replied", "due", "sla", "outbox",
                     "survey", "mention", "transfer", "vip")
EXT_KINDS = cfg.TASK_EXT_KINDS
AUTO_KINDS = TICKET_AUTO_KINDS + EXT_KINDS
# why an automatic task closed by itself (its reason is gone)
GONE = {
    "wait": "הקריאה כבר לא ממתינה", "visit_late": "היציאה תוכננה / בוצעה", "quote_late": "ההצעה נשלחה או עברה שלב",
    "quote_noanswer": "התקבלה תשובה להצעה", "lab_part": "המכשיר עבר שלב במעבדה", "lab_stuck": "המכשיר עבר שלב במעבדה",
    "replied": "נשלחה תשובה ללקוח", "due": "מועד היעד שונה או שהקריאה נסגרה", "sla": "הקריאה נסגרה", "outbox": "העדכון ל-Priority עבר או בוטל",
    "survey": "", "mention": "השאלה נענתה", "transfer": "ההעברה התקבלה / נדחתה / בוטלה", "vip": "הקריאה נלקחה",
    "acronis_fail": "הגיבוי חזר לעבוד", "acronis_stale": "היה גיבוי מוצלח", "fw_offline": "הפיירוול דיווח שוב",
    "fw_firmware": "הגרסה עודכנה", "fw_vuln": "הגרסה עודכנה", "domain_expiry": "הדומיין חודש (או שההתראה בוטלה)",
    "ssl_expiry": "התעודה חודשה (או שההתראה בוטלה)", "m365_alert": "Microsoft 365 כבר לא מדווח על זה", "missed": "חזרו ללקוח (ב«שיחות»)",
}
STATUSES = tuple(cfg.TASK_STATUSES)
CHECK_MAX, CHECK_TEXT = 50, 300
OUTCOMES = {"done": "טופל", "cancelled": "בוטלה", "auto": "נסגרה אוטומטית"}
PRIORITIES = {"normal": "רגילה", "high": "גבוהה"}
REPLIED_AFTER_MIN = 30              # «הלקוח השיב» becomes a task only after half an hour without a reply
TITLE_MAX, TEXT_MAX = 300, 4000
LIST_MAX = 500
SINCE_KEY = "svc:tasks:from"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v) -> Optional[str]:
    return v.isoformat() if v else None


# ───────────────────────────── who a task belongs to ─────────────────────────────

async def duty_id(db: AsyncSession):
    from app.services.service_calls.manager import duty_of
    u = await duty_of(db)
    return u.id if u else None


def mine_cond(user_id, duty):
    """SQL: the task is `user_id`'s — assigned, or following the ticket he has, or (the manager of the day) following the manager /
    a ticket nobody has. Needs the outer join to SvcTicket."""
    conds = [SvcTask.assignee_id == user_id, SvcTask.co_assignees.any(user_id),       # «עוד אחראים» (owner 2026-12-04)
             and_(SvcTask.assignee_id.is_(None), SvcTask.follow == "owner", SvcTicket.owner_id == user_id)]
    if duty is not None and duty == user_id:
        conds.append(and_(SvcTask.assignee_id.is_(None), or_(SvcTask.follow == "manager",
                                                             and_(SvcTask.follow == "owner", SvcTicket.owner_id.is_(None)))))
    return or_(*conds)


def nobody_cond(duty):
    """SQL: the task has nobody — no assignee, and no ticket owner / manager of the day it follows."""
    parts = [SvcTask.follow == ""]
    if not duty:
        parts += [and_(SvcTask.follow == "owner", SvcTicket.owner_id.is_(None)), SvcTask.follow == "manager"]
    return and_(SvcTask.assignee_id.is_(None), or_(*parts))


def effective(k: SvcTask, t: Optional[SvcTicket], duty):
    """(user id, how) — how: '' assigned, 'owner' the ticket's owner, 'manager' the manager of the day."""
    if k.assignee_id:
        return k.assignee_id, ""
    if k.follow == "owner" and t is not None and t.owner_id:
        return t.owner_id, "owner"
    if k.follow in ("owner", "manager") and duty:
        return duty, "manager"
    return None, ""


async def may_act(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User) -> bool:
    """«טופל» / «ביטול» / «עריכה»: whose it is, who made it, the ticket's owner, a manager — or anyone who works on tickets while
    the task has nobody."""
    from app.dependencies import user_can
    from app.services.service_calls.manager import is_manager
    who, _ = effective(k, t, await duty_id(db))
    if user.id in (who, k.created_by) or user.id in (k.co_assignees or []) or (t is not None and t.owner_id == user.id):
        return True
    if user_can(user, "service_calls.work", "write") and (who is None or await is_manager(db, user)):
        return True
    return False


# ───────────────────────────── made by a person ─────────────────────────────

def _clean(title: str, description: Optional[str]) -> tuple[str, Optional[str]]:
    title = " ".join((title or "").split())
    if not title:
        raise ActionError(422, "מה המשימה?")
    if len(title) > TITLE_MAX:
        raise ActionError(422, f"הכותרת ארוכה מדי (עד {TITLE_MAX} תווים)")
    text = (description or "").strip()
    if len(text) > TEXT_MAX:
        raise ActionError(422, f"התיאור ארוך מדי (עד {TEXT_MAX} תווים)")
    return title, text or None


async def _assignee(db: AsyncSession, assignee_id) -> Optional[User]:
    if not assignee_id:
        return None
    u = await db.get(User, assignee_id)
    if u is None or not u.is_active:
        raise ActionError(422, "המשתמש לא נמצא או לא פעיל")
    return u


def _event(db: AsyncSession, k: SvcTask, user: Optional[User], kind: str, data: dict) -> None:
    if k.ticket_id:
        db.add(SvcEvent(ticket_id=k.ticket_id, kind=kind, source="portal" if user else "system", user_id=user.id if user else None,
                        data={"title": k.title[:120], **data}, at=_now()))


def history(db: AsyncSession, k: SvcTask, user: Optional[User], what: str, data: Optional[dict] = None) -> None:
    """A line of the task's history (owner 2026-11-28: «кто что менял») — kept forever, shown with the comments."""
    from app.models.service_calls import SvcTaskNote
    db.add(SvcTaskNote(task_id=k.id, kind="change", text=what[:500], data=data or {}, user_id=user.id if user else None, at=_now()))
    k.last_activity_at = _now()


def clean_checklist(items, user: Optional[User] = None, before: Optional[list] = None) -> list:
    """[{id, text, done, by, at}] — at most CHECK_MAX items; who ticked an item and when is kept from `before`."""
    import uuid as _uuid
    if not isinstance(items, list):
        raise ActionError(422, "רשימת תיוג לא תקינה")
    if len(items) > CHECK_MAX:
        raise ActionError(422, f"עד {CHECK_MAX} פריטים ברשימה")
    old = {str(i.get("id")): i for i in (before or []) if isinstance(i, dict)}
    out = []
    for it in items:
        if isinstance(it, str):
            it = {"text": it}
        if not isinstance(it, dict):
            continue
        text = " ".join(str(it.get("text") or "").split())[:CHECK_TEXT]
        if not text:
            continue
        iid = str(it.get("id") or "") or _uuid.uuid4().hex[:10]
        done = bool(it.get("done"))
        prev = old.get(iid) or {}
        if done and prev.get("done"):
            by, at = prev.get("by"), prev.get("at")
        elif done:
            by, at = (user.full_name or user.username) if user else None, _now().isoformat()
        else:
            by = at = None
        out.append({"id": iid[:20], "text": text, "done": done, "by": by, "at": at})
    return out


CO_MAX = 10          # «עוד אחראים» on one task


async def co_list(db: AsyncSession, ids, main=None) -> list:
    """«עוד אחראים» (owner 2026-12-04): active users only, each once, never the main assignee, ≤ CO_MAX."""
    out: list = []
    for i in ids or []:
        u = await _assignee(db, i)
        if u is not None and u.id != main and u.id not in out:
            out.append(u.id)
    if len(out) > CO_MAX:
        raise ActionError(422, f"עד {CO_MAX} אחראים נוספים למשימה")
    return out


async def _co_names(db: AsyncSession, ids) -> str:
    names = await _names(db, ids)
    return ", ".join(names.get(i, "") for i in ids)


async def create(db: AsyncSession, user: User, title: str, description: Optional[str] = None, assignee_id=None,
                 due_at: Optional[datetime] = None, priority: str = "normal", ticket: Optional[SvcTicket] = None, company_id=None,
                 parent: Optional[SvcTask] = None, checklist: Optional[list] = None, kind: str = "manual", status: str = "new",
                 commit: bool = True, due_mode: str = "by", co_assignee_ids=None) -> SvcTask:
    """A task made on the tasks page / the ticket card / a template / a recurring task: any active user of the portal may get it
    (owner 2026-11-28); a ticket and / or a company optional; `parent` makes it a sub-task (it takes the parent's ticket / company)."""
    title, text = _clean(title, description)
    if priority not in PRIORITIES:
        raise ActionError(422, "עדיפות לא מוכרת")
    if status not in STATUSES:
        raise ActionError(422, "עמודה לא מוכרת")
    due_mode = check_mode(due_mode, due_at)
    who = await _assignee(db, assignee_id)
    co = await co_list(db, co_assignee_ids, who.id if who else None)
    if who is None and co:                 # «עוד אחראים» without a main one — the first is the main one
        who, co = await db.get(User, co[0]), co[1:]
    if company_id and await db.get(Company, company_id) is None:
        raise ActionError(422, "החברה לא נמצאה")
    if parent is not None:
        if parent.parent_id:
            raise ActionError(422, "אפשר להוסיף תת-משימה רק למשימה ראשית")
        ticket = ticket or (await db.get(SvcTicket, parent.ticket_id) if parent.ticket_id else None)
        company_id = company_id or parent.company_id
    k = SvcTask(kind=kind, title=title, description=text, assignee_id=who.id if who else None, due_at=due_at, priority=priority,
                ticket_id=ticket.id if ticket else None, company_id=(ticket.company_id if ticket else None) or company_id,
                created_by=user.id if user else None, parent_id=parent.id if parent is not None else None, status=status,
                checklist=clean_checklist(checklist or [], user), last_activity_at=_now(), due_mode=due_mode, co_assignees=co)
    db.add(k)
    await db.flush()
    await fixed_popup(db, k, user)
    _event(db, k, user, "task_add", {**({"to": who.username} if who else {})})
    history(db, k, user, "נוצרה" + (f" ונמסרה ל{who.full_name or who.username}" if who else "")
            + (f" · עוד אחראים: {await _co_names(db, co)}" if co else ""))
    if commit:
        await db.commit()
        await notify(db, k, [who.id if who else None, *co], user)
    return k


async def notify(db: AsyncSession, k: SvcTask, ids, by: Optional[User]) -> None:
    """«מייל למי שקיבל משימה» (task_mail.py) — after the change is saved; never fails it."""
    from app.services.service_calls import task_mail
    try:
        await task_mail.assigned(db, k, [i for i in ids if i], by)
    except Exception:  # noqa: BLE001 — an e-mail problem never undoes the task
        logging.getLogger(__name__).exception("task %s: assignment e-mail", k.id)


async def edit(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, data: dict) -> SvcTask:
    if k.done_at:
        raise ActionError(409, "המשימה בארכיון — קודם «פתיחה מחדש»")
    if not await may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    if "title" in data or "description" in data:
        title, text = _clean(data.get("title", k.title), data.get("description", k.description))
        if title != k.title:
            history(db, k, user, f"הכותרת שונתה: «{k.title[:80]}» ← «{title[:80]}»")
        if text != k.description:
            history(db, k, user, "התיאור שונה")
        k.title, k.description = title, text
    given: list = []                      # who gets the task now — «מייל למי שקיבל משימה»
    if "assignee_id" in data:
        who = await _assignee(db, data["assignee_id"])
        before = k.assignee_id
        k.assignee_id = who.id if who else None
        if before != k.assignee_id:
            k.follow = "" if who else k.follow
            _event(db, k, user, "task_assign", {"to": who.username if who else ""})
            history(db, k, user, f"נמסרה ל{who.full_name or who.username}" if who else "הוסר האחראי")
            if who and who.id not in (k.co_assignees or []):
                given.append(who.id)
        if k.assignee_id in (k.co_assignees or []):          # the main one is never also «עוד»
            k.co_assignees = [i for i in k.co_assignees if i != k.assignee_id]
    if "co_assignee_ids" in data:
        before = list(k.co_assignees or [])
        co = await co_list(db, data["co_assignee_ids"], k.assignee_id)
        if co != before:
            k.co_assignees = co
            history(db, k, user, f"עוד אחראים: {await _co_names(db, co)}" if co else "הוסרו האחראים הנוספים")
            given += [i for i in co if i not in before]
    if k.assignee_id is None and k.co_assignees:        # the main one removed — the first of «עוד אחראים» is the main one now
        k.assignee_id, k.co_assignees, k.follow = k.co_assignees[0], list(k.co_assignees[1:]), ""
    if "due_at" in data or "due_mode" in data:
        due = data["due_at"] if "due_at" in data else k.due_at
        mode = check_mode(data.get("due_mode", k.due_mode), due)
        if due != k.due_at or mode != k.due_mode:
            history(db, k, user, (MODES[mode] + ": " if due else "המועד: ") + (due.astimezone(cfg.TZ).strftime("%d/%m/%Y %H:%M") if due else "בלי מועד"))
            k.escalated_at = None              # a new due — a new escalation if it is missed again
        k.due_at, k.due_mode = due, mode
        await fixed_popup(db, k, user)
    if "priority" in data:
        if data["priority"] not in PRIORITIES:
            raise ActionError(422, "עדיפות לא מוכרת")
        if data["priority"] != k.priority:
            history(db, k, user, f"עדיפות: {PRIORITIES[data['priority']]}")
        k.priority = data["priority"]
    if "status" in data:
        st = data["status"]
        if st not in STATUSES:
            raise ActionError(422, "עמודה לא מוכרת")
        if st != k.status:
            labels = (await options(db))["statuses"]
            history(db, k, user, f"הועברה ל«{labels.get(st, st)}»")
        k.status = st
    if "checklist" in data:
        k.checklist = clean_checklist(data["checklist"], user, k.checklist)
        k.last_activity_at = _now()
    await db.commit()
    if given:
        await notify(db, k, given, user)
    return k


MODES = {"by": "עד תאריך", "at": "מועד קבוע מראש"}


def check_mode(mode: Optional[str], due: Optional[datetime]) -> str:
    """'by' (until) / 'at' (at that moment — needs the date and time); no due → 'by'."""
    mode = mode or "by"
    if mode not in MODES:
        raise ActionError(422, "סוג המועד לא מוכר")
    return mode if due else "by"


async def fixed_popup(db: AsyncSession, k: SvcTask, user: Optional[User]) -> None:
    """An «מועד קבוע מראש» task pops up at its moment for whose it is (task_reminders, `auto`) — kept in step with the due."""
    from app.services.service_calls import task_reminders
    await task_reminders.sync_fixed(db, k, user)


async def resolve(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, note: str = "", close_ticket: bool = False,
                  close_code: Optional[str] = None):
    """«טופל»: to the archive. With `close_ticket` the ticket closes too — through `actions.move` (all its checks); if it may not
    close, nothing changes (409 / 422 with the reason). Returns the outbox row of the close (the caller queues the push)."""
    from app.services.service_calls import actions, sync
    if k.done_at:
        raise ActionError(409, "המשימה כבר בארכיון")
    if not await may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    note = (note or "").strip()[:TEXT_MAX]
    k.done_at, k.done_by, k.done_by_id, k.outcome, k.resolution = _now(), user.username, user.id, "done", note or None
    from app.services.service_calls import task_reminders
    await task_reminders.drop_closed(db, k.id)
    _event(db, k, user, "task_done", {**({"note": note[:200]} if note else {})})
    history(db, k, user, "טופל" + (f": {note[:300]}" if note else "") + (" (וגם הקריאה נסגרה)" if close_ticket and t is not None and t.state not in CLOSED else ""))
    out = None
    if close_ticket and t is not None and t.state not in CLOSED:
        await db.flush()
        rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
        try:
            out = await actions.move(db, t, user, t.version, "closed", rules, close_code=close_code or "solved")
        except ActionError:
            await db.rollback()
            raise
    await db.commit()
    return out


async def cancel(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, reason: str = "") -> SvcTask:
    """«ביטול» — never a delete: the archive with the reason."""
    if k.done_at:
        raise ActionError(409, "המשימה כבר בארכיון")
    if not await may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    reason = (reason or "").strip()[:TEXT_MAX]
    k.done_at, k.done_by, k.done_by_id, k.outcome, k.resolution = _now(), user.username, user.id, "cancelled", reason or None
    from app.services.service_calls import task_reminders
    await task_reminders.drop_closed(db, k.id)
    _event(db, k, user, "task_cancel", {**({"note": reason[:200]} if reason else {})})
    history(db, k, user, "בוטלה" + (f": {reason[:300]}" if reason else ""))
    await db.commit()
    return k


async def reopen(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User) -> SvcTask:
    if not k.done_at:
        raise ActionError(409, "המשימה לא בארכיון")
    if not await may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    k.done_at = k.done_by = k.done_by_id = k.outcome = None
    k.escalated_at = None
    _event(db, k, user, "task_reopen", {})
    history(db, k, user, "נפתחה מחדש")
    await fixed_popup(db, k, user)
    await db.commit()
    return k


# ───────────────────────────── made by the portal ─────────────────────────────

async def options(db: AsyncSession) -> dict:
    from app.services.service_calls import sync
    return cfg.normalize_options((await sync.get_or_create(db)).options)["tasks"]


async def ensure(db: AsyncSession, key: str, kind: str, ticket: SvcTicket, title: str, description: Optional[str] = None,
                 due_at: Optional[datetime] = None, assignee_id=None, follow: str = "owner", priority: str = "normal") -> Optional[SvcTask]:
    """An automatic task — once per `key` (also after it was done: the key carries what makes it new, e.g. the reply's time)."""
    if (await db.execute(select(SvcTask.id).where(SvcTask.source_key == key))).first():
        return None
    k = SvcTask(kind=kind, source_key=key[:120], ticket_id=ticket.id, company_id=ticket.company_id, title=title[:TITLE_MAX],
                description=(description or None) and description[:TEXT_MAX], due_at=due_at, assignee_id=assignee_id,
                follow="" if assignee_id else follow, priority=priority)
    db.add(k)
    return k


async def on_wait(db: AsyncSession, t: SvcTicket, user: Optional[User], note: Optional[str], due_mode: str = "by") -> None:
    """«המתנה» with «ממתינים ל» + the description (owner 2026-11-28): kept on the ticket and a task «ממתינה: …» with it right away
    (the sweep makes it too — for a wait from Priority, a mass action or a «פעולה מוכנה» — without a description)."""
    note = (note or "").strip()[:TEXT_MAX] or None
    t.wait_note = note
    if t.state != "waiting" or not (await options(db))["auto"]["wait"]:
        await db.commit()
        return
    k = await ensure(db, _wait_key(t), "wait", t, _wait_title(t), note, t.follow_up_at)
    if k is not None and t.follow_up_at:
        k.due_mode = check_mode(due_mode, t.follow_up_at)
    await db.commit()


def _wait_key(t: SvcTicket) -> str:
    return f"wait:{t.id}:{t.state_since.isoformat() if t.state_since else ''}"


def _wait_title(t: SvcTicket) -> str:
    return f"ממתינה: {cfg.WAIT_REASONS.get(t.wait_reason or '', 'סיבה לא צוינה')}"


def _brief(t: SvcTicket) -> str:
    return f"{t.cust_des or ''} · {t.details or ''}".strip(" ·")


async def _conditions(db: AsyncSession, kinds: set, since: datetime, now: datetime, only: Optional[Iterable[int]]) -> list[dict]:
    """What should be a task now: [{key, kind, ticket, title, description, due_at, assignee_id, follow, priority}]."""
    from app.models.service_calls import SvcLabJob, SvcMention, SvcOutbox, SvcQuote, SvcSurvey, SvcTransfer, SvcVisit
    ids = list(only) if only is not None else None

    def scope(q, col=SvcTicket.id):
        return q.where(col.in_(ids or [-1])) if ids is not None else q

    active = and_(SvcTicket.prio_active.is_(True), SvcTicket.state.notin_(CLOSED))
    today = now.astimezone(cfg.TZ).date()
    out: list[dict] = []

    def add(key, kind, t, title, description=None, due_at=None, assignee_id=None, follow="owner", priority="normal"):
        out.append({"key": key, "kind": kind, "ticket": t, "title": title, "description": description, "due_at": due_at,
                    "assignee_id": assignee_id, "follow": follow, "priority": priority})

    if kinds & {"wait", "replied", "due", "sla", "vip"}:
        for t in (await db.execute(scope(select(SvcTicket).where(active)))).scalars():
            if "wait" in kinds and t.state == "waiting":
                add(_wait_key(t), "wait", t, _wait_title(t), t.wait_note, t.follow_up_at)
            if ("replied" in kinds and t.owner_id and t.last_customer_at and t.last_customer_at >= since
                    and (not t.last_tech_at or t.last_customer_at > t.last_tech_at) and t.last_customer_at <= now - timedelta(minutes=REPLIED_AFTER_MIN)):
                add(f"replied:{t.id}:{t.last_customer_at.isoformat()}", "replied", t, f"לענות ללקוח — {t.contact_name or 'הלקוח'} השיב/ה",
                    _brief(t), priority="high" if t.vip else "normal")
            if "due" in kinds and t.due_at and since <= t.due_at <= now:
                add(f"due:{t.id}:{t.due_at.isoformat()}", "due", t, "עבר מועד היעד הפנימי", _brief(t), t.due_at)
            if "sla" in kinds:
                for target, st in (t.sla_status or {}).items():
                    if isinstance(st, dict) and st.get("breached") and not st.get("met_at") and not st.get("final"):
                        at = st.get("due_at")
                        if at and datetime.fromisoformat(at) >= since:
                            add(f"sla:{t.id}:{target}:{at}", "sla", t, f"חריגה מ-SLA — {cfg.SLA_TARGETS.get(target, target)}", _brief(t),
                                priority="high")
            if "vip" in kinds and t.vip and not t.owner_id and t.state == "unassigned" and t.started_at and t.started_at >= since:
                add(f"vip:{t.id}", "vip", t, "קריאת VIP בלי מטפל — לשבץ", _brief(t), follow="manager", priority="high")
    if "visit_late" in kinds:
        for v, t in (await db.execute(scope(select(SvcVisit, SvcTicket).join(SvcTicket, SvcTicket.id == SvcVisit.ticket_id)
                                            .where(active, SvcTicket.state == "onsite", SvcVisit.status.in_(("pool", "planned")))))).all():
            if v.status == "pool" and v.due_date and v.due_date < today:
                add(f"visit_late:{v.id}:pool:{v.due_date.isoformat()}", "visit_late", t, f"לתכנן יציאה — עבר «עד תאריך» {v.due_date.strftime('%d/%m')}",
                    " · ".join(x for x in (v.address, v.what) if x) or _brief(t), follow="manager")
            if v.status == "planned" and v.trip_date and v.trip_date < today and not v.left_at:
                add(f"visit_late:{v.id}:planned:{v.trip_date.isoformat()}", "visit_late", t, f"יציאה מ-{v.trip_date.strftime('%d/%m')} לא סוכמה",
                    v.address or _brief(t), assignee_id=v.technician_id)
    if kinds & {"quote_late", "quote_noanswer"}:
        for q, t in (await db.execute(scope(select(SvcQuote, SvcTicket).join(SvcTicket, SvcTicket.id == SvcQuote.ticket_id)
                                            .where(active, SvcTicket.state == "quote", SvcQuote.step.in_(("prepare", "sent")))))).all():
            if "quote_late" in kinds and q.step == "prepare" and q.due_date and q.due_date < today:
                add(f"quote_late:{q.id}:{q.due_date.isoformat()}", "quote_late", t, f"לשלוח הצעת מחיר — עבר «לשלוח עד» {q.due_date.strftime('%d/%m')}",
                    q.description or _brief(t), assignee_id=q.preparer_id)
            if "quote_noanswer" in kinds and q.step == "sent" and q.sent_at and q.sent_at < now - timedelta(days=cfg.QUOTE_NO_ANSWER_DAYS):
                add(f"quote_noanswer:{q.id}:{q.sent_at.isoformat()}", "quote_noanswer", t, "לברר עם הלקוח — אין תשובה להצעת המחיר",
                    " · ".join(x for x in (q.prio_number, q.description) if x) or _brief(t))
    if kinds & {"lab_part", "lab_stuck"}:
        for j, t in (await db.execute(scope(select(SvcLabJob, SvcTicket).join(SvcTicket, SvcTicket.id == SvcLabJob.ticket_id)
                                            .where(active, SvcTicket.state == "lab", SvcLabJob.step.not_in(("returned", "out")))))).all():
            if "lab_part" in kinds and j.step == "waiting_parts" and j.part_eta and j.part_eta <= today:
                add(f"lab_part:{j.id}:{j.part_eta.isoformat()}", "lab_part", t, "לבדוק אם החלק הגיע", j.part or _brief(t))
            elif ("lab_stuck" in kinds and j.step not in ("waiting_parts", "ready") and j.step_since
                  and j.step_since < now - timedelta(days=cfg.LAB_STUCK_DAYS)):
                add(f"lab_stuck:{j.id}:{j.step}:{j.step_since.isoformat()}", "lab_stuck", t,
                    f"מכשיר במעבדה בלי התקדמות — «{cfg.LAB_STEPS.get(j.step, j.step)}»", _brief(t))
    if "outbox" in kinds:
        for o, t in (await db.execute(scope(select(SvcOutbox, SvcTicket).join(SvcTicket, SvcTicket.id == SvcOutbox.ticket_id)
                                            .where(SvcOutbox.state.in_(("failed", "conflict")), SvcOutbox.created_at >= since)))).all():
            add(f"outbox:{o.id}", "outbox", t, "עדכון ל-Priority לא עבר — לבדוק ב«עדכונים ל-Priority»", (o.error or "")[:500] or _brief(t),
                assignee_id=o.created_by, priority="high")
    if "survey" in kinds:
        for sv, t in (await db.execute(scope(select(SvcSurvey, SvcTicket).join(SvcTicket, SvcTicket.id == SvcSurvey.ticket_id)
                                             .where(SvcSurvey.rating <= 3, SvcSurvey.answered_at >= since)))).all():
            add(f"survey:{sv.id}", "survey", t, f"לחזור ללקוח — דירוג {sv.rating}/5 בסקר", sv.comment or _brief(t), priority="high")
    if "mention" in kinds:
        for m, t in (await db.execute(scope(select(SvcMention, SvcTicket).join(SvcTicket, SvcTicket.id == SvcMention.ticket_id)
                                            .where(SvcMention.state == "open", SvcMention.kind == "answer", SvcMention.created_at >= since)))).all():
            add(f"mention:{m.id}", "mention", t, "לענות לשאלה בהערה הפנימית", _brief(t), m.due_at, assignee_id=m.to_id)
    if "transfer" in kinds:
        for tr, t in (await db.execute(scope(select(SvcTransfer, SvcTicket).join(SvcTicket, SvcTicket.id == SvcTransfer.ticket_id)
                                             .where(SvcTransfer.state == "pending", SvcTransfer.created_at >= since)))).all():
            add(f"transfer:{tr.id}", "transfer", t, "לקבל או לדחות את ההעברה", tr.reason, assignee_id=tr.to_id)
    return out


async def sweep(db: AsyncSession, now: Optional[datetime] = None, since: Optional[datetime] = None,
                only: Optional[Iterable[int]] = None, companies: Optional[Iterable] = None) -> dict:
    """The tick: make the automatic tasks that are missing, close the ones whose reason is gone. `since` — a notification older than
    it is not made a task (the first run would bring back months of old ones); route lateness and the other modules' current
    problems are always current. Tests pass `only` (their ticket ids) and / or `companies` (their company ids, for the other
    modules' tasks) — never the server's real data; with `only` alone the other modules are not looked at."""
    from app.services.service_calls import task_sources
    now = now or _now()
    opt = await options(db)
    kinds = {k for k, on in opt["auto"].items() if on}
    since = since or await _since(now)
    tickets_on = only is not None or companies is None        # a test with `companies` alone never looks at the server's tickets
    ext = only is None or companies is not None
    found = await _conditions(db, kinds & set(TICKET_AUTO_KINDS), since, now, only) if tickets_on else []
    if ext:
        found += await task_sources.conditions(db, kinds & set(EXT_KINDS), opt["sources"], since, now, companies)
    keys = {c["key"][:120] for c in found}
    have: set = set()
    kl = list(keys)
    for i in range(0, len(kl), 1000):                 # one query per 1000 keys, not one per reason
        have |= {x for (x,) in (await db.execute(select(SvcTask.source_key).where(SvcTask.source_key.in_(kl[i:i + 1000])))).all()}
    active = await _active_ids(db, {c["assignee_id"] for c in found if c.get("assignee_id")})
    made = 0
    for c in found:
        if c["key"][:120] in have:
            continue
        have.add(c["key"][:120])
        t = c.get("ticket")
        who = c["assignee_id"] if c.get("assignee_id") in active else None
        db.add(SvcTask(kind=c["kind"], source_key=c["key"][:120], ticket_id=t.id if t is not None else None,
                       company_id=t.company_id if t is not None else c.get("company_id"), title=c["title"][:TITLE_MAX],
                       description=(c["description"] or None) and c["description"][:TEXT_MAX], due_at=c["due_at"],
                       assignee_id=who, follow="" if who else c["follow"], priority=c["priority"], call_id=c.get("call_id"),
                       last_activity_at=now))
        made += 1
    # close the automatic tasks whose reason is gone (a switched-off source too) — the archive keeps them
    q = select(SvcTask).where(SvcTask.done_at.is_(None), SvcTask.kind.in_(AUTO_KINDS), SvcTask.kind != "survey", SvcTask.source_key.isnot(None))
    if only is not None or companies is not None:
        parts = []
        if only is not None:
            parts.append(and_(SvcTask.kind.in_(TICKET_AUTO_KINDS), SvcTask.ticket_id.in_(list(only) or [-1])))
        if companies is not None:
            parts.append(and_(SvcTask.kind.in_(EXT_KINDS), SvcTask.company_id.in_(list(companies) or [None])))
        q = q.where(or_(*parts))
    closed = 0
    for k in (await db.execute(q)).scalars():
        if k.source_key not in keys:
            why = (GONE.get(k.kind) or "הסיבה כבר לא קיימת") if k.kind in kinds else "המשימות האוטומטיות מהסוג הזה כובו בהגדרות"
            k.done_at, k.outcome, k.resolution, k.done_by = now, "auto", why, "המערכת"
            closed += 1
    # a closed ticket: its survey task stays (it is about after the close); its other automatic tasks were closed above
    await db.commit()
    return {"made": made, "closed": closed}


async def _active_ids(db: AsyncSession, ids: set) -> set:
    ids = {i for i in ids if i}
    if not ids:
        return set()
    return {u for (u,) in (await db.execute(select(User.id).where(User.id.in_(list(ids)), User.is_active.is_(True)))).all()}


async def _since(now: datetime) -> datetime:
    """When the module began on this server (Redis `svc:tasks:from`, set by the first sweep); without Redis — the last day."""
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
        v = r.get(SINCE_KEY)
        if v:
            return datetime.fromisoformat(v.decode() if isinstance(v, bytes) else v)
        r.set(SINCE_KEY, now.isoformat())
        return now
    except Exception:            # never fails the tick
        return now - timedelta(days=1)


# ───────────────────────────── the list ─────────────────────────────

SCOPES = ("mine", "open", "nobody", "created", "late", "archive")


async def listing(db: AsyncSession, user: User, scope: str = "mine", kind: str = "", assignee=None, q: str = "", all_rights: bool = True,
                  ticket_id: Optional[int] = None, company_id=None, parent_id: Optional[int] = None) -> dict:
    """The tasks page. Without «קריאות שירות» rights (`all_rights` false) a user sees only his own and the ones he made."""
    from app.services.service_calls.manager import is_manager
    now = _now()
    duty = await duty_id(db)
    base = select(SvcTask, SvcTicket, Company.name).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id).outerjoin(Company, Company.id == SvcTask.company_id)
    own = or_(mine_cond(user.id, duty), SvcTask.created_by == user.id)
    if not all_rights:
        base = base.where(own)
    opened = SvcTask.done_at.is_(None)
    conds = {"mine": and_(opened, mine_cond(user.id, duty)), "open": opened, "nobody": and_(opened, nobody_cond(duty)),
             "created": and_(opened, SvcTask.created_by == user.id), "late": and_(opened, SvcTask.due_at < now), "archive": SvcTask.done_at.isnot(None)}
    counts = {}
    for name, c in conds.items():
        if name == "archive":
            continue
        cq = select(func.count()).select_from(SvcTask).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id).where(c)
        counts[name] = (await db.execute(cq.where(own) if not all_rights else cq)).scalar() or 0
    qq = base.where(conds.get(scope, conds["mine"]))
    if kind:
        qq = qq.where(SvcTask.kind == kind)
    if ticket_id:
        qq = qq.where(SvcTask.ticket_id == ticket_id)
    if company_id:
        qq = qq.where(SvcTask.company_id == company_id)
    if parent_id:
        qq = qq.where(SvcTask.parent_id == parent_id)
    if assignee:
        qq = qq.where(mine_cond(assignee, duty))
    if q.strip():
        like = f"%{q.strip()}%"
        qq = qq.where(or_(SvcTask.title.ilike(like), SvcTask.description.ilike(like), SvcTicket.docno.ilike(like), Company.name.ilike(like),
                          SvcTicket.cust_des.ilike(like)))
    order = (SvcTask.done_at.desc(),) if scope == "archive" else (SvcTask.priority.desc(), SvcTask.due_at.asc().nullslast(), SvcTask.created_at.desc())
    rows = (await db.execute(qq.order_by(*order).limit(LIST_MAX))).all()
    names = await _names(db, {x for k, t, _ in rows for x in (k.assignee_id, k.created_by, k.done_by_id, t.owner_id if t else None, duty) if x})
    manager = await is_manager(db, user)
    subs = await sub_counts(db, [k.id for k, _, _ in rows])

    def can_of(k, t, who):
        return user.id in (who, k.created_by) or (t is not None and t.owner_id == user.id) or manager or (who is None and all_rights)

    items = []
    for k, t, cname in rows:
        who, how = effective(k, t, duty)
        items.append(row(k, t, cname, names, who, how, now, can=can_of(k, t, who), subs=subs))
    # 3rd round (owner 2026-11-28): a main task carries its sub-tasks (all of them, whatever the tab) — the list shows them under it
    children: dict = {}
    parents = [x["id"] for x in items if not x["parent_id"] and x["subtasks"]]
    if parents and all_rights:
        crows = (await db.execute(base.where(SvcTask.parent_id.in_(parents))
                                  .order_by(SvcTask.done_at.isnot(None), SvcTask.created_at))).all()
        cnames = await _names(db, {x for k, t, _ in crows for x in (k.assignee_id, k.created_by, k.done_by_id, t.owner_id if t else None, duty) if x})
        for k, t, cname in crows:
            who, how = effective(k, t, duty)
            children.setdefault(k.parent_id, []).append(row(k, t, cname, cnames, who, how, now, can=can_of(k, t, who)))
    await decorate(db, items + [c for cs in children.values() for c in cs])
    for x in items:
        x["children"] = children.get(x["id"], [])
    opt = await options(db)
    return {"items": items, "counts": counts, "kinds": KINDS, "outcomes": OUTCOMES, "priorities": PRIORITIES, "scope": scope,
            "limit": LIST_MAX, "close_codes": cfg.CLOSE_CODES, "statuses": opt["statuses"], "features": opt["features"]}


# where a task of another module is looked at (the company's «תיק לקוח» tab; the calls journal)
LINK_TAB = {"acronis_fail": "acronis", "acronis_stale": "acronis", "fw_offline": "firewall", "fw_firmware": "firewall", "fw_vuln": "firewall",
            "domain_expiry": "domains", "ssl_expiry": "domains", "m365_alert": "m365"}


def _link(k: SvcTask) -> Optional[dict]:
    if k.kind == "missed":
        return {"to": "/telephony", "label": "פתיחה ב«שיחות»"}
    tab = LINK_TAB.get(k.kind)
    if tab and k.company_id:
        return {"to": f"/portfolio/{k.company_id}/{tab}", "label": "פתיחה בתיק הלקוח"}
    return None


def row(k: SvcTask, t: Optional[SvcTicket], cname: Optional[str], names: dict, who, how: str, now: datetime, can: bool = False,
        subs: Optional[dict] = None) -> dict:
    cl = k.checklist or []
    sub = (subs or {}).get(k.id) or {}
    return {"status": k.status or "new", "parent_id": k.parent_id, "parent": None, "reminder": None, "checklist": cl, "due_mode": k.due_mode or "by",
            "checklist_done": sum(1 for i in cl if i.get("done")), "subtasks": sub.get("all", 0), "subtasks_open": sub.get("open", 0),
            "escalated_at": _iso(k.escalated_at), "recurrence_id": k.recurrence_id, "link": _link(k), "call_id": None,
            "id": k.id, "kind": k.kind, "kind_label": KINDS.get(k.kind, k.kind), "auto": k.kind in AUTO_KINDS, "title": k.title,
            "description": k.description, "priority": k.priority, "due_at": _iso(k.due_at), "late": bool(k.due_at and not k.done_at and k.due_at < now),
            "assignee_id": str(who) if who else None, "assignee": names.get(who), "assignee_how": how, "assigned_id": str(k.assignee_id) if k.assignee_id else None,
            "co_assignees": [{"id": str(i), "name": names.get(i)} for i in (k.co_assignees or [])],      # names: `decorate`
            "created_by": names.get(k.created_by) or ("המערכת" if k.kind in AUTO_KINDS else None), "created_at": _iso(k.created_at),
            "done_at": _iso(k.done_at), "done_by": names.get(k.done_by_id) or k.done_by, "outcome": k.outcome, "outcome_label": OUTCOMES.get(k.outcome or ""),
            "resolution": k.resolution, "required": k.required, "company": cname, "company_id": str(k.company_id) if k.company_id else None,
            "ticket": ({"docno": t.docno, "details": t.details, "state": t.state, "state_label": cfg.label_of(t), "closed": t.state in CLOSED,
                        "company": t.cust_des} if t is not None else None),
            "can": can}


async def decorate(db: AsyncSession, items: list) -> list:
    """Rows → + `reminder` (the one still to come) and `parent` ({id, title} of a sub-task's main task) — two queries for all."""
    from app.services.service_calls import task_reminders
    rems = await task_reminders.active_for(db, [x["id"] for x in items])
    co = {c["id"] for x in items for c in x.get("co_assignees") or [] if not c.get("name")}
    if co:
        cn = {str(i): n for i, n in (await _names(db, [UUID(c) for c in co])).items()}
        for x in items:
            for c in x.get("co_assignees") or []:
                c["name"] = c["name"] or cn.get(c["id"])
    pids = {x["parent_id"] for x in items if x.get("parent_id")}
    titles = {k.id: k.title for k in (await db.execute(select(SvcTask).where(SvcTask.id.in_(pids)))).scalars()} if pids else {}
    for x in items:
        x["reminder"] = rems.get(x["id"])
        x["parent"] = {"id": x["parent_id"], "title": titles.get(x["parent_id"], "")} if x.get("parent_id") else None
    return items


async def sub_counts(db: AsyncSession, ids) -> dict:
    """task id → {all, open} of its sub-tasks (one query)."""
    ids = [i for i in ids if i]
    if not ids:
        return {}
    q = (select(SvcTask.parent_id, func.count(), func.count().filter(SvcTask.done_at.is_(None)))
         .where(SvcTask.parent_id.in_(ids)).group_by(SvcTask.parent_id))
    return {p: {"all": a, "open": o} for p, a, o in (await db.execute(q)).all()}


async def _names(db: AsyncSession, ids) -> dict:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()}


async def get(db: AsyncSession, kid: int) -> tuple[SvcTask, Optional[SvcTicket]]:
    k = await db.get(SvcTask, kid)
    if k is None:
        raise ActionError(404, "המשימה לא נמצאה")
    return k, (await db.get(SvcTicket, k.ticket_id) if k.ticket_id else None)


async def people(db: AsyncSession) -> list[dict]:
    """Every active user of the portal (owner 2026-11-28: a task may go to anyone) — `access`: whether he can open «קריאות שירות»
    (without it he sees his tasks on the tasks page and in the bell only)."""
    from sqlalchemy.orm import selectinload
    from app.dependencies import user_can
    users = (await db.execute(select(User).options(selectinload(User.group)).where(User.is_active.is_(True))
                              .order_by(func.coalesce(func.nullif(User.full_name, ""), User.username)))).scalars().all()
    return [{"id": str(u.id), "name": u.full_name or u.username, "access": user_can(u, "service_calls.work", "read")} for u in users]


async def my_open(db: AsyncSession, user: User, limit: int = 100) -> list[dict]:
    """«היום שלי» → «המשימות שלי»: my open tasks (assigned, of my tickets, the manager's)."""
    now = _now()
    duty = await duty_id(db)
    rows = (await db.execute(select(SvcTask, SvcTicket, Company.name).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id)
                             .outerjoin(Company, Company.id == SvcTask.company_id)
                             .where(SvcTask.done_at.is_(None), mine_cond(user.id, duty))
                             .order_by(SvcTask.priority.desc(), SvcTask.due_at.asc().nullslast(), SvcTask.created_at.desc()).limit(limit))).all()
    names = await _names(db, {x for k, t, _ in rows for x in (k.assignee_id, k.created_by, t.owner_id if t else None, duty) if x})
    subs = await sub_counts(db, [k.id for k, _, _ in rows])
    out = []
    for k, t, cname in rows:
        who, how = effective(k, t, duty)
        out.append(row(k, t, cname, names, who, how, now, can=True, subs=subs))
    return await decorate(db, out)
