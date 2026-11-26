"""
Checklists and «פעולות מוכנות» (CONCEPT.md §9 Т15 / Т20, stage 2f).
* A checklist (`svc_checklists`, or the list items of a company's «נהלי עבודה» procedure) becomes tasks of the ticket — the person sees
  the items and may drop / mark them before adding; a required item blocks «נסגרה» like any required task. A procedure is offered only
  to who may read «נהלי עבודה» and only the ticket's own company's procedures and its main company's (`company_tree`, 2026-11-26).
* A «פעולה מוכנה» (`svc_action_templates`) only FILLS a form — a reply (the reply-template placeholders), a wait (reason + hours),
  a task and a checklist; the technician edits it and presses «ביצוע». `apply` runs the parts through the same single functions as
  the card: the wait first (version check — nothing else runs when it fails), then the reply (the outbox), then the tasks.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcActionTemplate, SvcChecklist, SvcEvent, SvcTask, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

MAX_ITEMS = 50
HOURS_MAX = 24 * 60          # 60 days


def normalize_items(items) -> list[dict]:
    out: list[dict] = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str):
            it = {"text": it}
        if not isinstance(it, dict):
            continue
        text = re.sub(r"\s+", " ", str(it.get("text") or "")).strip()[:300]
        if text:
            out.append({"text": text, "required": bool(it.get("required"))})
    return out[:MAX_ITEMS]


def procedure_items(html: Optional[str]) -> list[str]:
    """The list items (<li>) of a procedure's text, plain; none → [] (the caller offers «לעבור על הנוהל»)."""
    from app.services.service_calls.body import plain
    items = []
    for m in re.finditer(r"(?is)<li[^>]*>(.*?)</li>", html or ""):
        text = re.sub(r"\s+", " ", plain(m.group(1))).strip()
        if text:
            items.append(text[:300])
    return items[:MAX_ITEMS]


def check_checklist(title: str, items) -> list[dict]:
    if not (title or "").strip():
        raise ActionError(422, "שם — חובה")
    norm = normalize_items(items)
    if not norm:
        raise ActionError(422, "לפחות סעיף אחד")
    return norm


async def add_checklist(db: AsyncSession, t: SvcTicket, user: User, title: str, items, assignee: Optional[User] = None) -> int:
    norm = normalize_items(items)
    if not norm:
        raise ActionError(422, "לא נבחר אף סעיף")
    if assignee is not None and not assignee.is_active:
        raise ActionError(422, "המשתמש לא פעיל")
    for it in norm:
        db.add(SvcTask(ticket_id=t.id, title=it["text"], assignee_id=assignee.id if assignee else None, required=it["required"], created_by=user.id))
    db.add(SvcEvent(ticket_id=t.id, kind="checklist_add", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"title": (title or "").strip()[:120], "items": len(norm)}))
    await db.commit()
    return len(norm)


def check_action(body: dict) -> dict:
    title = (body.get("title") or "").strip()
    if not title:
        raise ActionError(422, "שם — חובה")
    out = {"title": title[:120], "reply": (body.get("reply") or "").strip() or None, "wait_reason": body.get("wait_reason") or None,
           "task_title": (body.get("task_title") or "").strip()[:300] or None, "checklist_id": body.get("checklist_id") or None,
           "active": bool(body.get("active", True))}
    if out["reply"]:
        from app.services.service_calls.work import check_template
        check_template(title, out["reply"])
    if out["wait_reason"] and out["wait_reason"] not in cfg.WAIT_REASONS:
        raise ActionError(422, "סיבת המתנה לא מוכרת")
    for k in ("wait_hours", "task_hours"):
        v = body.get(k)
        if v in (None, ""):
            out[k] = None
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ActionError(422, "מספר שעות לא תקין")
        if not 1 <= n <= HOURS_MAX:
            raise ActionError(422, f"שעות: בין 1 ל-{HOURS_MAX}")
        out[k] = n
    if out["wait_reason"] and not out["wait_hours"]:
        raise ActionError(422, "המתנה — כמה שעות?")
    if not (out["reply"] or out["wait_reason"] or out["task_title"] or out["checklist_id"]):
        raise ActionError(422, "פעולה מוכנה צריכה לפחות חלק אחד: תשובה, המתנה, משימה או צ'ק-ליסט")
    return out


async def prepared(db: AsyncSession, t: SvcTicket, company: Optional[str], user: User, now: Optional[datetime] = None) -> list[dict]:
    """The active «פעולות מוכנות» filled for this ticket — what the form shows before the person edits it."""
    from app.services.service_calls.work import render
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(select(SvcActionTemplate).where(SvcActionTemplate.active.is_(True)).order_by(SvcActionTemplate.title))).scalars().all()
    lists = {c.id: c for c in (await db.execute(select(SvcChecklist).where(SvcChecklist.id.in_({a.checklist_id for a in rows if a.checklist_id})))).scalars()} if rows else {}
    out = []
    for a in rows:
        cl = lists.get(a.checklist_id)
        out.append({"id": a.id, "title": a.title, "reply": render(a.reply, t, company, user) if a.reply else "",
                    "wait_reason": a.wait_reason, "follow_up_at": (now + timedelta(hours=a.wait_hours)).isoformat() if a.wait_reason and a.wait_hours else None,
                    "task_title": a.task_title or "", "task_due_at": (now + timedelta(hours=a.task_hours)).isoformat() if a.task_title and a.task_hours else None,
                    "checklist": {"id": cl.id, "title": cl.title, "items": normalize_items(cl.items)} if cl and cl.active else None})
    return out


async def apply(db: AsyncSession, t: SvcTicket, user: User, version: int, rules: dict, *, reply: str = "", wait_reason: Optional[str] = None,
                follow_up_at: Optional[datetime] = None, task_title: str = "", task_due_at: Optional[datetime] = None,
                checklist_title: str = "", checklist_items=None, title: str = "") -> list:
    """Run the edited form. Returns the outbox rows made (for the push)."""
    from app.services.service_calls import actions, work
    if t.owner_id != user.id:
        raise ActionError(409, "קודם לוקחים את הקריאה («קח אליי»)")
    reply, task_title = (reply or "").strip(), (task_title or "").strip()
    items = normalize_items(checklist_items)
    if not (reply or wait_reason or task_title or items):
        raise ActionError(422, "אין מה לבצע")
    if reply and not t.prio_active:
        raise ActionError(409, "הקריאה לא פעילה ב-Priority")
    if len(reply) > actions.MAX_TEXT:
        raise ActionError(422, f"התשובה ארוכה מדי (עד {actions.MAX_TEXT} תווים)")
    outs = []
    if wait_reason:                                    # first: the version check — nothing else runs when it fails
        outs.append(await actions.move(db, t, user, version, "waiting", rules, wait_reason=wait_reason, follow_up_at=follow_up_at))
        await db.refresh(t)
    if reply:
        msg = await actions.reply(db, t, user, reply)
        outs.append(msg.outbox_id)
    if task_title:
        await work.add_task(db, t, user, task_title, None, task_due_at, False)
    if items:
        await add_checklist(db, t, user, checklist_title, items)
    db.add(SvcEvent(ticket_id=t.id, kind="action_template", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"title": (title or "").strip()[:120]}))
    await db.commit()
    return [o for o in outs if o is not None]
