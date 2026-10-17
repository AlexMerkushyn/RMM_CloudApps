"""
Domain module service layer (used by routers/domains.py and tasks/domain_tasks.py):
settings and scan context, applying quick checks and full scans to the domain row, change
history, expiry and change notifications.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password
from app.models.domain import Domain
from app.models.domain_notification_log import DomainNotificationLog
from app.models.domain_recipient import DomainRecipient
from app.models.domain_scan import DomainChange, DomainIntegration, DomainScan
from app.models.domain_settings import DEFAULT_NOTIFY_TYPES, DomainSettings
from app.services.domain_email_service import (
    SmtpNotConfigured, changes_html, render_template, resolve_smtp, send_html,
)
from app.services.domain_intel.common import registrable_domain
from app.services.domain_intel.diff import diff_reports, notify_keys
from app.services.domain_overrides import change_muted, expiry_muted
from app.services.domain_intel.integrations import KEYLESS_SOURCES
from app.services.domain_intel.registration import PROXY_RE
from app.services.domain_intel.scanner import ScanContext, full_scan, quick_check

log = logging.getLogger(__name__)

KEEP_SCANS = 30
REGISTRATION_REFRESH = timedelta(hours=20)     # ISOC-IL asks not to query WHOIS in high volume
BAD_SSL = {"expired", "hostname_mismatch", "self_signed", "incomplete_chain", "untrusted", "not_yet_valid", "old_protocol"}
CHANGE_LABELS = {"ns": "שרתי שמות", "mx": "שרתי דואר (MX)", "dns": "רשומת DNS", "hosts": "שם באזור",
                 "registration": "רישום", "ssl": "תעודת SSL", "ssl_status": "תעודת SSL", "blacklist": "רשימה שחורה"}
KIND_LABELS = {"added": "נוסף", "removed": "הוסר", "changed": "השתנה"}


# --- settings ------------------------------------------------------------------------------------

async def get_settings(db: AsyncSession, create: bool = False) -> DomainSettings | None:
    s = (await db.execute(select(DomainSettings).order_by(DomainSettings.created_at).limit(1))).scalars().first()
    if s is None and create:
        s = DomainSettings()
        db.add(s)
        await db.flush()
    return s


def notify_types(settings: DomainSettings | None) -> dict:
    return {**DEFAULT_NOTIFY_TYPES, **((settings.notify_types if settings else None) or {})}


def sources(settings: DomainSettings | None) -> dict:
    stored = (settings.sources if settings else None) or {}
    return {k: bool(stored.get(k, True)) for k in KEYLESS_SOURCES}


async def load_context(db: AsyncSession, scheduled: bool = False) -> ScanContext:
    settings = await get_settings(db)
    rows = (await db.execute(select(DomainIntegration).where(DomainIntegration.enabled.is_(True)))).scalars().all()
    integrations = []
    for r in rows:
        if not r.secret_enc:
            continue
        try:
            secret = decrypt_password(bytes(r.secret_enc))
        except Exception:
            log.warning("integration %s: cannot decrypt the secret (ENCRYPTION_KEY changed?)", r.id)
            continue
        integrations.append({"id": str(r.id), "provider": r.provider, "name": r.name, "secret": secret, "config": r.config or {}})
    return ScanContext(sources=sources(settings), integrations=integrations, scheduled=scheduled)


async def active_recipients(db: AsyncSession) -> list[str]:
    rows = (await db.execute(select(DomainRecipient.email).where(DomainRecipient.is_active.is_(True)))).all()
    return [r[0] for r in rows]


# --- applying check results ----------------------------------------------------------------------

def _dt(v):
    if v is None or isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v))


def apply_quick(domain: Domain, q: dict, now: datetime) -> str | None:
    """Writes quick-check data to the row; returns the previous ssl_status."""
    prev_ssl = domain.ssl_status
    errors = []
    tls = q.get("tls")
    if q.get("ssl_host") is None and "tls" in q:
        # no web host at all (mail-only domain): not an error (M2)
        domain.ssl_host = None
        domain.ssl_status = "none"
        domain.ssl_expiry_date = None
        domain.ssl_issuer = None
        domain.ssl_checked_at = now
    elif tls:
        domain.ssl_host = q["ssl_host"]
        cert = tls.get("cert")
        if cert:
            domain.ssl_expiry_date = _dt(cert["not_after"])
            domain.ssl_issuer = (cert.get("issuer") or "")[:255] or None
            domain.ssl_status = tls["status"]
            domain.ssl_checked_at = now
        elif tls["status"] == "no_tls":
            domain.ssl_status = "no_tls"
            domain.ssl_expiry_date = None
            domain.ssl_issuer = None
            domain.ssl_checked_at = now
        else:
            domain.ssl_status = tls["status"]
            errors.append(f"SSL: {tls.get('error') or tls['status']}")
    reg = q.get("registration")
    if reg is not None:
        if reg.get("unsupported"):
            domain.registration_checked_at = now     # no public registry data for this TLD: not an error
        elif reg.get("error"):
            errors.append(f"רישום: {reg['error']}")
        else:
            domain.domain_expiry_date = _dt(reg.get("expires"))
            domain.registrar_name = (reg.get("registrar") or "")[:255] or None
            registrant = reg.get("registrant") or {}
            name = registrant.get("name") or registrant.get("organization") or ""
            if reg.get("registrant_redacted") and PROXY_RE.search(name):
                name = "מוסתר (שירות פרטיות)"
            domain.registrant_name = name[:255] or None
            domain.registration_checked_at = now
    domain.last_check_at = now
    domain.last_check_status = "error" if errors else "success"
    domain.error_message = "; ".join(errors)[:2000] if errors else None
    return prev_ssl


def needs_registration(domain: Domain, now: datetime) -> bool:
    if domain.registration_checked_at is None or now - domain.registration_checked_at > REGISTRATION_REFRESH:
        return True
    return bool(domain.domain_expiry_date and (domain.domain_expiry_date - now).days <= 45)


async def quick_check_domain(domain: Domain, force_registration: bool = True) -> str | None:
    now = datetime.utcnow()
    q = await quick_check(domain.url, with_registration=force_registration or needs_registration(domain, now))
    return apply_quick(domain, q, now)


def _mail_provider(report: dict) -> str | None:
    mail = report.get("mail") or {}
    if mail.get("providers"):
        return ", ".join(mail["providers"])[:255]
    mx = mail.get("mx") or []
    return registrable_domain(mx[0]["host"])[:255] if mx and mx[0].get("host") else None


async def run_full_scan(db: AsyncSession, domain_id, trigger: str = "manual") -> DomainScan | None:
    domain = await db.get(Domain, domain_id)
    if not domain:
        return None
    domain.scan_status = "running"
    domain.scan_error = None
    await db.commit()
    ctx = await load_context(db, scheduled=trigger == "scheduled")
    started = datetime.utcnow()
    try:
        report = await full_scan(domain.url, ctx)
    except Exception as e:  # pragma: no cover - full_scan catches stage errors itself
        log.exception("scan of %s failed", domain.url)
        domain = await db.get(Domain, domain_id)
        domain.scan_status = "idle"
        domain.scan_error = str(e)[:1000]
        await db.commit()
        return None

    domain = await db.get(Domain, domain_id)
    if not domain:          # deleted while scanning
        return None
    if domain.finding_overrides:            # a person's word on findings (services/domain_overrides.py)
        from app.services.domain_intel.scanner import finish
        report = finish(report, domain.finding_overrides)
    prevs = (await db.execute(
        select(DomainScan).where(DomainScan.domain_id == domain.id, DomainScan.result.isnot(None))
        .order_by(DomainScan.started_at.desc()).limit(2))).scalars().all()
    prev = prevs[0] if prevs else None
    older = prevs[1] if len(prevs) > 1 else None
    now = datetime.utcnow()
    scan = DomainScan(domain_id=domain.id, started_at=started, finished_at=now, duration_ms=report["duration_ms"],
                      trigger=trigger, health=report["health"], counts=report["counts"], result=report)
    db.add(scan)
    await db.flush()

    primary = next((t for t in report.get("tls", []) if t["host"] == report.get("primary_host")), None)
    prev_ssl = apply_quick(domain, {"ssl_host": report.get("primary_host"), "tls": primary,
                                    "registration": report.get("registration")}, now)
    domain.health = report["health"]
    domain.health_counts = report["counts"]
    domain.score = report.get("score")
    domain.top_issue = report.get("top_issue")
    domain.summary = report.get("summary")
    domain.dns_provider = (report.get("dns_provider") or "")[:100] or None
    domain.mail_provider = _mail_provider(report)
    domain.last_scan_at = now
    domain.scan_status = "idle"
    domain.scan_error = "; ".join(f"{k}: {v}" for k, v in report.get("errors", {}).items())[:1000] or None

    changes = diff_reports(prev.result if prev else None, report, older.result if older else None)
    rows = []
    for c in changes:
        row = DomainChange(domain_id=domain.id, scan_id=scan.id, detected_at=now, category=c["category"], kind=c["kind"],
                           subject=(c.get("subject") or "")[:2000], old_value=c.get("old_value"), new_value=c.get("new_value"),
                           severity=c["severity"])
        db.add(row)
        rows.append((row, c))

    old_ids = (await db.execute(
        select(DomainScan.id).where(DomainScan.domain_id == domain.id)
        .order_by(DomainScan.started_at.desc()).offset(KEEP_SCANS))).scalars().all()
    if old_ids:
        await db.execute(delete(DomainScan).where(DomainScan.id.in_(old_ids)))
    await db.commit()

    await notify_changes(db, domain, [(r, c) for r, c in rows], prev_ssl)
    return scan


# --- notifications -------------------------------------------------------------------------------

async def _stop_link(db, domain: Domain, query: str) -> str:
    """«ביטול התראה» under a per-event mail: opens the domain in the portal with the question (sign-in + permission there)."""
    try:
        from app.services.user_mail import portal_url
        base = (await portal_url(db, None) or "").rstrip("/")
    except Exception:
        base = ""
    if not base:
        return ""
    import html as _h
    return (f"<p dir='rtl' style='font-family:Arial,sans-serif;font-size:12px;color:#888'>לא צריך את ההתראה הזו? "
            f"<a href='{_h.escape(base)}/domains/{domain.id}?{_h.escape(query)}' style='color:#888'>ביטול התראה</a> — "
            "היא לא תישלח שוב, אלא אם משהו ישתנה.</p>")


async def _already_sent(db, domain_id, kind: str, since: datetime) -> bool:
    return (await db.execute(select(DomainNotificationLog.id).where(
        DomainNotificationLog.domain_id == domain_id, DomainNotificationLog.notification_type == kind,
        DomainNotificationLog.sent_at >= since).limit(1))).first() is not None


async def _log(db, domain_id, emails, kind, ok):
    for e in emails:
        db.add(DomainNotificationLog(domain_id=domain_id, recipient_email=e, notification_type=kind[:50],
                                     status="sent" if ok else "failed"))


def expiry_due(days: int, notify_days: list[int]) -> bool:
    """Exactly N days before (settings), on the day of expiry, then weekly for 8 weeks (M6)."""
    if days in notify_days:
        return True
    return days <= 0 and (-days) % 7 == 0 and -days <= 56


async def notify_expiry(db: AsyncSession, domain: Domain, settings: DomainSettings, emails: list[str], smtp) -> list[str]:
    """Both expiry kinds are evaluated independently (M5); returns the kinds that were sent."""
    types = notify_types(settings)
    notify_days = list(settings.notify_days_before or [1, 2, 7])
    today = datetime.utcnow().date()
    start_of_day = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sent = []
    for kind, date, label in (("ssl_expiry", domain.ssl_expiry_date, "SSL Certificate Expiring Soon"),
                              ("domain_expiry", domain.domain_expiry_date, "Domain Registration Expiring Soon")):
        if not types.get(kind) or date is None or expiry_muted(domain, kind):    # a person: «not renewed on purpose»
            continue
        days = (date.date() - today).days
        if not expiry_due(days, notify_days) or await _already_sent(db, domain.id, kind, start_of_day):
            continue
        if days < 0:
            label = "SSL Certificate Expired" if kind == "ssl_expiry" else "Domain Registration Expired"
        body = render_template(settings.email_template, domain=domain.url, expiry_type=label,
                               ssl_expiry=domain.ssl_expiry_date.strftime("%Y-%m-%d") if domain.ssl_expiry_date else None,
                               domain_expiry=domain.domain_expiry_date.strftime("%Y-%m-%d") if domain.domain_expiry_date else None,
                               days_left=days)
        body += await _stop_link(db, domain, f"mute={kind}")
        subject = f"{'Expired' if days < 0 else f'Domain Expiry Alert - {days} days left'}: {domain.url}"
        ok, err = await send_html(smtp, emails, subject, body)
        await _log(db, domain.id, emails, kind, ok)
        if ok:
            sent.append(kind)
        else:
            log.warning("expiry notification for %s failed: %s", domain.url, err)
    await db.commit()
    return sent


async def notify_ssl_invalid(db: AsyncSession, domain: Domain, prev_status: str | None, settings, emails, smtp) -> bool:
    if not notify_types(settings).get("ssl_invalid") or domain.ssl_status not in BAD_SSL or prev_status in BAD_SSL:
        return False
    if expiry_muted(domain, "ssl_expiry"):          # the certificate is not renewed on purpose
        return False
    since = datetime.utcnow() - timedelta(days=1)
    if await _already_sent(db, domain.id, "ssl_invalid", since):
        return False
    from app.services.domain_intel.findings import TLS_STATUS_HE
    details = changes_html([{"label": f"תעודת SSL ({domain.ssl_host})", "old_value": prev_status or "—",
                             "new_value": TLS_STATUS_HE.get(domain.ssl_status, domain.ssl_status)}])
    body = render_template(settings.email_template, domain=domain.url, expiry_type="SSL Certificate Problem",
                           ssl_expiry=domain.ssl_expiry_date.strftime("%Y-%m-%d") if domain.ssl_expiry_date else None,
                           domain_expiry=domain.domain_expiry_date.strftime("%Y-%m-%d") if domain.domain_expiry_date else None,
                           days_left=0, details_html=details)
    body += await _stop_link(db, domain, "mute=ssl_expiry")
    ok, _ = await send_html(smtp, emails, f"SSL Certificate Problem: {domain.url}", body)
    await _log(db, domain.id, emails, "ssl_invalid", ok)
    await db.commit()
    return ok


async def notify_changes(db: AsyncSession, domain: Domain, rows: list, prev_ssl: str | None):
    settings = await get_settings(db)
    if not settings or settings.digest_enabled:      # the daily digest tells it instead (domain_digest.py)
        return
    emails = await active_recipients(db)
    if not emails:
        return
    try:
        smtp = await resolve_smtp(db, settings)
    except SmtpNotConfigured:
        return
    except Exception:
        log.exception("SMTP settings for domain notifications")
        return
    await notify_ssl_invalid(db, domain, prev_ssl, settings, emails, smtp)
    types = notify_types(settings)
    wanted = [(r, c) for r, c in rows if any(types.get(k) for k in notify_keys(c)) and c["category"] != "ssl_status"
              and not change_muted(domain, c["category"], c.get("subject") or "")]
    if not wanted:
        return
    items = [{"label": f"{CHANGE_LABELS.get(c['category'], c['category'])} — {KIND_LABELS.get(c['kind'], c['kind'])}"
                       + (f" ({c['subject']})" if c["kind"] == "changed" else ""),
              "old_value": c.get("old_value"), "new_value": c.get("new_value")} for _, c in wanted[:50]]
    body = render_template(settings.email_template, domain=domain.url, expiry_type="Domain Configuration Changed",
                           ssl_expiry=domain.ssl_expiry_date.strftime("%Y-%m-%d") if domain.ssl_expiry_date else None,
                           domain_expiry=domain.domain_expiry_date.strftime("%Y-%m-%d") if domain.domain_expiry_date else None,
                           details_html=changes_html(items))
    if len(wanted) == 1:
        from urllib.parse import quote
        from app.services.domain_overrides import change_key
        body += await _stop_link(db, domain, "mute=" + quote(change_key(wanted[0][1]["category"], wanted[0][1].get("subject") or ""), safe=""))
    else:
        body += await _stop_link(db, domain, "changes=1")
    ok, _ = await send_html(smtp, emails, f"Domain Configuration Changed: {domain.url}", body)
    await _log(db, domain.id, emails, "changes", ok)
    for r, _ in wanted:
        r.notified = ok
    await db.commit()


async def rescore_all(db: AsyncSession) -> int:
    """Re-reads the latest stored scan of every domain with the current rules (findings, levels, score) — after a
    rules change, without scanning again. Also used by the overhaul migration's logic (scanner.finish)."""
    from app.services.domain_intel.scanner import finish
    rows = (await db.execute(select(DomainScan).where(DomainScan.result.isnot(None))
                             .order_by(DomainScan.domain_id, DomainScan.started_at.desc())
                             .distinct(DomainScan.domain_id))).scalars().all()
    n = 0
    for scan in rows:
        d = await db.get(Domain, scan.domain_id)
        r = finish(dict(scan.result), (d.finding_overrides if d else None) or None)
        scan.result, scan.health, scan.counts = r, r["health"], r["counts"]
        if d:
            d.health, d.health_counts, d.score, d.top_issue, d.summary = r["health"], r["counts"], r["score"], r["top_issue"], r["summary"]
            n += 1
    await db.commit()
    return n


async def rescore_one(db: AsyncSession, domain: Domain) -> Optional[dict]:
    """The latest stored scan of one domain again with its overrides (after a person changed one) — no new scan."""
    from app.services.domain_intel.scanner import finish
    scan = (await db.execute(select(DomainScan).where(DomainScan.domain_id == domain.id, DomainScan.result.isnot(None))
                             .order_by(DomainScan.started_at.desc()).limit(1))).scalars().first()
    if not scan:
        return None
    r = finish(dict(scan.result), domain.finding_overrides or None)
    scan.result, scan.health, scan.counts = r, r["health"], r["counts"]
    domain.health, domain.health_counts, domain.score, domain.top_issue, domain.summary = r["health"], r["counts"], r["score"], r["top_issue"], r["summary"]
    return r
