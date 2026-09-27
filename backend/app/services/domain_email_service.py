"""
E-mail of the domain module. SMTP comes from the module settings (smtp_source='module', password
encrypted in smtp_password_enc) or from the global system SMTP (smtp_configs, company_id NULL).
Sending runs in a thread, so it never blocks the API event loop.
"""
import asyncio
import html
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password
from app.models.domain_settings import DomainSettings
from app.models.smtp import SmtpConfig

log = logging.getLogger(__name__)


@dataclass
class SmtpParams:
    host: str
    port: int
    username: str | None
    password: str | None
    sender: str
    starttls: bool | None = None     # None = STARTTLS on port 587 only (port 25 as before: plain)
    verify: bool = True


class SmtpNotConfigured(Exception):
    pass


def get_default_template() -> str:
    """Default HTML template for expiry notifications (placeholders: see render_template)."""
    return """
    <html>
    <body style="font-family: sans-serif; line-height: 1.5; color: #333;">
        <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e5e7eb; border-radius: 8px;">
            <h2 style="color: {{color}};">⚠️ {{expiry_type}}</h2>
            <p>Notification for domain: <strong>{{domain}}</strong></p>
            <div style="background-color: #f9fafb; padding: 15px; border-radius: 6px; margin: 20px 0;">
                <p style="margin: 5px 0;"><strong>SSL Certificate Expiry:</strong> {{ssl_expiry}}</p>
                <p style="margin: 5px 0;"><strong>Domain Registration Expiry:</strong> {{domain_expiry}}</p>
            </div>
            {{details}}
            <p>Please review and take action if renewal is required.</p>
            <hr style="border: 0; border-top: 1px solid #e5e7eb; margin: 20px 0;">
            <p style="font-size: 12px; color: #6b7280;">This is an automated message from your Domain Monitor System.</p>
        </div>
    </body>
    </html>
    """


def render_template(template: str | None, *, domain: str, expiry_type: str, ssl_expiry: str | None = None,
                    domain_expiry: str | None = None, days_left: int | None = None, details_html: str = "") -> str:
    color = "#ef4444" if days_left is not None and days_left < 7 else "#f59e0b"
    values = {
        "{{domain}}": html.escape(domain),
        "{{expiry_type}}": html.escape(expiry_type),
        "{{expiry_type_lower}}": html.escape(expiry_type.lower()),
        "{{expiry_date}}": html.escape(ssl_expiry or domain_expiry or "N/A"),
        "{{ssl_expiry}}": html.escape(ssl_expiry or "N/A"),
        "{{domain_expiry}}": html.escape(domain_expiry or "N/A"),
        "{{days_left}}": str(days_left) if days_left is not None else "N/A",
        "{{color}}": color,
    }
    out = template or get_default_template()
    if "{{details}}" not in out and details_html:
        out = out.replace("</body>", details_html + "</body>") if "</body>" in out else out + details_html
    out = out.replace("{{details}}", details_html)
    for k, v in values.items():
        out = out.replace(k, v)
    return out


def changes_html(changes: list[dict]) -> str:
    rows = "".join(
        f"<tr><td style='padding:4px 8px;border-bottom:1px solid #eee'>{html.escape(c['label'])}</td>"
        f"<td style='padding:4px 8px;border-bottom:1px solid #eee'>{html.escape(c.get('old_value') or '—')}</td>"
        f"<td style='padding:4px 8px;border-bottom:1px solid #eee'>{html.escape(c.get('new_value') or '—')}</td></tr>"
        for c in changes)
    return ("<table dir='rtl' style='border-collapse:collapse;width:100%;font-size:13px;margin:12px 0'>"
            "<tr><th align='right'>שינוי</th><th align='right'>לפני</th><th align='right'>אחרי</th></tr>"
            f"{rows}</table>")


async def resolve_any_smtp(db: AsyncSession) -> SmtpParams:
    """For mail outside the domain module (feedback reports): the global system SMTP, else the module's SMTP."""
    cfg = (await db.execute(select(SmtpConfig).where(SmtpConfig.company_id.is_(None)).limit(1))).scalars().first()
    if cfg:
        return SmtpParams(host=cfg.host, port=cfg.port, username=cfg.username,
                          password=decrypt_password(cfg.password_enc) if cfg.password_enc else None,
                          sender=cfg.sender_email, starttls=bool(cfg.use_tls), verify=cfg.verify_certs is not False)
    settings = (await db.execute(select(DomainSettings).limit(1))).scalars().first()
    if settings and settings.smtp_source == "system":
        raise SmtpNotConfigured("SMTP לא מוגדר (ניהול → SMTP)")
    return await resolve_smtp(db, settings)


