"""
System e-mails to users (docs/PROJECT_STATE.md §5.10): the login details of a new user and the temporary
password after a reset. The text and one attachment are editable by Creator (table mail_templates);
an empty subject / body means the built-in default below, which explains the first login and that the
two-factor login (Duo) must be turned on.

Placeholders: {name} {username} {email} {password} {portal_url} {admin}. The body is plain text: it is
HTML-escaped, line breaks are kept and http(s) links become clickable.
"""
import html
import logging
import mimetypes
import re
from typing import Optional

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mail_template import MailTemplate
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services.domain_email_service import MailAttachment, SmtpNotConfigured, resolve_any_smtp, send_html

log = logging.getLogger(__name__)

KEYS = ("user_welcome", "password_reset")
PLACEHOLDERS = ("name", "username", "email", "password", "portal_url", "admin", "duo_step")
MAX_ATTACHMENT = 10 * 1024 * 1024
MAX_BODY = 20000

_DUO_STEP = (
    "חובה להפעיל אימות דו-שלבי (Duo):\n"
    "   • התקינו בטלפון את האפליקציה Duo Mobile (App Store / Google Play).\n"
    "   • בפורטל לחצו על שם המשתמש שלכם בפינה העליונה ← «אימות דו-שלבי» ← «הפעל דרך Duo» והשלימו את הרישום.\n"
    "   • מעכשיו כל כניסה תדרוש, בנוסף לסיסמה, אישור באפליקציה."
)
# the user was created with two-factor already on (owner 2026-10-13): nothing to switch on — Duo enrolls at the first login
_DUO_PRESET = (
    "האימות הדו-שלבי (Duo) כבר מופעל עבורכם:\n"
    "   • התקינו בטלפון את האפליקציה Duo Mobile (App Store / Google Play).\n"
    "   • בכניסה הראשונה, אחרי הסיסמה, יופיע מסך של Duo לרישום הטלפון — עקבו אחרי ההוראות שבו.\n"
    "   • מעכשיו כל כניסה תדרוש, בנוסף לסיסמה, אישור באפליקציה."
)

DEFAULTS = {
    "user_welcome": {
        "title": "משתמש חדש — פרטי כניסה ראשונה",
        "subject": "פרטי הכניסה שלך לפורטל השירות",
        "body": (
            "שלום {name},\n\n"
            "נפתח עבורך משתמש בפורטל השירות.\n\n"
            "פרטי הכניסה הראשונה:\n"
            "כתובת הפורטל: {portal_url}\n"
            "שם משתמש: {username}\n"
            "סיסמה זמנית: {password}\n\n"
            "הוראות לכניסה הראשונה:\n"
            "1. היכנסו לכתובת הפורטל והתחברו עם שם המשתמש והסיסמה הזמנית.\n"
            "2. המערכת תבקש לבחור סיסמה חדשה ואישית (לפחות 10 תווים, בלי שם המשתמש). הסיסמה הזמנית תפסיק לעבוד.\n"
            "3. {duo_step}\n\n"
            "מטעמי אבטחה אל תעבירו את הסיסמה לאף אחד ומחקו מייל זה אחרי הכניסה הראשונה.\n"
            "אם לא ביקשתם משתמש — פנו אלינו.\n\n"
            "בברכה,\n"
            "צוות התמיכה"
        ),
    },
    "password_reset": {
        "title": "איפוס סיסמה",
        "subject": "הסיסמה שלך בפורטל השירות אופסה",
        "body": (
            "שלום {name},\n\n"
            "הסיסמה שלך בפורטל השירות אופסה על ידי מנהל המערכת.\n\n"
            "כתובת הפורטל: {portal_url}\n"
            "שם משתמש: {username}\n"
            "סיסמה זמנית: {password}\n\n"
            "מה לעשות עכשיו:\n"
            "1. היכנסו עם הסיסמה הזמנית — המערכת תבקש מיד לבחור סיסמה חדשה ואישית.\n"
            "2. כל החיבורים הקודמים שלך נותקו, יש להתחבר מחדש בכל מכשיר.\n"
            f"3. אם האימות הדו-שלבי עדיין לא פעיל אצלך — {_DUO_STEP}\n\n"
            "אם לא ביקשתם לאפס את הסיסמה — פנו אלינו מיד.\n\n"
            "בברכה,\n"
            "צוות התמיכה"
        ),
    },
}

