"""
app/services/mail2priority/form_parser.py — parsing of ticket-opening form emails.

Such emails do not come from the customer, so the customer is identified by the form fields:
email (if present and found in Priority), otherwise by phone.

Supported forms:

1. Wix — the "טופס פתיחת קריאת שירות" form on the website
   (From: service@cloudapps.co.il, Sender: *@wixemails.com). Labels with a colon:

       Submission summary:
       שם:            אלכס
       שם החברה:      בודק
       דוא"ל:         alex.tester@example.com
       טלפון:         0501112233
       תיאור מדויק של הבעיה:
       ...
       View Submissions

2. Shidurit — the "שידורית מענה אנושי לעסקים" call center (From: message@shidurit.com).
   Labels without a colon; email is often empty or wrong, but there is almost always a phone:

       שם המתקשר      ישראל
       שם החברה       חברה לדוגמה בע"מ
       טלפון לחזרה    050-1234567
       מהות התקלה     קריאה פתוחה להתקנה לסגור
       מייל - חובה    logistics@example.org
       הודעת סיום     אנחנו מטפלים בפנייתך, תודה
       הערות:         שיחה מזוהה - 0501234567
       שידורית שירות לקוחות 03-7654321
"""
import re
from dataclasses import dataclass, field

from app.services.mail2priority.body_extractor import _html_to_text, _normalize_lines

SOURCE_WIX = "wix"
SOURCE_SHIDURIT = "shidurit"

