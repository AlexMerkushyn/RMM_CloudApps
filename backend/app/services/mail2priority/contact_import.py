"""
app/services/mail2priority/contact_import.py — import of a customer's contacts from Excel into Priority.

The file is an export of the "אנשי קשר" form from Priority (or any .xlsx with the same headers).
Columns are matched by header (Hebrew) or by Priority field name; none are required.

Rules (docs/mail2priority/PLAN.md, step 8):
  - One file — one customer (chosen in the panel).
  - The email already belongs to a contact of this customer → no new contact; the other fields
    are updated (empty cells erase nothing). A row without email is matched by name.
  - The email belongs to another customer → the contact is still created for the chosen one,
    with a note in the report.
  - Priority rejected because of codes/flags (non-existent code, a second "איש קשר לשרות" for the
    customer) → retry with core fields only (name, phones, email, position); report says "נשמר חלקית".
  - The portal password (סיסמה לאתר) is sent to Priority but never shown or logged.
"""
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app.services.mail2priority.body_extractor import TZ
from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError

logger = logging.getLogger(__name__)

MAX_ROWS = 2000

# Column header → CUSTPERSONNEL_SUBFORM field. Headers are as in the Priority export.
HEADER_FIELDS = {
    "שם": "NAME",
    "שם לועזי": "ENAME",
    "שם פרטי": "FIRSTNAME",
    "שם משפחה": "LASTNAME",
    "סטטוס": "STATDES",
    "לא פעיל": "INACTIVE",
    "לטיפול": "OWNERLOGIN",
    "מין": "GENDER",
    "טלפון": "PHONENUM",
    "טלפון נייד": "CELLPHONE",
    "נייד": "CELLPHONE",
    "הגדרת תפקיד": "POSITIONDES",
    "תפקיד": "POSITIONDES",
    "תואר": "TITLEDES",
    "טלפון במשרד": "OFFICEPHONE",
    "טלפון בבית": "HOMEPHONE",
    "פקס": "FAX",
    "דואר אלקטרוני": "EMAIL",
    'דוא"ל': "EMAIL",
    "אימייל": "EMAIL",
    "מייל": "EMAIL",
    "מאשר קבלת דיוור": "MAILAPP",
    "קוד תפקיד": "POSITIONCODE",
    "מס' סוכן": "AGENTCODE",
    "איש קשר ראשי": "MAINPHONE",
    "איש קשר לשווק": "DEALFLAG",
    "איש קשר להצעה": "CPROFFLAG",
    "איש קשר להזמנה": "ORDFLAG",
    "איש קשר למשלוח": "DOCFLAG",
    "איש קשר לחשבונית": "CIVFLAG",
    "איש קשר לגיול": "TIVFLAG",
    'איש קשר להנח"ש': "FNCFLAG",
    "איש קשר לשרות": "SERVCALLFLAG",
    "איש קשר לתיק יצוא": "CONSINGEEFLAG",
    "איש קשר נוסף ליצוא": "NOTIFYFLAG",
    "מחלקה": "DEPARTMENT",
    "מקצוע": "PROFESSION",
    "שם מנהל": "MANAGERNAME",
    "שם עוזר": "ASSISTANTNAME",
    "טלפון עוזר": "ASSISTANTPHONE",
    "תאריך לידה": "BIRTHDATE10",
    "אתר": "DCODE",
    "קוד שפה": "LANG",
    "סיסמה לאתר": "EPIL_SITEPASS",
    "איש קשר לאתר שירות": "EPIL_SITESERV",
    "איש קשר ראשי לשירות": "EPIL_SITESERVMAIN",
    "גישה לאתר הלקוחות": "EPIL_SITESERV",
    "משתמש ראשי באתר הלקוחות": "EPIL_SITESERVMAIN",
}
# Export columns that Priority computes itself (description by code, etc.) — not sent.
DERIVED_HEADERS = {"תאור תפקיד", "שם סוכן", "רשום ב Pri Connect", "תאור האתר", "תמונה", "שפה"}

FIELD_LABELS = {}
for _label, _field in HEADER_FIELDS.items():
    FIELD_LABELS.setdefault(_field, _label)

