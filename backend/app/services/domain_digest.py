"""
The daily e-mail of «מעקב דומיינים» (owner 2026-10-11): one message at the chosen hour (Israel time, default 08:00)
instead of a mail per event — what needs action, what expires, what changed since the previous digest.
While it is on, the per-event mails (expiry, certificate, changes) are not sent (domain_service checks
`digest_enabled`). Sent through the module's SMTP setting (domain_email_service.resolve_smtp), logged as kind `digest`.
"""
import html
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.domain import Domain
from app.models.domain_scan import DomainChange

log = logging.getLogger(__name__)
TZ = ZoneInfo("Asia/Jerusalem")
CHANGE_HE = {"ns": "שרתי שמות", "mx": "שרתי דואר (MX)", "registration": "רישום", "blacklist": "רשימה שחורה",
             "ssl_status": "תעודת SSL", "ssl": "תעודת SSL", "dns": "רשומת DNS", "hosts": "שם באזור"}
KIND_HE = {"added": "נוסף", "removed": "הוסר", "changed": "שונה"}


def due(settings, now: datetime | None = None) -> bool:
    """Is today's digest due: on, the hour has come (Israel time), not sent since today's hour."""
    if not settings or not settings.digest_enabled:
        return False
    now = now or datetime.now(TZ)
    at = now.replace(hour=int(settings.digest_hour or 8) % 24, minute=0, second=0, microsecond=0)
    if now < at:
        return False
    last = settings.digest_last_at
    return last is None or last.replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ) < at


def _days(d) -> int | None:
    return (d.date() - datetime.utcnow().date()).days if d else None