_EMAIL_RE = re.compile(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+")
_PHONE_RE = re.compile(r"(?:\+?972[\s-]?|0)\d(?:[\s-]?\d){7,8}")
_COLON_LABEL_RE = re.compile(r"^(.{1,40}):$")


@dataclass
class FormSubmission:
    source: str
    email: str = ""
    name: str = ""
    company: str = ""
    phones: list[str] = field(default_factory=list)
    description: str = ""
    notes: str = ""
    # Extra fields for the ticket text: [(label, value)]
    details: list[tuple[str, str]] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def phone(self) -> str:
        return self.phones[0] if self.phones else ""


# ─── Common helpers ───────────────────────────────────────────────────────────
def _norm_label(label: str) -> str:
    return label.strip().rstrip(":").strip().lower().replace("׳", "'").replace("״", '"')


def _body_lines(html_body: str | None, text_body: str | None) -> list[str]:
    text = _html_to_text(html_body, cut_quotes=False) if html_body else ""
    if not text.strip():
        text = text_body or ""
    return _normalize_lines(text)


def _parse_pairs(lines: list[str], known_labels: set[str], end_markers: tuple[str, ...]) -> dict[str, str]:
    """
    "label → value" pairs. A label is a line from known_labels (with or without a colon)
    or any short line ending with a colon. The value is the lines up to the next label.
    """
    fields: dict[str, str] = {}
    label: str | None = None
    values: list[str] = []

    def commit() -> None:
        if label is not None and label not in fields:
            fields[label] = "\n".join(v for v in values if v).strip()

    for line in lines:
        low = line.lower()
        if any(low.startswith(m) for m in end_markers):
            break
        if _norm_label(line) in known_labels or _COLON_LABEL_RE.match(line):
            commit()
            label, values = _norm_label(line), []
        elif label is not None:
            values.append(line)
    commit()
    return fields


def _first(fields: dict[str, str], labels: set[str]) -> str:
    return next((fields[k] for k in fields if k in labels and fields[k]), "")


def _find_email(*texts: str) -> str:
    for t in texts:
        m = _EMAIL_RE.search(t or "")
        if m:
            return m.group(0)
    return ""


def _find_phones(*texts: str) -> list[str]:
    phones: list[str] = []
    for t in texts:
        for m in _PHONE_RE.finditer(t or ""):
            if m.group(0) not in phones:
                phones.append(m.group(0))
    return phones


# ─── Wix ──────────────────────────────────────────────────────────────────────
_WIX_MARKERS = ("submitted your form", "submission summary")
_WIX_END = ("view submissions", "if you think this submission", "this email was sent")
_WIX_EMAIL = {'דוא"ל', "דואל", "אימייל", "מייל", "email", "e-mail", "mail"}
_WIX_NAME = {"שם", "שם מלא", "name", "full name"}
_WIX_COMPANY = {"שם החברה", "חברה", "company", "company name"}
_WIX_PHONE = {"טלפון", "נייד", "phone", "mobile"}
_WIX_DESCRIPTION = {"תיאור מדויק של הבעיה", "תיאור הבעיה", "תיאור", "פירוט", "הודעה", "message", "description"}


def _parse_wix(lines: list[str], reply_to: tuple[str, ...]) -> FormSubmission:
    start = next((i + 1 for i, l in enumerate(lines) if l.lower().startswith("submission summary")), 0)
    body = [l for l in lines[start:]]
    # The "View Submissions" button is sometimes split across two lines
    body = body[:next((i for i, l in enumerate(body) if l.lower() == "view"), len(body))]
    fields = _parse_pairs(body, set(), _WIX_END)

    sub = FormSubmission(source=SOURCE_WIX, fields=fields)
    sub.email = _find_email(_first(fields, _WIX_EMAIL)) or _find_email(*reply_to)
    sub.name = _first(fields, _WIX_NAME)
    sub.company = _first(fields, _WIX_COMPANY)
    sub.phones = _find_phones(_first(fields, _WIX_PHONE))
    sub.description = _first(fields, _WIX_DESCRIPTION)
    sub.details = [("שם", sub.name), ("חברה", sub.company), ("טלפון", sub.phone), ('דוא"ל', sub.email)]
    return sub


# ─── Shidurit ────────────────────────────────────────────────────────────────
_SHID_END = ("שידורית שירות לקוחות",)
_SHID_NAME = {"שם המתקשר", "שם הפונה", "שם"}
_SHID_COMPANY = {"שם החברה", "חברה"}
_SHID_PHONE = {"טלפון לחזרה", "טלפון", "נייד"}
_SHID_DESCRIPTION = {"מהות התקלה", "מהות הפנייה", "תיאור התקלה", "פירוט"}
_SHID_EMAIL = {"מייל - חובה", "מייל", 'דוא"ל', "אימייל", "email"}
_SHID_NOTES = {"הערות"}
_SHID_CALLER_ID = {"שיחה מזוהה"}
_SHID_REQUEST_NO = {"מספר פנייה"}
_SHID_AGENT = {"נציג שידורית"}
_SHID_LABELS = (
    _SHID_NAME | _SHID_COMPANY | _SHID_PHONE | _SHID_DESCRIPTION | _SHID_EMAIL | _SHID_NOTES
    | _SHID_CALLER_ID | _SHID_REQUEST_NO | _SHID_AGENT | {"תאריך", "הודעת סיום"}
)


def _is_shidurit(lines: list[str], from_: str) -> bool:
    if "shidurit" in (from_ or "").lower():
        return True
    text = "\n".join(lines)
    return "שידורית" in text and ("טלפון לחזרה" in text or "מהות התקלה" in text)


def _parse_shidurit(lines: list[str]) -> FormSubmission:
    fields = _parse_pairs(lines, _SHID_LABELS, _SHID_END)
    sub = FormSubmission(source=SOURCE_SHIDURIT, fields=fields)
    sub.name = _first(fields, _SHID_NAME)
    sub.company = _first(fields, _SHID_COMPANY)
    sub.email = _find_email(_first(fields, _SHID_EMAIL))
    sub.description = _first(fields, _SHID_DESCRIPTION)
    sub.notes = _first(fields, _SHID_NOTES)
    # Callback phone + the number the call came from ("שיחה מזוהה"), including from the notes
    sub.phones = _find_phones(_first(fields, _SHID_PHONE), _first(fields, _SHID_CALLER_ID), sub.notes)
    sub.details = [
        ("שם המתקשר", sub.name), ("חברה", sub.company), ("טלפון לחזרה", _first(fields, _SHID_PHONE)),
        ("מייל", sub.email), ("מספר פנייה", _first(fields, _SHID_REQUEST_NO)),
        ("נציג", _first(fields, _SHID_AGENT)),
    ]
    return sub


# ─── Module API ───────────────────────────────────────────────────────────────
def parse_form(
    html_body: str | None, text_body: str | None,
    reply_to: tuple[str, ...] = (), from_: str = "",
) -> FormSubmission | None:
    """Form fields, or None if the email is not a form."""
    raw = f"{html_body or ''} {text_body or ''}".lower()
    if any(m in raw for m in _WIX_MARKERS):
        return _parse_wix(_body_lines(html_body, text_body), reply_to)
    if "שידורית" in raw or "shidurit" in raw or "shidurit" in (from_ or "").lower():
        lines = _body_lines(html_body, text_body)
        if _is_shidurit(lines, from_):
            return _parse_shidurit(lines)
    return None


def form_subject(sub: FormSubmission) -> str:
    """Ticket subject: the first line of the problem description."""
    first = next((l.strip() for l in sub.description.splitlines() if l.strip()), "")
    return first.rstrip(",.;:") or "פנייה מטופס"


def form_ticket_body(sub: FormSubmission) -> str:
    """Ticket text: problem description, notes and the details given in the form."""
    parts = [sub.description.strip()] if sub.description.strip() else []
    if sub.notes.strip():
        parts.append(f"הערות: {sub.notes.strip()}")
    details = [f"{label}: {value}" for label, value in sub.details if value]
    if details:
        title = "פרטים משידורית" if sub.source == SOURCE_SHIDURIT else "פרטים מהטופס"
        parts.append(f"{title}: " + " | ".join(details))
    return "\n\n".join(parts)