SAMPLE = {"name": "ישראל ישראלי", "username": "israel", "email": "israel@example.com",
          "password": "Temp-Example-2026", "admin": "מנהל המערכת", "duo_step": _DUO_STEP}


def render(template: str, values: dict) -> str:
    """{placeholder} → value; unknown {words} and lone braces stay as written."""
    def repl(m: re.Match) -> str:
        key = m.group(1)
        return str(values.get(key, "")) if key in PLACEHOLDERS else m.group(0)
    return re.sub(r"\{(\w+)\}", repl, template or "")


_URL_RE = re.compile(r"(https?://[^\s<]+)")


def body_to_html(text: str) -> str:
    escaped = html.escape(text or "")
    linked = _URL_RE.sub(lambda m: f'<a href="{m.group(1)}" style="color:#1d4ed8">{m.group(1)}</a>', escaped)
    return ('<div dir="rtl" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.7;color:#0f172a;">'
            + linked.replace("\r\n", "\n").replace("\n", "<br>") + "</div>")


async def load(db: AsyncSession, key: str) -> dict:
    """The effective template: the saved text, or the default for an empty subject / body."""
    row = await db.get(MailTemplate, key)
    d = DEFAULTS[key]
    subject = (row.subject or "").strip() if row else ""
    body = (row.body or "") if row else ""
    return {
        "key": key, "title": d["title"],
        "subject": subject or d["subject"], "body": body.strip() and body or d["body"],
        "custom_subject": bool(subject), "custom_body": bool(body.strip()),
        "default_subject": d["subject"], "default_body": d["body"],
        "attachment_name": row.attachment_name if row else None,
        "attachment_size": len(row.attachment_data or b"") if row and row.attachment_data else 0,
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
        "updated_by": row.updated_by if row else None,
    }


async def portal_url(db: AsyncSession, request: Optional[Request]) -> str:
    """
    The address for links in the e-mails: the remote-access choice (ניהול → גישה מרחוק, links_via) when it is on,
    else the configured portal address (Duo settings), else the address this request came to.
    """
    from app.services import remote_access
    try:
        chosen = remote_access.public_url(await remote_access.load())
    except Exception:
        chosen = None
    if chosen:
        return chosen
    url = (await db.execute(select(SystemSettings.portal_url).order_by(SystemSettings.id).limit(1))).scalar()
    if url:
        return url.rstrip("/")
    if request is not None:
        origin = request.headers.get("origin") or ""
        if re.match(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$", origin):
            return origin.rstrip("/")
        return str(request.base_url).rstrip("/")
    return ""


async def send(db: AsyncSession, key: str, to: str, values: dict, subject_prefix: str = "") -> tuple[bool, Optional[str]]:
    """Renders the template and sends it. (ok, Hebrew error text). Never raises."""
    t = await load(db, key)
    row = await db.get(MailTemplate, key)
    attachments = []
    if row and row.attachment_data and row.attachment_name:
        attachments.append(MailAttachment(row.attachment_name, bytes(row.attachment_data),
                                          row.attachment_mime or mimetypes.guess_type(row.attachment_name)[0] or "application/octet-stream"))
    subject = (subject_prefix + render(t["subject"], values)).replace("\r", " ").replace("\n", " ").strip()
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as exc:
        return False, str(exc)
    ok, err = await send_html(smtp, [to], subject, body_to_html(render(t["body"], values)), attachments)
    if not ok:
        log.warning("user mail %s to %s failed: %s", key, to, err)
    return ok, (None if ok else f"המייל לא נשלח: {err}")


async def send_login_details(db: AsyncSession, key: str, user: User, password: str, request: Optional[Request], admin: User) -> tuple[bool, Optional[str]]:
    values = {"name": user.full_name or user.username, "username": user.username, "email": user.email,
              "password": password, "portal_url": await portal_url(db, request),
              "admin": admin.full_name or admin.username, "duo_step": _DUO_PRESET if user.mfa_enabled else _DUO_STEP}
    return await send(db, key, user.email, values)