FLAG_FIELDS = {
    "INACTIVE", "MAILAPP", "MAINPHONE", "DEALFLAG", "CPROFFLAG", "ORDFLAG", "DOCFLAG", "CIVFLAG",
    "TIVFLAG", "FNCFLAG", "SERVCALLFLAG", "CONSINGEEFLAG", "NOTIFYFLAG",
    "EPIL_SITESERV", "EPIL_SITESERVMAIN",
}
PHONE_FIELDS = {"PHONENUM", "CELLPHONE", "OFFICEPHONE", "HOMEPHONE", "FAX", "ASSISTANTPHONE"}
# Fields without lookups or flags: used for the retry if Priority rejected a code or flag.
CORE_FIELDS = {
    "NAME", "ENAME", "FIRSTNAME", "LASTNAME", "EMAIL", "POSITIONDES",
    "DEPARTMENT", "PROFESSION", "MANAGERNAME", "ASSISTANTNAME",
} | PHONE_FIELDS
# Field lengths per PHONEBOOK $metadata.
MAX_LEN = {
    "NAME": 37, "ENAME": 32, "FIRSTNAME": 16, "LASTNAME": 20, "STATDES": 20, "OWNERLOGIN": 20,
    "GENDER": 1, "POSITIONDES": 32, "TITLEDES": 5, "EMAIL": 68, "POSITIONCODE": 4, "AGENTCODE": 16,
    "DEPARTMENT": 16, "PROFESSION": 16, "MANAGERNAME": 24, "ASSISTANTNAME": 24, "DCODE": 6,
    "EPIL_SITEPASS": 16, **{f: 20 for f in PHONE_FIELDS},
}
EMPTY_DATE = date(1988, 1, 1)   # Priority's "empty" date in exports
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ImportFileError(Exception):
    """The file cannot be read as a contacts table."""


@dataclass
class ImportRow:
    row_no: int                       # row number in Excel
    fields: dict
    warnings: list[str] = field(default_factory=list)
    action: str = "create"            # create | update | skip
    key: dict | None = None           # key of the existing contact (for update)
    other_companies: list[str] = field(default_factory=list)
    status: str = ""                  # ok | partial | error | skipped (after import)
    message: str = ""

    @property
    def email(self) -> str:
        return (self.fields.get("EMAIL") or "").strip().lower()

    def summary(self) -> dict:
        """Row for the panel — without the portal password."""
        f = self.fields
        return {
            "row_no": self.row_no,
            "name": f.get("NAME", ""),
            "email": f.get("EMAIL", ""),
            "phone": next((f[k] for k in ("PHONENUM", "CELLPHONE", "OFFICEPHONE") if f.get(k)), ""),
            "position": f.get("POSITIONDES", ""),
            "action": self.action,
            "warnings": self.warnings,
            "other_companies": self.other_companies,
            "has_password": bool(f.get("EPIL_SITEPASS")),
            "fields_count": len(f),
            "status": self.status,
            "message": self.message,
        }


def _norm_header(value) -> str:
    text = str(value or "").replace("״", '"').replace("׳", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text).strip()


def _cell_value(fld: str, value):
    """Cell value → value for Priority (None means empty)."""
    if value is None:
        return None
    if fld == "BIRTHDATE10":
        if isinstance(value, datetime):
            value = value.date()
        if isinstance(value, date):
            if value == EMPTY_DATE:
                return None
            return datetime(value.year, value.month, value.day, tzinfo=TZ).isoformat()
        return None
    if fld == "LANG":
        try:
            return int(value) or None
        except (TypeError, ValueError):
            return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text:
        return None
    if fld in FLAG_FIELDS:
        # Flags: only an explicit "yes". "N"/empty change nothing.
        return "Y" if text.upper() in ("Y", "YES", "כן", "1", "TRUE", "V", "✓") else None
    if fld in PHONE_FIELDS and isinstance(value, int) and len(text) in (8, 9):
        text = "0" + text   # Excel drops the leading zero of a number stored as numeric
    return text


def parse_workbook(data: bytes) -> tuple[list[ImportRow], list[str]]:
    """Reads the first sheet of an .xlsx. Returns the rows and a list of unrecognized columns."""
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ImportFileError("הקובץ אינו קובץ Excel תקין (‎.xlsx)") from exc
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        header = None
        header_row = 0
        for header_row, values in enumerate(rows, 1):
            if any(v not in (None, "") for v in values):
                header = values
                break
        if header is None:
            raise ImportFileError("הקובץ ריק")

        columns: dict[int, str] = {}
        ignored: list[str] = []
        for idx, raw in enumerate(header):
            label = _norm_header(raw)
            if not label:
                continue
            fld = HEADER_FIELDS.get(label) or (label.upper() if label.upper() in FIELD_LABELS else None)
            if fld and fld not in columns.values():
                columns[idx] = fld
            elif label not in DERIVED_HEADERS and not fld:
                ignored.append(label)
        if not columns:
            raise ImportFileError("לא נמצאו עמודות מוכרות (שם, טלפון, דואר אלקטרוני…) בשורה הראשונה")

        result: list[ImportRow] = []
        for row_no, values in enumerate(rows, header_row + 1):
            fields: dict = {}
            for idx, fld in columns.items():
                val = _cell_value(fld, values[idx] if idx < len(values) else None)
                if val is not None:
                    fields[fld] = val
            if not fields:
                continue
            if len(result) >= MAX_ROWS:
                raise ImportFileError(f"בקובץ יותר מ-{MAX_ROWS} אנשי קשר — יש לפצל אותו")
            result.append(_normalize_row(ImportRow(row_no, fields)))
        return result, ignored
    finally:
        wb.close()


