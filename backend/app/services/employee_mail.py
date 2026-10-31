"""
Mail to employees (owner 2026-10-27, docs/EMPLOYEE_MAIL.md): the fields a text may use ({name}, {mail}, {password}…), the
rendering for one employee, and the attachments (documents of the library or files from the computer).

Rules: `{field}` is replaced by the value of EACH recipient (a field that does not exist stays as typed); the values are
escaped in the body; «סיסמה לאתר» ({password}) is decrypted only here, only for a sender who may read it, and it is never
written to a log, the employee's history or a preview of someone who may not read it.
"""
import html
import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.documents import DocFile
from app.models.employee import Employee
from app.models.employee_mail import EmployeeMailFile, EmployeeMailTemplate
from app.services import documents as docs
from app.services import employee_fields as ef
from app.services import site_password as sp
from app.services.domain_email_service import MailAttachment
from app.utils.kb_html import sanitize_article_html

TOKEN_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
LTR = {"mail", "email", "phone", "mobile", "work_phone", "username", "password"}      # shown left-to-right inside the right-to-left text
MAX_RECIPIENTS = 100
MAX_ATTACHMENTS = 10
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024        # all the files of one mail together
MAX_FILE_BYTES = 15 * 1024 * 1024
MASK = "••••••"

# token → (label, aliases); the order is the order of the buttons
BASIC = [
    ("name", "שם מלא", ("full_name",)), ("first_name", "שם פרטי", ()), ("last_name", "שם משפחה", ()),
    ("mail", "אימייל", ("email",)), ("phone", "טלפון (נייד, אחרת עבודה)", ()), ("mobile", "טלפון נייד", ("mobile_phone",)),
    ("work_phone", "טלפון עבודה", ()), ("position", "תפקיד", ()), ("username", "שם משתמש", ()), ("company", "שם החברה", ()),
    ("password", "סיסמה לאתר", ()),
]
ALIAS = {a: t for t, _l, al in BASIC for a in al}


class MailError(Exception):
    """A user-facing (Hebrew) reason."""


def fields_for(settings: Optional[dict]) -> list[dict]:
    """The merge fields of a company: the basic ones and the company's own fields (their label, key `cf_…`)."""
    out = [{"token": t, "label": l, "sensitive": t == "password"} for t, l, _a in BASIC]
    for f in (ef.normalize_settings(settings).get("fields") or []):
        if not f.get("builtin") and f.get("key"):
            out.append({"token": f["key"], "label": f.get("label") or f["key"], "sensitive": False})
    return out


def tokens_in(*texts: str) -> set[str]:
    found = set()
    for t in texts:
        for m in TOKEN_RE.finditer(t or ""):
            found.add(ALIAS.get(m.group(1), m.group(1)))
    return found


def values_of(e: Employee, company: Optional[Company], *, password: bool) -> dict[str, str]:
    """token → text for one employee. The password only when `password` (the sender may read it)."""
    full = (e.full_name or "").strip()
    parts = full.split()
    extra = e.extra_data or {}
    v = {"name": full, "first_name": parts[0] if parts else "", "last_name": " ".join(parts[1:]), "mail": (e.email or "").strip(),
         "mobile": ef.plain_text(e.mobile_phone), "work_phone": ef.plain_text(e.work_phone), "position": ef.plain_text(e.position),
         "username": ef.plain_text(e.username), "company": company.name if company else ""}
    v["phone"] = v["mobile"] or v["work_phone"]
    for k, val in extra.items():
        v.setdefault(k, ef.plain_text(val))
    if password:
        v["password"] = (sp.decrypt(e.site_password_enc) or "") if e.site_password_enc else ""
    return v


def render(text: str, values: dict[str, str], *, as_html: bool, missing: Optional[set] = None, masked: bool = False) -> str:
    """Replace {field}; `as_html` escapes the value (and wraps left-to-right ones). A field with no value for this employee
    is replaced by an empty string and reported through `missing`; an unknown {word} stays as typed."""
    def one(m: re.Match) -> str:
        raw = m.group(1)
        t = ALIAS.get(raw, raw)
        known = t in values or t == "password"
        if not known:
            return m.group(0)
        val = values.get(t, "")
        if t == "password" and masked and val:
            val = MASK
        if not val and missing is not None:
            missing.add(t)
        if not as_html:
            return re.sub(r"\s+", " ", val).strip()
        esc = html.escape(val)
        return f'<bdi dir="ltr">{esc}</bdi>' if (t in LTR and val) else esc
    return TOKEN_RE.sub(one, text or "")


def wrap(body_html: str) -> str:
    return ('<div dir="rtl" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.55;text-align:right;color:#222">'
            + sanitize_article_html(body_html or "") + "</div>")


async def attachments_of(db: AsyncSession, refs: list[dict]) -> list[MailAttachment]:
    """Resolve [{type: doc|file, id}] to files (a library document goes out as services/documents.attachment says)."""
    if len(refs) > MAX_ATTACHMENTS:
        raise MailError(f"אפשר לצרף עד {MAX_ATTACHMENTS} קבצים למייל")
    out: list[MailAttachment] = []
    total = 0
    seen = set()
    for r in refs:
        kind, rid = r.get("type"), str(r.get("id"))
        if (kind, rid) in seen:
            continue
        seen.add((kind, rid))
        if kind == "doc":
            d = await db.get(DocFile, rid)
            if d is None:
                raise MailError("מסמך מהספרייה שצורף לא נמצא (ייתכן שנמחק)")
            try:
                name, mime, data = await docs.attachment(db, d)
            except docs.DocumentError as e:
                raise MailError(str(e))
        elif kind == "file":
            f = await db.get(EmployeeMailFile, rid)
            if f is None:
                raise MailError("קובץ שצורף לא נמצא — יש להעלות אותו שוב")
            await db.refresh(f, attribute_names=["data"])
            name, mime, data = f.name, f.mime or "application/octet-stream", bytes(f.data)
        else:
            raise MailError("סוג קובץ מצורף לא מוכר")
        total += len(data)
        if total > MAX_ATTACHMENT_BYTES:
            raise MailError("הקבצים המצורפים גדולים מדי (מקסימום 20MB יחד)")
        out.append(MailAttachment(filename=name, content=data, mime_type=mime))
    return out


async def clean_refs(db: AsyncSession, raw) -> list[dict]:
    """The attachment list of a template / a send, validated: only existing documents and files, no duplicates."""
    refs, seen = [], set()
    for r in raw or []:
        kind, rid = (r or {}).get("type"), str((r or {}).get("id") or "")
        if kind not in ("doc", "file") or not rid or (kind, rid) in seen:
            continue
        row = await db.get(DocFile if kind == "doc" else EmployeeMailFile, rid) if re.fullmatch(r"[0-9a-fA-F-]{36}", rid) else None
        if row is None:
            raise MailError("קובץ מצורף לא נמצא")
        seen.add((kind, rid))
        refs.append({"type": kind, "id": rid, "name": row.title if kind == "doc" else row.name})
    if len(refs) > MAX_ATTACHMENTS:
        raise MailError(f"אפשר לצרף עד {MAX_ATTACHMENTS} קבצים למייל")
    return refs


async def template_names(db: AsyncSession) -> dict:
    return {str(t.id): t.name for t in (await db.execute(select(EmployeeMailTemplate))).scalars().all()}
