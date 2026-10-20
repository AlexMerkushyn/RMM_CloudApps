"""
Deleting employees whose contact is in Priority (owner's rules 2026-10-08, all of them settings — settings.DEFAULTS["delete"]):

- «מחיקה» on the portal does not delete at once: the employee waits `delay_days` (default 7) — hidden from the sync,
  marked in the list — and a priority_sync_deletions row is written.
- The users of the Creator group(s) (and extra recipients) get an e-mail: who will be deleted, who deleted them, when, and a
  link to cancel. Cancelling (priority_sync.cancel, Creator always) brings the employee back.
- When the time comes (Celery `priority_sync_tick`): the contact is deleted in Priority (mode «delete»; refused, e.g. linked
  documents → INACTIVE='Y' with fallback_inactive) or set inactive (mode «inactive»), then the employee is hidden
  («מוסתרים», 2026-10-19 — kept so no sync brings the person back).
  With notify_done the same recipients get a short report.
Which employees wait: `scope` linked (they have a contact) or all employees of a synced company; the rest go at once.
"""
import html
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.priority_sync import PrioritySyncCompany, PrioritySyncDeletion
from app.services import portfolio_home as ph
from app.services.mail2priority.priority_client import PriorityError
from app.services.priority_sync.port import Port

log = logging.getLogger(__name__)


async def company_synced(db: AsyncSession, company: Company, opts: dict) -> bool:
    if not opts["enabled"] or not ph.custname_of(company.portfolio_data):
        return False
    if opts["companies"] == "all":
        row = await db.get(PrioritySyncCompany, company.id)
        return row is None or row.enabled
    row = await db.get(PrioritySyncCompany, company.id)
    return bool(row and row.enabled)


async def must_wait(db: AsyncSession, company: Company, e: Employee, opts: dict) -> bool:
    """Does deleting this employee go through the waiting period (instead of deleting at once)?"""
    d = opts["delete"]
    if not d["enabled"]:
        return False
    if (e.priority_key or {}).get("NAME"):
        return True
    return d["scope"] == "all" and await company_synced(db, company, opts)


async def request(db: AsyncSession, company: Company, employees: list[Employee], user_name: str, opts: dict) -> list[PrioritySyncDeletion]:
    due = datetime.now(timezone.utc) + timedelta(days=opts["delete"]["delay_days"])
    out = []
    for e in employees:
        e.delete_due_at = due
        pk = e.priority_key or {}
        row = PrioritySyncDeletion(company_id=company.id, employee_id=e.id, name=e.full_name or "—", email=e.email,
                                   custname=pk.get("custname") or ph.custname_of(company.portfolio_data),
                                   priority_key={"NAME": pk.get("NAME"), "FIRM": pk.get("FIRM")} if pk.get("NAME") else None,
                                   mode=opts["delete"]["mode"], status="pending", requested_by=user_name, due_at=due)
        db.add(row)
        out.append(row)
    await db.commit()
    return out


async def cancel(db: AsyncSession, deletion: PrioritySyncDeletion, user_name: str) -> None:
    deletion.status, deletion.cancelled_by, deletion.cancelled_at = "cancelled", user_name, datetime.now(timezone.utc)
    if deletion.employee_id:
        e = await db.get(Employee, deletion.employee_id)
        if e:
            e.delete_due_at = None
    await db.commit()


async def process_due(db: AsyncSession, port_factory, opts: dict) -> list[PrioritySyncDeletion]:
    """Deletions whose time came: Priority first, then the employee. A Priority error leaves it pending (next tick)."""
    now = datetime.now(timezone.utc)
    rows = (await db.execute(select(PrioritySyncDeletion).where(PrioritySyncDeletion.status == "pending",
                                                                PrioritySyncDeletion.due_at <= now))).scalars().all()
    if not rows:
        return []
    port: Optional[Port] = None
    done = []
    for d in rows:
        result = "אין איש קשר ב-Priority"
        if d.priority_key and d.priority_key.get("NAME") and d.custname:
            if port is None:
                port = await port_factory(db)
            from app.services.priority_sync.port import address
            key = address(d.priority_key)
            try:
                if d.mode == "delete":
                    try:
                        await run_in_threadpool(port.delete, d.custname, key)
                        result = "נמחק ב-Priority"
                    except PriorityError as e:
                        if e.status == 404:
                            result = "כבר לא קיים ב-Priority"
                        elif opts["delete"]["fallback_inactive"] and not e.transient:
                            await run_in_threadpool(port.update, d.custname, key, {"INACTIVE": "Y"})
                            result = f"Priority סירב למחוק ({str(e)[:120]}) — סומן «לא פעיל»"
                        else:
                            raise
                else:
                    await run_in_threadpool(port.update, d.custname, key, {"INACTIVE": "Y"})
                    result = "סומן «לא פעיל» ב-Priority"
            except PriorityError as e:
                d.result = f"נכשל, ננסה שוב: {str(e)[:300]}"
                log.warning("priority sync deletion %s: %s", d.id, e)
                continue
        if d.employee_id:
            e = await db.get(Employee, d.employee_id)
            if e is not None:
                # hidden for good, not removed (owner 2026-10-19): no sync brings the person back; «מוסתרים» shows it
                from app.services.employee_links import hide
                await hide(db, e, d.requested_by or "מערכת")
                from app.services import employee_history as hist
                hist.record(db, e, "hide", "system", "מערכת", note=f"תקופת ההמתנה הסתיימה: {result} — העובד הוסתר")
                if result in ("נמחק ב-Priority", "כבר לא קיים ב-Priority", "אין איש קשר ב-Priority"):
                    e.priority_key = None                  # the contact is gone: a restored employee is «new» again
                    e.priority_fields = {k: v for k, v in (e.priority_fields or {}).items() if k != "_sync"}
        d.status, d.done_at, d.result = "done", now, result
        done.append(d)
    await db.commit()
    if port is not None and done:
        await run_in_threadpool(port.done)
    return done


