"""
Let's Encrypt issuance / renewal of the portal's certificate (docs/PROJECT_STATE.md §5.14).
- tls_issue: one certificate (from the API: new request or "renew now").
- tls_renew_daily (beat, 04:15 UTC): renews Let's Encrypt certificates with auto_renew that expire within
  30 days, re-applies nginx when the renewed one is active, and e-mails Creator when the active certificate
  expires within 14 days and could not be renewed.
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
RENEW_BEFORE = timedelta(days=30)
WARN_BEFORE = timedelta(days=14)


async def _issue(cert_id: str, force: bool) -> bool:
    from app.core.security import decrypt_password
    from app.db.session import AsyncSessionLocal
    from app.models.domain_scan import DomainIntegration
    from app.models.system_settings import SystemSettings
    from app.models.tls import TlsCertificate, TlsEvent
    from app.routers.tls import apply_settings
    from app.services import tls_service as tls

    async with AsyncSessionLocal() as db:
        c = await db.get(TlsCertificate, cert_id)
        if not c or c.source != "letsencrypt":
            return False
        token = None
        if c.acme_challenge == "dns-cloudflare" and c.acme_integration_id:
            integ = await db.get(DomainIntegration, c.acme_integration_id)
            if integ and integ.secret_enc:
                token = decrypt_password(bytes(integ.secret_enc))
        c.status = "pending"
        await db.commit()
        ok, output = await tls.certbot_issue(c.id, c.domains or [], c.acme_email, c.acme_challenge or "http-01",
                                             c.acme_staging, token, force=force)
        c = await db.get(TlsCertificate, cert_id)
        c.last_log = output
        if ok:
            info = tls.cert_info(tls.read_fullchain(c.id))
            renewed = c.fingerprint and c.fingerprint != info["fingerprint"]
            for k in ("domains", "issuer", "subject", "not_before", "not_after", "serial", "fingerprint", "key_type"):
                setattr(c, k, info[k])
            c.status, c.last_error, c.last_renew_at = "valid", None, datetime.utcnow()
            db.add(TlsEvent(certificate_id=c.id, action="renew" if renewed else "issue", ok=True, user_name="system",
                            message=f"{info['issuer']} · עד {info['not_after']:%d/%m/%Y}"))
            await db.commit()
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            if s and s.tls_https and s.tls_active_cert_id == c.id:
                await apply_settings(db, s, None)       # nginx picks up the new files
        else:
            lines = [ln for ln in output.splitlines() if ln.strip()]
            detail = next((ln for ln in lines if "Detail:" in ln or "Error" in ln or "error" in ln), lines[-1] if lines else "")
            c.status = "valid" if c.fingerprint else "error"     # a failed renewal keeps the old certificate usable
            c.last_error = detail.strip()[:1000] or "certbot נכשל"
            db.add(TlsEvent(certificate_id=c.id, action="renew" if c.fingerprint else "issue", ok=False, user_name="system",
                            message=c.last_error))
            await db.commit()
        return ok


async def _renew_all():
    from app.db.session import AsyncSessionLocal
    from app.models.system_settings import SystemSettings
    from app.models.tls import TlsCertificate

    async with AsyncSessionLocal() as db:
        now = datetime.utcnow()
        due = (await db.execute(select(TlsCertificate.id).where(
            TlsCertificate.source == "letsencrypt", TlsCertificate.auto_renew.is_(True),
            TlsCertificate.status != "pending", TlsCertificate.not_after < now + RENEW_BEFORE))).scalars().all()
    for cid in due:
        try:
            await _issue(str(cid), False)
        except Exception:
            log.exception("renewal of %s failed", cid)
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
        if not (s and s.tls_https and s.tls_active_cert_id):
            return
        c = await db.get(TlsCertificate, s.tls_active_cert_id)
        if c and c.not_after and c.not_after < datetime.utcnow() + WARN_BEFORE:
            await _warn(db, c)


async def _warn(db, c):
    import html
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    from app.services.feedback_service import panda_attachment, recipients

    days = (c.not_after - datetime.utcnow()).days
    to = await recipients(db)
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured:
        return
    body = f"""<html><body dir="rtl" style="font-family:Arial,sans-serif">
<img src="cid:panda" width="48" height="48" alt="" style="float:left">
<h2>תעודת ה-SSL של הפורטל תפוג בעוד {days} ימים</h2>
<p>{html.escape(', '.join(c.domains or []))} · {html.escape(c.issuer or '')} · עד {c.not_after:%d/%m/%Y}</p>
<p>{html.escape(c.last_error or ('התעודה אינה מתחדשת אוטומטית.' if c.source != 'letsencrypt' or not c.auto_renew else ''))}</p>
<p>יש לחדש או להחליף אותה: ניהול → SSL.</p></body></html>"""
    panda = panda_attachment()
    await send_html(smtp, to, f"SSL של הפורטל פג בעוד {days} ימים", body, [panda] if panda else [])


async def _revert(token: str):
    from app.db.session import AsyncSessionLocal
    from app.routers.tls import revert_pending
    async with AsyncSessionLocal() as db:
        if await revert_pending(db, token):
            log.warning("portal TLS change was not confirmed in time: previous settings restored")


@celery_app.task(name="tls_revert_unconfirmed")
def tls_revert_unconfirmed(token: str):
    run_async(_revert(token))


def queue_revert(token: str, seconds: int):
    tls_revert_unconfirmed.apply_async((token,), countdown=seconds)


@celery_app.task(name="tls_issue")
def tls_issue(cert_id: str, force: bool = False):
    run_async(_issue(cert_id, force))


@celery_app.task(name="tls_renew_daily")
def tls_renew_daily():
    run_async(_renew_all())


def queue_issue(cert_id: str, force: bool):
    tls_issue.delay(cert_id, force)
