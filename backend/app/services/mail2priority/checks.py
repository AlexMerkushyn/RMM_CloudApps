"""
app/services/mail2priority/checks.py — connection tests of the settings page (not in the original).

Each check uses the values currently typed in the form (an empty password = the stored one),
never changes anything on the servers and returns {"ok", "message", "details": [...]}.
Blocking (IMAP / HTTP / SMTP): the router runs them in a thread pool.
"""
from datetime import date

from imap_tools import AND

from app.services.mail2priority.auto_reply import SmtpConfig, smtp_error_text, verify
from app.services.mail2priority.imap_rewriter import PRIORITY_FOLDER
from app.services.mail2priority.mail_worker import imap_error_text, open_mailbox
from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError

CHECK_TIMEOUT = 20


def _result(ok: bool, message: str, details: list[str]) -> dict:
    return {"ok": ok, "message": message, "details": details}


def check_priority(base_url: str, user: str, password: str) -> dict:
    base_url = (base_url or "").strip()
    if not base_url.lower().startswith(("http://", "https://")):
        return _result(False, "כתובת הבסיס חייבת להתחיל ב-https:// (או http://)", [])
    if not user or not password:
        return _result(False, "יש למלא שם משתמש וסיסמת API", [])
    client = PriorityAPIClient(base_url, user, password, is_mock=False, timeout=CHECK_TIMEOUT)
    from app.services.priority_sync.port import counter
    client.on_call = counter("check")
    details: list[str] = []
    try:
        # $select is mandatory on PHONEBOOK: without it the portal passwords are returned
        client._request("GET", "PHONEBOOK", params={"$select": "PHONE", "$top": 1}, retries=1)
        details.append("אנשי קשר (PHONEBOOK): גישה תקינה")
        client._request("GET", "CUSTOMERS", params={"$select": "CUSTNAME", "$top": 1}, retries=1)
        details.append("לקוחות (CUSTOMERS): גישה תקינה")
        client._request("GET", "DOCUMENTS_Q", params={"$select": "DOCNO", "$top": 1}, retries=1)
        details.append("קריאות שירות (DOCUMENTS_Q): גישה תקינה")
    except PriorityError as exc:
        text = str(exc)
        if exc.status == 401:
            text = "שם משתמש או סיסמה שגויים (401)"
        elif exc.status == 404:
            text = "הכתובת לא נמצאה (404) — בדוק את כתובת הבסיס (…/odata/Priority/tabula.ini/<חברה>/)"
        elif exc.status is None and "Timeout" in text:
            text = f"אין תגובה מהשרת תוך {CHECK_TIMEOUT} שניות: {text}"
        return _result(False, f"Priority: {text}", details)
    finally:
        client.close()
    return _result(True, "החיבור ל-Priority תקין", details)


def check_imap(server: str, port: int, email: str, password: str, folder: str, since: date | None) -> dict:
    if not server or not email or not password:
        return _result(False, "יש למלא שרת, כתובת דואר וסיסמה", [])
    folder = folder or "INBOX"
    details: list[str] = []
    try:
        with open_mailbox(server, port, timeout=CHECK_TIMEOUT) as mb:
            details.append(f"חיבור לשרת {server}:{port}" + (" (STARTTLS)" if int(port) == 143 else " (SSL)"))
            mb.login(email, password, initial_folder=None)
            details.append(f"התחברות בתור {email}")
            names = [f.name for f in mb.folder.list()]
            if folder not in names:
                shown = ", ".join(names[:15]) + ("…" if len(names) > 15 else "")
                return _result(False, f"התיקייה «{folder}» לא נמצאה בתיבה", details + [f"תיקיות קיימות: {shown}"])
            mb.folder.set(folder)
            total = mb.folder.status(folder, ["MESSAGES"]).get("MESSAGES")
            details.append(f"תיקייה {folder}: {total} מיילים")
            if since:
                count = len(mb.uids(AND(date_gte=since, deleted=False)))
                details.append(f"מיילים מ-{since:%d/%m/%Y} שייסרקו: {count}")
            details.append(f"תיקייה {PRIORITY_FOLDER}: " + ("קיימת" if PRIORITY_FOLDER in names else "תיווצר בסריקה הראשונה"))
    except Exception as exc:
        return _result(False, imap_error_text(exc, server, port), details)
    return _result(True, "החיבור לתיבת הדואר תקין", details)


def check_smtp(smtp: SmtpConfig) -> dict:
    if not smtp.server:
        return _result(False, "לא הוגדר שרת SMTP (וגם לא שרת IMAP)", [])
    try:
        details = verify(smtp)
    except Exception as exc:
        text = smtp_error_text(exc)
        if isinstance(exc, (TimeoutError,)) or getattr(exc, "errno", None) == 110:
            text = f"אין תגובה מהשרת {smtp.server}:{smtp.port} (תם הזמן) — הפורט חסום בדרך או אצל ספק הדואר"
        return _result(False, text, [])
    return _result(True, "החיבור לשרת SMTP תקין (לא נשלח מייל)", details)