def _words(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _normalize_row(row: ImportRow) -> ImportRow:
    f = row.fields
    if not f.get("NAME"):
        # Priority will not create a contact without a name ("חסר שם")
        fallback = " ".join(p for p in (f.get("FIRSTNAME"), f.get("LASTNAME")) if p) \
            or f.get("ENAME") or (f.get("EMAIL") or "").split("@")[0]
        if fallback:
            f["NAME"] = fallback
            row.warnings.append(f"חסר שם — נלקח «{fallback}»")
    for fld, limit in MAX_LEN.items():
        val = f.get(fld)
        if isinstance(val, str) and len(val) > limit:
            f[fld] = val[:limit]
            if fld != "EPIL_SITEPASS":
                row.warnings.append(f"{FIELD_LABELS.get(fld, fld)} קוצר ל-{limit} תווים")
    if f.get("EMAIL") and not EMAIL_RE.match(f["EMAIL"]):
        row.warnings.append(f"כתובת דוא\"ל לא תקינה: {f['EMAIL']}")
    if not f.get("NAME"):
        row.action = "skip"
        row.message = "אין שם, דוא\"ל או שם לועזי — אי אפשר ליצור איש קשר"
    return row


def plan_rows(
    rows: list[ImportRow],
    custname: str,
    company_contacts: list[dict],
    email_index: dict[str, list[dict]],
) -> list[ImportRow]:
    """For each row decides: create, update the customer's existing contact, or skip."""
    by_email = {(c.get("EMAIL") or "").strip().lower(): c for c in company_contacts if c.get("EMAIL")}
    by_name = {(c.get("NAME") or "").strip(): c for c in company_contacts}
    seen: dict[str, int] = {}

    for row in rows:
        if row.action == "skip":
            continue
        email = row.email
        if email:
            if email in seen:
                row.action = "skip"
                row.message = f"הכתובת כבר מופיעה בקובץ בשורה {seen[email]}"
                continue
            seen[email] = row.row_no
        existing = by_email.get(email) if email else by_name.get(row.fields["NAME"])
        if existing:
            row.action = "update"
            row.key = {"NAME": existing.get("NAME"), "FIRM": existing.get("FIRM")}
        else:
            row.action = "create"
            same_name = by_name.get(row.fields["NAME"])
            if same_name:
                row.warnings.append("ללקוח כבר יש איש קשר באותו שם עם כתובת אחרת")
        if email:
            others = {}
            for rec in email_index.get(email, []):
                cust = (rec.get("CUSTNAME") or "").strip()
                if cust and cust != custname:
                    others[cust] = (rec.get("CUSTDES") or "").strip()
            row.other_companies = [f"{c} {d}".strip() for c, d in sorted(others.items())]
    return rows


def execute_row(client: PriorityAPIClient, custname: str, row: ImportRow) -> None:
    """Creates/updates the contact in Priority and stores the outcome in row.status/row.message."""
    if row.action == "skip":
        row.status = "skipped"
        return

    def send(fields: dict) -> str:
        """Writes the row; returns a note when Priority kept another name than the file's."""
        if row.action != "update":
            client.create_company_contact(custname, fields)
            return ""
        # NAME is part of the subform's key — Priority answers its PATCH «200» and keeps the old name (2026-11-23):
        # the other columns go to the subform, a new name through PHONEBOOK, and the answer is checked
        new, old = _words(fields.get("NAME")), _words(row.key.get("NAME"))
        rest = {k: v for k, v in fields.items() if k != "NAME"}
        if rest:
            client.update_company_contact(custname, row.key, rest)
        if not new or sorted(new.split()) == sorted(old.split()):
            return ""
        answer = client.rename_contact(row.key, fields["NAME"])
        kept = _words((answer or {}).get("NAME")) if answer else new
        if sorted(kept.split()) != sorted(new.split()):
            return f"השם לא שונה ב-Priority (נשאר «{kept or old}»)"
        return ""

    try:
        note = send(row.fields)
        row.status = "partial" if note else "ok"
        row.message = ("עודכן" if row.action == "update" else "נוצר") + (f" · {note}" if note else "")
        return
    except PriorityError as exc:
        first_error = str(exc)
        core = {k: v for k, v in row.fields.items() if k in CORE_FIELDS}
        if exc.transient or core == row.fields or not core.get("NAME"):
            row.status, row.message = "error", first_error
            return

    try:
        note = send(core)
        dropped = ", ".join(FIELD_LABELS.get(k, k) for k in row.fields if k not in CORE_FIELDS)
        row.status = "partial"
        row.message = f"נשמרו רק הפרטים הבסיסיים (לא נשמרו: {dropped}). Priority דחה: {first_error}" + (f" · {note}" if note else "")
    except PriorityError as exc:
        row.status, row.message = "error", str(exc)
