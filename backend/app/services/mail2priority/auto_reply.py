"""
app/services/mail2priority/auto_reply.py — automatic reply to the customer after a ticket is opened.

Rules (docs/mail2priority/PLAN.md, step 9):
  - Sent only when a NEW ticket is opened (not for replies to an existing ticket,
    not for rejections [No client]/[Many Companies]/[Error]/[Shidurit]).
  - Recipient is the email's Reply-To/From; for forms (Wix/שידורית) — the email from the form.
  - The default subject contains [SCxxxxxxxx]: the customer's reply to the auto-reply lands in the ticket.
  - Loop protection: no replies to automated emails (Auto-Submitted, Precedence,
    X-Autoreply…), to no-reply/mailer-daemon, or to the mailbox's own address.
  - One auto-reply per email (autoreply_at mark in the log); a send failure does not affect the ticket.
"""
import base64
import html
import logging
import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

logger = logging.getLogger(__name__)

DEFAULT_SUBJECT = "Re: [{ticket}] {subject}"
DEFAULT_BODY = (
    "שלום {name},\n\n"
    "פנייתך התקבלה ונפתחה קריאת שירות מספר {ticket}.\n"
    "נושא: {subject}\n\n"
    "ניתן להשיב למייל זה כדי להוסיף מידע לקריאה.\n\n"
    "בברכה,\n"
    "צוות התמיכה"
)
PLACEHOLDERS = ("ticket", "name", "subject", "customer", "email")
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
SMTP_TIMEOUT = 30

_NO_REPLY_RE = re.compile(r"(^|[._+-])(no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounces?)([._+-]|@)", re.I)
_AUTO_HEADERS = ("x-autoreply", "x-autorespond", "x-auto-response-suppress")


@dataclass
class SmtpConfig:
    server: str
    port: int
    security: str          # starttls | ssl | none
    user: str
    password: str
    from_email: str
    from_name: str = ""


@dataclass
class AutoReplyConfig:
    subject: str
    body: str
    smtp: SmtpConfig
    attachment_name: str | None = None
    attachment_data: bytes | None = None
    is_mock: bool = False


def render(template: str, values: dict) -> str:
    """Substitutes {ticket}, {name}… Unknown {words} and lone braces are left as is."""
    def repl(m: re.Match) -> str:
        key = m.group(1)
        return str(values.get(key, "")) if key in PLACEHOLDERS else m.group(0)
    return re.sub(r"\{(\w+)\}", repl, template or "")


def skip_reason(msg_obj, recipient: str, own_email: str, is_form: bool) -> str | None:
    """Reason not to reply (in Hebrew) or None. msg_obj is the email.message.Message of the original email."""
    recipient = (recipient or "").strip()
    if not recipient or "@" not in recipient:
        return "אין כתובת לתשובה"
    if recipient.lower() == (own_email or "").strip().lower():
        return "הכתובת היא של תיבת המערכת עצמה"
    if _NO_REPLY_RE.search(recipient):
        return f"כתובת שלא מקבלת תשובות ({recipient})"
    if is_form:
        return None        # a form notification is automated by nature; reply to the email from the form
    auto = (msg_obj.get("Auto-Submitted") or "").strip().lower()
    if auto and auto != "no":
        return "המייל נשלח אוטומטית (Auto-Submitted)"
    if (msg_obj.get("Precedence") or "").strip().lower() in ("bulk", "junk", "list", "auto_reply"):
        return "דיוור / מייל אוטומטי (Precedence)"
    if msg_obj.get("List-Id") or msg_obj.get("List-Unsubscribe"):
        return "מייל מרשימת תפוצה"
    for header in _AUTO_HEADERS:
        if msg_obj.get(header):
            return f"מייל אוטומטי ({header})"
    return None


def body_to_html(text: str) -> str:
    paragraphs = html.escape(text or "").replace("\r\n", "\n").split("\n")
    return (
        '<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px;">'
        + "<br>".join(paragraphs) + "</div>"
    )


