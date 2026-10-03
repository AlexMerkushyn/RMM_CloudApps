"""
Scheduled Acronis reports by e-mail (acr_report_templates.schedule) through the system SMTP (services/system_mail.py).
Checked by acronis_tick every minute; times are Israel time. Nothing is requested from Acronis — the report is built
from the synced copy.
"""
import html
import logging
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcrReportTemplate
from app.services.acronis import reports
from app.services.domain_email_service import MailAttachment, SmtpNotConfigured, resolve_any_smtp, send_html
from app.services.system_mail import split_recipients

log = logging.getLogger(__name__)
TZ = ZoneInfo("Asia/Jerusalem")
FREQ_HE = {"daily": "יומי", "weekly": "שבועי", "monthly": "חודשי"}


def next_run(sched: dict, after: datetime) -> Optional[datetime]:
    """The next send time (Israel) strictly after `after` (aware)."""
    if not sched or not sched.get("enabled"):
        return None
    hour = int(sched.get("hour", 7))
    base = after.astimezone(TZ)
    cand = base.replace(hour=hour, minute=0, second=0, microsecond=0)
    freq = sched.get("frequency") or "weekly"
    for _ in range(400):
        ok = (freq == "daily"
              or (freq == "weekly" and cand.weekday() == int(sched.get("weekday", 6)))
              or (freq == "monthly" and cand.day == int(sched.get("monthday", 1))))
        if ok and cand > base:
            return cand
        cand += timedelta(days=1)
    return None


def is_due(sched: dict, now: datetime) -> bool:
    if not sched or not sched.get("enabled") or not split_recipients(sched.get("recipients")):
        return False
    last = sched.get("last_sent_at")
    ref = datetime.fromisoformat(last) if last else now - timedelta(days=40)
    nxt = next_run(sched, ref)
    return bool(nxt and nxt <= now.astimezone(TZ))


async def send(db: AsyncSession, tpl: AcrReportTemplate, to: Optional[list] = None) -> tuple[bool, Optional[str]]:
    sched = dict(tpl.schedule or {})
    recipients = to or split_recipients(sched.get("recipients"))
    if not recipients:
        return False, "אין נמענים"
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as e:
        return False, str(e)
    rep = reports.build(await reports.load(db, tpl.config or {}), tpl.config or {})
    title = sched.get("title") or tpl.name
    stamp = datetime.now(TZ).strftime("%Y-%m-%d")
    fmt = sched.get("format") or "xlsx"
    if fmt == "csv":
        att = MailAttachment(f"{title}-{stamp}.csv", reports.to_csv(rep), "text/csv")
    else:
        att = MailAttachment(f"{title}-{stamp}.xlsx", reports.to_xlsx(rep, title),
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    summary = ""
    if rep["level"] == "device":
        bad = sum(1 for r in rep["rows"] if r.get("_status") in ("critical", "error"))
        summary = f"<li>מכשירים בדוח: <b>{rep['count']}</b>, מהם במצב קריטי / שגיאה: <b>{bad}</b></li>"
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px">'
            f"<p>מצורף הדוח <b>{html.escape(title)}</b> מ-Acronis ({FREQ_HE.get(sched.get('frequency'), '')}).</p>"
            f"<ul><li>שורות: <b>{rep['count']}</b></li>{summary}<li>הופק: {datetime.now(TZ).strftime('%d/%m/%Y %H:%M')}</li></ul>"
            f"<p style='color:#666'>הנתונים מסונכרנים מ-Acronis Cyber Protect Cloud (קריאה בלבד). פרטים מלאים בפורטל ← Acronis.</p></div>")
    ok, err = await send_html(smtp, recipients, f"{title} — {stamp}", body, [att])
    return ok, (None if ok else err)


async def run_due(db: AsyncSession) -> int:
    now = datetime.now(TZ)
    sent = 0
    for tpl in (await db.execute(select(AcrReportTemplate).where(AcrReportTemplate.schedule.isnot(None)))).scalars():
        if not is_due(tpl.schedule or {}, now):
            continue
        ok, err = await send(db, tpl)
        sched = dict(tpl.schedule or {})
        sched.update(last_sent_at=now.isoformat(), last_status="ok" if ok else "error", last_error=err)
        tpl.schedule = sched
        await db.commit()
        sent += 1 if ok else 0
        if not ok:
            log.warning("acronis report %s not sent: %s", tpl.name, err)
    return sent
