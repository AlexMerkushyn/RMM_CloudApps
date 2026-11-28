"""«משימות» by e-mail and escalation (owner 2026-11-28, 2nd round) — both from our DB only, through the system SMTP (`system_mail`
USAGE «svc_tasks»), both off by default (`options.tasks.digest` / `.escalation`; keep them off on dev):

* the morning e-mail «המשימות שלך»: at the chosen hour (Israel) on the chosen days, once a day (Redis `svc:tasks:digest:<date>`),
  to every active user with an e-mail who did not turn it off («המייל היומי שלי», `svc_task_prefs`) — his open tasks that are
  late / due today / new (given to him in the last day); nothing to say → no e-mail (`skip_empty`);
* escalation: an open task `hours` after its due, once (`escalated_at`; a new due or a reopen allows it again) — to the manager of
  the day or a chosen user: `reassign` gives it to him, otherwise he is told (the bell, and an e-mail when `email`). Only tasks
  whose due passed after the module began (`tasks._since`) — the first run never escalates months of old ones.
Tests replace `_send` and pass `only` (their user / task ids) — never mail real users.
"""
from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcTask, SvcTaskPref, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import tasks

log = logging.getLogger(__name__)
DIGEST_KEY = "svc:tasks:digest:"


async def _send(db: AsyncSession, to: str, subject: str, body: str) -> tuple[bool, Optional[str]]:
    from app.services import system_mail
    from app.services.domain_email_service import send_html
    try:
        return await send_html(await system_mail.system_smtp(db), [to], subject, body)
    except Exception as e:  # noqa: BLE001 — no SMTP: logged, never fails the tick
        return False, str(e)


async def _portal(db: AsyncSession) -> str:
    from app.routers.internal_kms import _portal_url
    try:
        return await _portal_url(db)
    except Exception:  # noqa: BLE001
        return ""


def _wrap(title: str, inner: str, portal: str) -> str:
    link = f"<p><a href='{html.escape(portal)}/service-calls/tasks'>לכל המשימות בפורטל</a></p>" if portal else ""
    return (f"<div dir='rtl' style='font-family:Arial,sans-serif;font-size:14px;color:#1e293b'><h2 style='font-size:18px'>{html.escape(title)}</h2>"
            f"{inner}{link}<p style='color:#94a3b8;font-size:12px'>אפשר לכבות את המייל היומי בדף «משימות» → «המייל היומי שלי».</p></div>")


def _table(rows: list[tuple[SvcTask, Optional[SvcTicket], Optional[str]]], portal: str) -> str:
    out = ["<table style='border-collapse:collapse;width:100%'>"]
    for k, t, cname in rows:
        due = k.due_at.astimezone(cfg.TZ).strftime("%d/%m %H:%M") if k.due_at else ""
        ref = f"{t.docno} · " if t is not None else ""
        title = html.escape(k.title)
        if portal:
            title = f"<a href='{html.escape(portal)}/service-calls/tasks?open={k.id}'>{title}</a>"
        out.append(f"<tr><td style='padding:6px;border-bottom:1px solid #e2e8f0'>{title}<div style='color:#64748b;font-size:12px'>"
                   f"{html.escape(ref + (cname or ''))}</div></td><td style='padding:6px;border-bottom:1px solid #e2e8f0;white-space:nowrap;"
                   f"color:{'#c62828' if k.due_at and k.due_at < tasks._now() else '#334155'}'>{due}</td></tr>")
    out.append("</table>")
    return "".join(out)


async def digest_due(now: datetime, opt: dict) -> bool:
    """Whether the morning e-mail goes now — the hour came on a chosen day and it did not go today (Redis, once)."""
    d = opt["digest"]
    local = now.astimezone(cfg.TZ)
    if not d["enabled"] or local.hour < d["hour"] or ((local.weekday() + 1) % 7) not in d["days"]:
        return False
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
        return bool(r.set(DIGEST_KEY + local.date().isoformat(), "1", nx=True, ex=3 * 24 * 3600))
    except Exception:  # noqa: BLE001 — without Redis no e-mail (never twice)
        return False