# ---------- e-mails ----------

async def recipients(db: AsyncSession, opts: dict) -> list[str]:
    from app.models.user import User
    from app.models.user_group import UserGroup
    out = []
    if opts["delete"]["notify_creators"]:
        rows = (await db.execute(select(User.email).join(UserGroup, UserGroup.id == User.group_id)
                                 .where(UserGroup.is_superuser.is_(True), User.is_active.is_(True)))).scalars().all()
        out += [r for r in rows if r and "@" in r]
    out += [x.strip() for x in opts["delete"]["extra_recipients"].split(",") if "@" in x]
    return list(dict.fromkeys(out))


def _table(rows: list[PrioritySyncDeletion], with_result: bool = False) -> str:
    head = "<tr><th align='right'>עובד</th><th align='right'>דוא\"ל</th><th align='right'>לקוח Priority</th>" + \
           ("<th align='right'>תוצאה</th>" if with_result else "") + "</tr>"
    body = "".join(f"<tr><td>{html.escape(r.name)}</td><td dir='ltr'>{html.escape(r.email or '')}</td><td>{html.escape(r.custname or '')}</td>"
                   + (f"<td>{html.escape(r.result or '')}</td>" if with_result else "") + "</tr>" for r in rows)
    return f"<table cellpadding='6' style='border-collapse:collapse;border:1px solid #ddd'>{head}{body}</table>"


async def notify_requested(db: AsyncSession, company: Company, rows: list[PrioritySyncDeletion], user_name: str, opts: dict,
                           base_url: str) -> Optional[str]:
    """E-mail to the Creator group(s): who waits for deletion, who deleted them, until when, how to cancel. Never raises."""
    to = await recipients(db, opts)
    if not to or not rows:
        return None
    due = rows[0].due_at.astimezone().strftime("%d/%m/%Y %H:%M")
    link = f"{base_url}/portfolio/{company.id}/employees?deletions=1" if base_url else ""
    mode = "יימחקו מ-Priority" if opts["delete"]["mode"] == "delete" else "יסומנו «לא פעיל» ב-Priority"
    body = (f"<div dir='rtl' style='font-family:Arial,sans-serif'><h2>עובדים ממתינים למחיקה — {html.escape(company.name)}</h2>"
            f"<p><b>{html.escape(user_name)}</b> מחק/ה {len(rows)} עובדים. הם {mode} וימחקו מהפורטל ב-<b>{due}</b> "
            f"({opts['delete']['delay_days']} ימים).</p>{_table(rows)}"
            f"<p>אפשר לבטל עד אז{': ' if link else ' בדף העובדים של החברה בפורטל.'}"
            + (f"<a href='{html.escape(link)}'>ביטול המחיקה בפורטל</a>" if link else "") + "</p></div>")
    return await _send(db, to, f"עובדים יימחקו בעוד {opts['delete']['delay_days']} ימים — {company.name}", body)


async def notify_done(db: AsyncSession, rows: list[PrioritySyncDeletion], opts: dict) -> Optional[str]:
    if not opts["delete"]["notify_done"] or not rows:
        return None
    to = await recipients(db, opts)
    if not to:
        return None
    body = f"<div dir='rtl' style='font-family:Arial,sans-serif'><h2>מחיקת עובדים הושלמה</h2>{_table(rows, True)}</div>"
    return await _send(db, to, f"נמחקו {len(rows)} עובדים (Priority)", body)


async def _send(db: AsyncSession, to: list[str], subject: str, body: str) -> Optional[str]:
    from app.services.domain_email_service import send_html
    from app.services.system_mail import system_smtp
    try:
        params = await system_smtp(db)
        ok, err = await send_html(params, to, subject, body)
        return None if ok else (err or "השליחה נכשלה")
    except Exception as e:          # a failed e-mail never blocks the deletion
        log.warning("priority sync mail: %s", e)
        return str(e)[:300]