def build_message(cfg: AutoReplyConfig, to: str, values: dict, in_reply_to: str | None,
                  references: str | None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((cfg.smtp.from_name, cfg.smtp.from_email)) if cfg.smtp.from_name else cfg.smtp.from_email
    msg["To"] = to
    msg["Subject"] = render(cfg.subject, values).replace("\r", " ").replace("\n", " ").strip()
    msg["Message-ID"] = make_msgid(domain=cfg.smtp.from_email.split("@")[-1] or None)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = f"{references} {in_reply_to}".strip() if references else in_reply_to
    # Standard auto-reply headers: customers' mail clients will not auto-reply to it
    msg["Auto-Submitted"] = "auto-replied"
    msg["X-Auto-Response-Suppress"] = "All"
    text = render(cfg.body, values)
    msg.set_content(text)
    msg.add_alternative(body_to_html(text), subtype="html")
    if cfg.attachment_data and cfg.attachment_name:
        import mimetypes
        maintype, _, subtype = (mimetypes.guess_type(cfg.attachment_name)[0]
                                or "application/octet-stream").partition("/")
        msg.add_attachment(cfg.attachment_data, maintype=maintype, subtype=subtype,
                           filename=cfg.attachment_name)
    return msg


class SmtpSetupError(Exception):
    """SMTP settings do not suit the server (Hebrew text for the panel)."""


def _auth_ntlm(server: smtplib.SMTP, user: str, password: str) -> None:
    """
    AUTH NTLM (Exchange without LOGIN/PLAIN). The password is never sent over the wire — only the challenge response.
    """
    import spnego

    ctx = spnego.client(user, password, protocol="ntlm")
    code, resp = server.docmd("AUTH", "NTLM " + base64.b64encode(ctx.step()).decode())
    if code != 334:
        raise smtplib.SMTPAuthenticationError(code, resp)
    code, resp = server.docmd(base64.b64encode(ctx.step(base64.b64decode(resp))).decode())
    if code != 235:
        raise smtplib.SMTPAuthenticationError(code, resp)


def _login(server: smtplib.SMTP, smtp: SmtpConfig, encrypted: bool) -> None:
    """Log in with a method the server offers. No AUTH offered means no login (relay)."""
    if not smtp.user or not server.has_extn("auth"):
        return
    methods = set(server.esmtp_features.get("auth", "").upper().split())
    if methods & {"LOGIN", "PLAIN", "CRAM-MD5"}:
        if not encrypted:
            # LOGIN/PLAIN without encryption would send the password in clear text
            raise SmtpSetupError("השרת מציע התחברות בסיסמה גלויה ללא הצפנה — בחר הצפנה STARTTLS או SSL")
        server.login(smtp.user, smtp.password)
    elif "NTLM" in methods:
        _auth_ntlm(server, smtp.user, smtp.password)
    else:
        raise SmtpSetupError(f"שיטת ההתחברות של השרת לא נתמכת: {' '.join(sorted(methods))}")


def send(smtp: SmtpConfig, msg: EmailMessage) -> None:
    """Send via SMTP. Exceptions propagate to the caller."""
    context = ssl.create_default_context()
    if smtp.security == "ssl":
        server = smtplib.SMTP_SSL(smtp.server, smtp.port, timeout=SMTP_TIMEOUT, context=context)
    else:
        server = smtplib.SMTP(smtp.server, smtp.port, timeout=SMTP_TIMEOUT)
    try:
        server.ehlo()
        if smtp.security == "starttls":
            if not server.has_extn("starttls"):
                raise SmtpSetupError("השרת לא תומך ב-STARTTLS — בחר הצפנה «ללא» (או פורט/שרת אחר)")
            server.starttls(context=context)
            server.ehlo()
        _login(server, smtp, encrypted=smtp.security in ("ssl", "starttls"))
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            server.close()


def verify(smtp: SmtpConfig) -> list[str]:
    """
    Connection check for the settings page: connect, STARTTLS, log in — nothing is sent.
    Returns the steps that passed; errors propagate like in send().
    """
    steps: list[str] = []
    context = ssl.create_default_context()
    if smtp.security == "ssl":
        server = smtplib.SMTP_SSL(smtp.server, smtp.port, timeout=SMTP_TIMEOUT, context=context)
    else:
        server = smtplib.SMTP(smtp.server, smtp.port, timeout=SMTP_TIMEOUT)
    try:
        server.ehlo()
        steps.append(f"חיבור לשרת {smtp.server}:{smtp.port}" + (" (SSL)" if smtp.security == "ssl" else ""))
        if smtp.security == "starttls":
            if not server.has_extn("starttls"):
                raise SmtpSetupError("השרת לא תומך ב-STARTTLS — בחר הצפנה «ללא» (או פורט/שרת אחר)")
            server.starttls(context=context)
            server.ehlo()
            steps.append("STARTTLS")
        if smtp.user and server.has_extn("auth"):
            _login(server, smtp, encrypted=smtp.security in ("ssl", "starttls"))
            steps.append(f"התחברות בתור {smtp.user}")
        else:
            steps.append("השרת לא דורש התחברות (relay)")
    finally:
        try:
            server.quit()
        except Exception:
            server.close()
    return steps


def smtp_error_text(exc: Exception) -> str:
    """Readable SMTP error text (in Hebrew) for the log and the panel."""
    if isinstance(exc, SmtpSetupError):
        return str(exc)
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "שגיאת התחברות לשרת SMTP (שם משתמש / סיסמה)"
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "השרת דחה את כתובת הנמען"
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)) and not isinstance(exc, smtplib.SMTPException):
        return f"אין חיבור לשרת SMTP: {exc}"
    return f"שגיאת SMTP: {exc}"