def _table(rows: list[tuple], heads: tuple) -> str:
    th = "".join(f"<th style='text-align:right;padding:6px 8px;background:#f1f5f9;font-size:12px'>{h}</th>" for h in heads)
    tr = "".join("<tr>" + "".join(f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-size:13px'>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table dir='rtl' style='border-collapse:collapse;width:100%;margin:6px 0 18px'><tr>{th}</tr>{tr}</table>"


async def build(db: AsyncSession, settings, since: datetime, portal: str = "") -> tuple[str, str, int] | None:
    """(subject, html, items) or None when there is nothing to tell."""
    from app.services.domain_service import notify_types
    types = notify_types(settings)
    window = max([7] + list(settings.notify_days_before or []))
    domains = (await db.execute(select(Domain).order_by(Domain.url))).scalars().all()
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    link = lambda d: f"<a href='{html.escape(portal)}/domains/{d.id}' style='color:#0b6bcb;text-decoration:none'><b dir='ltr'>{html.escape(d.url)}</b></a>" if portal else f"<b dir='ltr'>{html.escape(d.url)}</b>"  # noqa: E731
    comp = lambda d: html.escape(names.get(d.company_id, "")) if d.company_id else ""  # noqa: E731

    action = [(link(d), comp(d), html.escape(d.top_issue or ""), str(d.score if d.score is not None else "—"))
              for d in domains if d.health == "fail"]
    expiring = []
    for d in domains:
        for kind, date, on in (("תעודת SSL", d.ssl_expiry_date, types.get("ssl_expiry")), ("רישום הדומיין", d.domain_expiry_date, types.get("domain_expiry"))):
            n = _days(date)
            if on and n is not None and n <= (window if kind == "תעודת SSL" else max(window, 30)) and n >= -56:
                expiring.append((n, link(d), comp(d), kind, date.strftime("%d/%m/%Y"),
                                 f"<b style='color:{'#c62828' if n < 7 else '#b26a00'}'>{'פג לפני ' + str(-n) + ' ימים' if n < 0 else 'היום' if n == 0 else f'בעוד {n} ימים'}</b>"))
    expiring.sort(key=lambda x: x[0])
    from app.services.domain_intel.diff import notify_keys
    changes = (await db.execute(select(DomainChange, Domain).join(Domain, Domain.id == DomainChange.domain_id)
                                .where(DomainChange.detected_at >= since).order_by(DomainChange.detected_at.desc()).limit(400))).all()
    chg = [(link(d), CHANGE_HE.get(c.category, c.category) + " — " + KIND_HE.get(c.kind, c.kind),
            f"<span dir='ltr'>{html.escape((c.old_value or '')[:120])}</span>", f"<span dir='ltr'>{html.escape((c.new_value or '')[:120])}</span>")
           for c, d in changes if any(types.get(k) for k in notify_keys({"category": c.category, "kind": c.kind, "new_value": c.new_value}))][:80]
    if not (action or expiring or chg):
        return None
    parts = [f"<div dir='rtl' style='font-family:Arial,sans-serif;max-width:860px'><h2 style='margin:0 0 4px'>מעקב דומיינים — סיכום יומי</h2>"
             f"<div style='color:#666;font-size:13px;margin-bottom:16px'>{datetime.now(TZ).strftime('%d/%m/%Y')} · {len(domains)} דומיינים במעקב</div>"]
    if action:
        parts.append(f"<h3 style='color:#c62828;margin:12px 0 4px'>דורש טיפול ({len(action)})</h3>" + _table(action, ("דומיין", "לקוח", "הבעיה העיקרית", "ציון")))
    if expiring:
        parts.append(f"<h3 style='color:#b26a00;margin:12px 0 4px'>תוקף מסתיים ({len(expiring)})</h3>" + _table([x[1:] for x in expiring], ("דומיין", "לקוח", "מה", "תאריך", "מתי")))
    if chg:
        parts.append(f"<h3 style='margin:12px 0 4px'>שינויים מאז הסיכום הקודם ({len(chg)})</h3>" + _table(chg, ("דומיין", "שינוי", "היה", "עכשיו")))
    parts.append("<p style='color:#888;font-size:12px'>הסיכום נשלח פעם ביום. שעה ואילו נושאים — בהגדרות «מעקב דומיינים» בפורטל.</p></div>")
    subject = f"מעקב דומיינים: {len(action)} דורשים טיפול · {len(expiring)} תוקף מסתיים · {len(chg)} שינויים"
    return subject, "".join(parts), len(action) + len(expiring) + len(chg)


async def send(db: AsyncSession, force: bool = False) -> dict:
    """Sends today's digest when it is due (or now, `force` — the «שליחת סיכום עכשיו» button)."""
    from app.models.domain_notification_log import DomainNotificationLog
    from app.services.domain_email_service import SmtpNotConfigured, resolve_smtp, send_html
    from app.services.domain_service import active_recipients, get_settings
    from app.services.user_mail import portal_url
    settings = await get_settings(db)
    if not settings:
        return {"sent": False, "reason": "not due"}
    if not force and settings.digest_enabled and settings.digest_last_at is None:
        # just switched on (or just deployed): the first digest goes at the next chosen hour, not right now
        settings.digest_last_at = datetime.utcnow()
        await db.commit()
        return {"sent": False, "reason": "starts at the next hour"}
    if not force and not due(settings):
        return {"sent": False, "reason": "not due"}
    emails = await active_recipients(db)
    since = settings.digest_last_at or (datetime.utcnow() - timedelta(days=1))
    built = await build(db, settings, since, await portal_url(db, None))
    now = datetime.utcnow()
    if not built:
        if not force:
            settings.digest_last_at = now
            await db.commit()
        return {"sent": False, "reason": "nothing to report"}
    if not emails:
        return {"sent": False, "reason": "no recipients"}
    try:
        smtp = await resolve_smtp(db, settings)
    except SmtpNotConfigured as e:
        return {"sent": False, "reason": str(e)}
    subject, body, items = built
    ok, err = await send_html(smtp, emails, subject, body)
    for e in emails:
        db.add(DomainNotificationLog(domain_id=None, recipient_email=e, notification_type="digest", status="sent" if ok else "failed"))
    if ok and not force:
        settings.digest_last_at = now
    await db.commit()
    return {"sent": ok, "items": items, "error": err, "to": emails}
