"""«מייל למי שקיבל משימה» (owner 2026-12-04): when a task is given to a person by someone else — a new task, a change of «למי»,
«עוד אחראים», a sub-task made with the task — that person gets an e-mail with the task, its ticket / customer, the due and a link.
Only while `options.tasks.mail.enabled` (off by default — keep it off on dev); the tasks a recurring task makes by itself only with
`.recurring`. Never to the one who did it, never to an inactive user or one without an e-mail; through the system SMTP only
(`task_digest._send`, «דואר יוצא» USAGE `svc_tasks`). A failed e-mail is logged and never fails the change. Tests replace
`task_digest._send`."""
from __future__ import annotations

import html
import logging
from typing import Iterable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcTask, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import task_digest, tasks

log = logging.getLogger(__name__)


async def assigned(db: AsyncSession, k: SvcTask, user_ids: Iterable, by: Optional[User]) -> int:
    """E-mail `user_ids` (the people `k` was just given to); returns how many e-mails went out."""
    opt = (await tasks.options(db)).get("mail") or {}
    if not opt.get("enabled") or (by is None and not (k.kind == "recurring" and opt.get("recurring"))):
        return 0
    ids = [u for u in dict.fromkeys(user_ids) if u and (by is None or u != by.id)]
    if not ids:
        return 0
    t = await db.get(SvcTicket, k.ticket_id) if k.ticket_id else None
    co = await db.get(Company, k.company_id) if k.company_id else None
    portal = await task_digest._portal(db)
    by_name = (by.full_name or by.username) if by is not None else "משימה חוזרת"
    due = k.due_at.astimezone(cfg.TZ).strftime("%d/%m/%Y %H:%M") if k.due_at else ""
    lines = [f"<p><b>{html.escape(k.title)}</b></p>"]
    if k.description:
        lines.append(f"<p style='white-space:pre-wrap'>{html.escape(k.description[:2000])}</p>")
    facts = [("נמסרה על ידי", by_name), ("קריאה", f"{t.docno} — {t.details or ''}" if t is not None else ""),
             ("לקוח", (co.name if co else None) or (t.cust_des if t is not None else "") or ""),
             (tasks.MODES.get(k.due_mode or "by", "מועד"), due), ("עדיפות", "גבוהה" if k.priority == "high" else "")]
    lines.append("".join(f"<div>{html.escape(a)}: {html.escape(b)}</div>" for a, b in facts if b))
    if portal:
        lines.append(f"<p><a href='{html.escape(portal)}/service-calls/tasks?open={k.id}'>פתיחת המשימה בפורטל</a></p>")
    body = (f"<div dir='rtl' style='font-family:Arial,sans-serif;font-size:14px;color:#1e293b'><h2 style='font-size:18px'>קיבלת משימה</h2>"
            f"{''.join(lines)}<p style='color:#94a3b8;font-size:12px'>המייל נשלח כי המשימה נמסרה אליך בפורטל.</p></div>")
    sent = 0
    for uid in ids:
        u = await db.get(User, uid)
        if u is None or not u.is_active or not u.email:
            continue
        ok, err = await task_digest._send(db, u.email, f"משימה חדשה אליך: {k.title[:80]}", body)
        if ok:
            sent += 1
        else:
            log.warning("task %s: the assignment e-mail to %s was not sent: %s", k.id, u.username, err)
    return sent
