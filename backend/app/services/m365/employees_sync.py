"""
Microsoft 365 users → the company's employees («עובדים», docs/m365/README.md § עובדים).

Automatic after every sync (owner's rule 2026-10-05: users appear on the portal first; Priority gets them only after
an approval). Which users: people with a paid license (and, with the tenant option, members without one) — never
guests, shared mailboxes or rooms. Matching: the stored M365 id, then the e-mail, then the exact name of an employee
that is not linked yet. Values from M365 overwrite the M365 fields; an empty M365 value never erases. A user who was
disabled or removed in M365 gets a termination date; one who comes back loses it.
Own fields the company needs (department, first / last name, manager…) are added to its employee schema once.
"""
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.m365 import M365Tenant, M365User
from app.services import employee_fields as ef

# (label, M365User attribute, type, shown in the table) — custom fields the sync fills
EXTRA = [
    ("שם פרטי", "given_name", "text", False), ("שם משפחה", "surname", "text", False), ("מחלקה", "department", "text", True),
    ("מיקום משרד", "office", "text", False), ("מנהל/ת", "manager", "text", False), ("מספר עובד", "employee_no", "text", False),
    ("עיר", "city", "text", False),
]
EXTRA_ALIASES = {"שם פרטי": {"first name"}, "שם משפחה": {"last name"}, "מחלקה": {"department", "אגף"},
                 "מנהל/ת": {"מנהל", "מנהלת", "manager", "מנהל ישיר"}, "מספר עובד": {"employee id", "מס עובד", "מס' עובד"}}


def il_phone(value: Optional[str]) -> str:
    """An Israeli phone in the local format: +972 50 123 4567 / 0501234567 → 050-1234567; 03 555 1234 → 03-5551234.
    Anything else (foreign, extension) is kept as written."""
    raw = (value or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00972"):
        digits = "0" + digits[5:]
    elif digits.startswith("972"):
        digits = "0" + digits[3:]
    if re.fullmatch(r"05\d{8}|07\d{8}", digits):
        return f"{digits[:3]}-{digits[3:]}"
    if re.fullmatch(r"0[23489]\d{7}", digits):
        return f"{digits[:2]}-{digits[2:]}"
    if re.fullmatch(r"1[58]00\d{6}", digits):
        return f"{digits[:4]}-{digits[4:]}"
    return raw


def importable(u: M365User, options: dict) -> bool:
    if u.kind == "person":
        return True
    return bool(options.get("import_unlicensed")) and u.kind == "unlicensed"


def values_of(u: M365User) -> dict:
    """The employee values of a Microsoft 365 user (built-in fields + the EXTRA labels)."""
    phones = [p for p in (u.business_phones or []) if p]
    out = {"full_name": (u.display_name or u.upn or "").strip(), "email": (u.mail or u.upn or "").strip().lower(),
           "mobile_phone": il_phone(u.mobile_phone), "work_phone": il_phone(phones[0]) if phones else "",
           "position": (u.job_title or "").strip(), "username": (u.upn or "").strip()}
    for label, attr, _, _ in EXTRA:
        out[label] = (getattr(u, attr) or "").strip()
    return out


def _ensure_fields(settings: dict) -> tuple[dict, dict, bool]:
    """{EXTRA label: field key} — an existing visible field with that name, or a new custom field."""
    by_norm = {ef._norm(f["label"]): f for f in settings["fields"] if f["visible"] and not f["builtin"]}
    keys, changed = {}, False
    for label, _, type_, in_table in EXTRA:
        names = {ef._norm(label)} | {ef._norm(a) for a in EXTRA_ALIASES.get(label, set())}
        f = next((by_norm[n] for n in names if n in by_norm), None)
        if not f:
            if len(settings["fields"]) >= ef.MAX_FIELDS:
                continue
            f = {"key": ef.new_field_key(), "label": label, "type": type_, "builtin": False, "visible": True,
                 "in_table": in_table, "required": False, "options": []}
            settings["fields"].append(f)
            changed = True
        keys[label] = f["key"]
    return settings, keys, changed


async def sync_company(db: AsyncSession, tenant: M365Tenant, options: dict) -> dict:
    company = await db.get(Company, tenant.company_id)
    if not company:
        return {}
    settings = ef.normalize_settings(company.employee_settings)
    settings, extra_keys, schema_changed = _ensure_fields(settings)
    meaning = {m: ef.meaning_field(settings, m) for m in ("email", "mobile_phone", "work_phone")}

    users = (await db.execute(select(M365User).where(M365User.tenant_ref == tenant.id))).scalars().all()
    employees = (await db.execute(select(Employee).where(Employee.company_id == company.id))).scalars().all()
    by_ext = {e.external_id: e for e in employees if e.external_id}

    def email_of(e: Employee) -> str:
        extra = e.extra_data or {}
        return (e.email or extra.get(meaning["email"] or "") or "").strip().lower()

    by_email = {}
    for e in employees:
        if email_of(e):
            by_email.setdefault(email_of(e), e)
    by_name = {}
    for e in employees:
        if not e.external_id:
            by_name.setdefault((e.full_name or "").strip(), e)

    now = datetime.now(timezone.utc)
    counts = {"created": 0, "updated": 0, "terminated": 0, "restored": 0, "unchanged": 0, "fields_added": int(schema_changed)}
    for u in users:
        # an employee only while the user is enabled, in the tenant and still a person (license removed, turned into
        # a shared mailbox, blocked or deleted = left the company)
        wanted = u.deleted_at is None and bool(u.enabled) and importable(u, options)
        v = values_of(u)
        emp = by_ext.get(u.object_id)
        if emp is None and wanted:
            emp = by_email.get(v["email"]) if v["email"] else None
            if emp is not None and emp.external_id and emp.external_id != u.object_id:
                emp = None
            if emp is None and v["full_name"]:
                emp = by_name.get(v["full_name"])
                if emp is not None and emp.external_id:
                    emp = None
        if emp is None:
            if not wanted:
                continue
            emp = Employee(company_id=company.id, full_name=v["full_name"] or "—", extra_data={})
            db.add(emp)
            counts["created"] += 1
            created = True
        else:
            created = False
        before = (emp.full_name, emp.email, emp.mobile_phone, emp.work_phone, emp.position, emp.username, dict(emp.extra_data or {}),
                  emp.terminated_date)
        for k in ("full_name", "email", "mobile_phone", "work_phone", "position", "username"):
            if v[k]:
                setattr(emp, k, v[k])
        extra = dict(emp.extra_data or {})
        for m, key in meaning.items():           # the company keeps e.g. the e-mail in its own «מייל» field
            if key and key not in ef.BUILTIN_KEYS and v.get(m):
                extra[key] = v[m]
        for label, key in extra_keys.items():
            if v.get(label):
                extra[key] = v[label]
        emp.extra_data = extra
        emp.source, emp.external_id, emp.synced_at = "m365", u.object_id, now
        if wanted and emp.terminated_date is not None:
            emp.terminated_date = None
            counts["restored"] += 1
        elif not wanted and emp.terminated_date is None:
            emp.terminated_date = u.deleted_at or now
            counts["terminated"] += 1
        after = (emp.full_name, emp.email, emp.mobile_phone, emp.work_phone, emp.position, emp.username, dict(emp.extra_data or {}),
                 emp.terminated_date)
        if not created and after == before:
            counts["unchanged"] += 1
        elif not created:
            counts["updated"] += 1
    if schema_changed:
        company.employee_settings = settings
    await db.flush()
    return counts