async def digest(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list] = None, force: bool = False) -> dict:
    """Send the morning e-mail (the tick, when `digest_due`; `force` — a test / the settings' «שליחה לדוגמה» to `only`)."""
    now = now or tasks._now()
    opt = await tasks.options(db)
    if not force and not await digest_due(now, opt):
        return {"sent": 0, "skipped": "not_due"}
    d = opt["digest"]
    duty = await tasks.duty_id(db)
    off = {u for (u,) in (await db.execute(select(SvcTaskPref.user_id).where(SvcTaskPref.digest.is_(False)))).all()}
    q = select(User).where(User.is_active.is_(True), User.email.isnot(None), User.email != "")
    if only is not None:
        q = q.where(User.id.in_(only or [None]))
    portal = await _portal(db)
    local_day = now.astimezone(cfg.TZ).date()
    sent = failed = 0
    for u in (await db.execute(q)).scalars().all():
        if u.id in off and not force:
            continue
        rows = (await db.execute(select(SvcTask, SvcTicket, Company.name).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id)
                                 .outerjoin(Company, Company.id == SvcTask.company_id)
                                 .where(SvcTask.done_at.is_(None), tasks.mine_cond(u.id, duty))
                                 .order_by(SvcTask.due_at.asc().nullslast()).limit(200))).all()
        late = [r for r in rows if r[0].due_at and r[0].due_at < now] if d["late"] else []
        today = [r for r in rows if r[0].due_at and r[0].due_at >= now and r[0].due_at.astimezone(cfg.TZ).date() == local_day] if d["today"] else []
        new = [r for r in rows if r[0].created_at and r[0].created_at >= now - timedelta(days=1) and r[0].created_by != u.id
               and r not in late and r not in today] if d["new"] else []
        if not (late or today or new) and d["skip_empty"]:
            continue
        parts = []
        for label, lst in (("באיחור", late), ("להיום", today), ("חדשות בשבילך", new)):
            if lst:
                parts.append(f"<h3 style='font-size:15px;margin:16px 0 6px'>{label} ({len(lst)})</h3>{_table(lst, portal)}")
        if not parts:
            parts.append("<p>אין לך משימות פתוחות להיום.</p>")
        ok, _err = await _send(db, u.email, f"המשימות שלך להיום — {len(late)} באיחור, {len(today)} להיום",
                               _wrap(f"בוקר טוב {u.full_name or u.username}", "".join(parts), portal))
        sent += 1 if ok else 0
        failed += 0 if ok else 1
    return {"sent": sent, "failed": failed}


async def escalate(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list] = None) -> int:
    """Escalate the open tasks that are `hours` past their due (once). Tests pass `only` (their task ids)."""
    now = now or tasks._now()
    es = (await tasks.options(db))["escalation"]
    if not es["enabled"]:
        return 0
    target = await tasks.duty_id(db) if es["to"] == "manager" else es["to"]
    target_user = await db.get(User, target) if target else None
    if target_user is None or not target_user.is_active:
        return 0
    since = await tasks._since(now)
    q = (select(SvcTask, SvcTicket).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id)
         .where(SvcTask.done_at.is_(None), SvcTask.escalated_at.is_(None), SvcTask.due_at.isnot(None),
                and_(SvcTask.due_at <= now - timedelta(hours=es["hours"]), SvcTask.due_at >= since)))
    if only is not None:
        q = q.where(SvcTask.id.in_(only or [-1]))
    rows = (await db.execute(q.limit(500))).all()
    duty = await tasks.duty_id(db)
    names = await tasks._names(db, {k.assignee_id for k, _ in rows} | {t.owner_id for _, t in rows if t is not None})
    portal = await _portal(db)
    done = 0
    for k, t in rows:
        who, _ = tasks.effective(k, t, duty)
        k.escalated_at = now
        name = target_user.full_name or target_user.username
        if es["reassign"] and who != target_user.id:
            k.assignee_id, k.follow = target_user.id, ""
            tasks.history(db, k, None, f"הוסלמה ונמסרה ל{name} — {es['hours']} שעות אחרי המועד" + (f" (היה של {names.get(who)})" if who else ""),
                          {"escalated_to": str(target_user.id)})
        else:
            tasks.history(db, k, None, f"הוסלמה ל{name} — {es['hours']} שעות אחרי המועד", {"escalated_to": str(target_user.id)})
        if es["email"] and target_user.email:
            await _send(db, target_user.email, f"משימה הוסלמה אליך: {k.title[:80]}",
                        _wrap("משימה באיחור הוסלמה אליך", _table([(k, t, None)], portal)
                              + f"<p>האחראי: {html.escape(names.get(who) or 'אין')}</p>", portal))
        done += 1
    await db.commit()
    return done