async def resolve_smtp(db: AsyncSession, settings: DomainSettings | None = None) -> SmtpParams:
    if settings is None:
        settings = (await db.execute(select(DomainSettings).limit(1))).scalars().first()
    if settings and settings.smtp_source == "system":
        cfg = (await db.execute(select(SmtpConfig).where(SmtpConfig.company_id.is_(None)).limit(1))).scalars().first()
        if not cfg:
            raise SmtpNotConfigured("SMTP המערכתי לא מוגדר (ניהול → SMTP)")
        return SmtpParams(host=cfg.host, port=cfg.port, username=cfg.username,
                          password=decrypt_password(cfg.password_enc) if cfg.password_enc else None,
                          sender=cfg.sender_email, starttls=bool(cfg.use_tls), verify=cfg.verify_certs is not False)
    if not settings or not settings.smtp_host or not settings.smtp_port:
        raise SmtpNotConfigured("SMTP לא מוגדר")
    password = None
    if settings.smtp_password_enc:
        password = decrypt_password(bytes(settings.smtp_password_enc))
    return SmtpParams(host=settings.smtp_host, port=settings.smtp_port, username=settings.smtp_username,
                      password=password, sender=settings.sender_email or settings.smtp_username or "")


@dataclass
class MailAttachment:
    filename: str
    content: bytes
    mime_type: str               # e.g. image/png, application/json
    content_id: str | None = None  # set for images referenced in the HTML as <img src="cid:...">


def _build_message(p: SmtpParams, to: list[str], subject: str, html_body: str,
                   attachments: list[MailAttachment] | None = None, reply_to: str | None = None):
    from email.mime.application import MIMEApplication
    from email.mime.image import MIMEImage
    from email.utils import formatdate, make_msgid

    msg = MIMEMultipart("mixed")
    msg["From"] = p.sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    if reply_to:
        msg["Reply-To"] = reply_to
    related = MIMEMultipart("related")
    related.attach(MIMEText(html_body, "html", "utf-8"))
    msg.attach(related)
    for a in attachments or []:
        maintype, _, subtype = a.mime_type.partition("/")
        if maintype == "image":
            part = MIMEImage(a.content, _subtype=subtype)
            if a.content_id:
                part.add_header("Content-ID", f"<{a.content_id}>")
            part.add_header("Content-Disposition", "inline", filename=a.filename)
            related.attach(part)
        else:
            part = MIMEApplication(a.content, _subtype=subtype or "octet-stream")
            part.add_header("Content-Disposition", "attachment", filename=a.filename)
            msg.attach(part)
    return msg


def _send(p: SmtpParams, to: list[str], subject: str, html_body: str,
          attachments: list[MailAttachment] | None = None, reply_to: str | None = None):
    msg = _build_message(p, to, subject, html_body, attachments, reply_to)
    ctx = ssl.create_default_context() if p.verify else ssl._create_unverified_context()
    if p.port == 465:
        server = smtplib.SMTP_SSL(p.host, p.port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(p.host, p.port, timeout=20)
        server.ehlo()
        if p.starttls or (p.starttls is None and p.port == 587):
            server.starttls(context=ctx)
            server.ehlo()
    try:
        if p.username and p.password:
            server.login(p.username, p.password)   # a login failure is an error, not ignored (M10)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


async def send_html(p: SmtpParams, to: list[str], subject: str, html_body: str,
                    attachments: list[MailAttachment] | None = None, reply_to: str | None = None) -> tuple[bool, str | None]:
    if not to:
        return False, "אין נמענים פעילים"
    try:
        await asyncio.wait_for(asyncio.to_thread(_send, p, to, subject, html_body, attachments, reply_to), 90)
        return True, None
    except Exception as e:
        log.warning("domain e-mail failed: %s", e)
        return False, str(e)[:300] or type(e).__name__
