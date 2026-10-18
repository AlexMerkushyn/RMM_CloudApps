"""
Microsoft 365 users → the company's employees («עובדים», docs/m365/README.md § עובדים).

Automatic after every sync (owner's rule 2026-10-05: users appear on the portal first; Priority gets them only after
an approval). Which users: people with a paid license (and, with the tenant option, members without one) — never
guests, shared mailboxes or rooms. Matching: the stored M365 id, then the e-mail, then the exact name of an employee
that is not linked yet. Values from M365 overwrite the M365 fields; an empty M365 value never erases. A user who was
disabled or removed in M365 gets a termination date; one who comes back loses it.
Own fields the company needs (department, first / last name, manager…) are added to its employee schema once.

One field model with Priority (2026-10-08): an M365 value goes into the employee field that is linked to the Priority contact
column (`priority` — FIRSTNAME, LASTNAME, DEPARTMENT, MANAGERNAME, ENAME; the built-in fields NAME / EMAIL / CELLPHONE /
PHONENUM / POSITIONDES); an existing field with the same name is linked instead of a twin. What M365 brings waits for an
approval before it goes to Priority: employee.m365_pending = {"new"} / {"fields": [columns]} / {"status"} (a termination
without the auto_deactivate option) — services/priority_sync/approval.py; the employees ↔ Priority sync holds it until then.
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

# (label, M365User attribute, type, shown in the table, Priority contact column) — custom fields the sync fills
EXTRA = [
    ("שם פרטי", "given_name", "text", False, "FIRSTNAME"), ("שם משפחה", "surname", "text", False, "LASTNAME"),
    ("מחלקה", "department", "text", True, "DEPARTMENT"), ("מיקום משרד", "office", "text", False, None),
    ("מנהל/ת", "manager", "text", False, "MANAGERNAME"), ("מספר עובד", "employee_no", "text", False, None),
    ("עיר", "city", "text", False, None), ("שם באנגלית", "english_name", "text", False, "ENAME"),
]
EXTRA_ALIASES = {"שם פרטי": {"first name"}, "שם משפחה": {"last name"}, "מחלקה": {"department", "אגף"},
                 "מנהל/ת": {"מנהל", "מנהלת", "manager", "מנהל ישיר", "שם המנהל"}, "מספר עובד": {"employee id", "מס עובד", "מס' עובד"},
                 "שם באנגלית": {"english name"}}
# built-in employee fields ↔ Priority columns (the same as services/priority_sync/columns.py)
BUILTIN_COLUMNS = {"full_name": "NAME", "email": "EMAIL", "mobile_phone": "CELLPHONE", "work_phone": "PHONENUM", "position": "POSITIONDES"}
# the Priority columns M365 owns for an employee that came from it (Priority does not overwrite them on the portal)
M365_COLUMNS = set(BUILTIN_COLUMNS.values()) | {c for *_, c in EXTRA if c}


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
    for label, attr, _, _, _ in EXTRA:
        if attr == "english_name":
            continue
        out[label] = (getattr(u, attr) or "").strip()
    out["שם באנגלית"] = out["full_name"] if re.fullmatch(r"[A-Za-z][A-Za-z .'\-]*", out["full_name"] or "") else ""
    return out


def _ensure_fields(settings: dict, labels: Optional[dict] = None) -> tuple[dict, dict, bool]:
    """{EXTRA label: field key}: the field linked to the Priority column, else an existing visible field with that name
    (then linked to the column), else a new custom field (linked, named like the Priority sync names it)."""
    labels = labels or {}
    changed = False
    by_col = {f.get("priority"): f for f in settings["fields"] if f.get("priority")}
    for key, col in BUILTIN_COLUMNS.items():          # the built-in fields carry their column too
        if col not in by_col:
            f = next(x for x in settings["fields"] if x["key"] == key)
            f["priority"] = col
            by_col[col] = f
            changed = True
    by_norm = {ef._norm(f["label"]): f for f in settings["fields"] if f["visible"] and not f["builtin"]}
    keys = {}
    for label, _, type_, in_table, col in EXTRA:
        f = by_col.get(col) if col else None
        if f is None:
            names = {ef._norm(label)} | {ef._norm(a) for a in EXTRA_ALIASES.get(label, set())}
            f = next((by_norm[n] for n in names if n in by_norm and (not col or not by_norm[n].get("priority"))), None)
            if f is not None and col:
                f["priority"] = col
                by_col[col] = f
                changed = True
        if f is None:
            if len(settings["fields"]) >= ef.MAX_FIELDS:
                continue
            f = {"key": ef.new_field_key(), "label": (labels.get(col) if col else None) or label, "type": type_, "builtin": False,
                 "visible": True, "in_table": in_table, "required": False, "options": []}
            if col:
                f["priority"] = col
                by_col[col] = f
            settings["fields"].append(f)
            changed = True
        keys[label] = f["key"]
    return settings, keys, changed


def _linked(e: Employee, settings: dict) -> dict:
    """The values of the Priority-linked fields of an employee (to see what M365 changed)."""
    from app.services.priority_sync.engine import canon, portal_raw
    return {f["priority"]: canon(f["priority"], portal_raw(e, f)) for f in settings["fields"] if f.get("priority")}


def _pend(e: Employee, new: bool = False, fields=(), status: bool = False) -> None:
    p = dict(e.m365_pending or {})
    if new:
        p["new"] = True
    if fields:
        p["fields"] = sorted(set(p.get("fields") or []) | set(fields))
    if status:
        p["status"] = True
    if p:
        p["at"] = datetime.now(timezone.utc).isoformat()
        e.m365_pending = p


def settle(emp: Employee, was_core: bool, src: str, fields, status: bool, auto_deactivate: bool, diverted=()) -> bool:
    """After M365 / AD changed an existing employee. Not on «עובדים» yet: the change waits for the approval on the M365 / AD
    tab (m365_pending). Already on «עובדים» (owner 2026-10-18): no approval — the change is there at once and waits for
    «סנכרון ... ל-Priority» (a Priority contact's fields as proposals, the status by the sync snapshot, a person without a
    contact as «approved»); `priority_fields["_auto"]` records it for the bell (services/notifications.py).
    Returns whether something now waits because of this sync."""
    if not was_core:
        _pend(emp, fields=fields, status=status and not (auto_deactivate and emp.terminated_date is not None))
        return False
    from sqlalchemy.orm.attributes import flag_modified
    from app.services import employee_identity as ident
    now = datetime.now(timezone.utc).isoformat()
    if not emp.priority_linked and (emp.source or "") in ident.IMPORTED and not ident.approved(emp):
        emp.m365_pending = {**(emp.m365_pending or {}), "approved": {"by": "סנכרון אוטומטי", "at": now}}   # stays on «עובדים»
        emp.m365_pending.pop("fields", None)
        emp.m365_pending.pop("status", None)
    if not (fields or status or diverted):
        return False
    emp.priority_fields = {**(emp.priority_fields or {}), "_auto": {"src": src, "at": now}}
    flag_modified(emp, "priority_fields")
    return True


async def sync_company(db: AsyncSession, tenant: M365Tenant, options: dict) -> dict:
    company = await db.get(Company, tenant.company_id)
    if not company:
        return {}
    settings = ef.normalize_settings(company.employee_settings)
    from app.services.priority_sync.settings import load as load_priority
    _row, popts = await load_priority(db)
    settings, extra_keys, schema_changed = _ensure_fields(settings, {c: v["label"] for c, v in popts["fields"].items()})
    meaning = {m: ef.meaning_field(settings, m) for m in ("email", "mobile_phone", "work_phone")}
    from app.services import employee_proposals as prop
    pctx = prop.context(settings, popts)       # a Priority-linked employee: changes become proposals (Priority = main list)

    users = (await db.execute(select(M365User).where(M365User.tenant_ref == tenant.id))).scalars().all()
    employees = (await db.execute(select(Employee).where(Employee.company_id == company.id))).scalars().all()
    # one person = one row (services/employee_identity.py): the M365 id, then the AD row of the same person (the
    # objectGUID M365 keeps for a user synced from AD), then the e-mail of a row M365 does not know yet
    from app.services.employee_identity import owner as id_owner
    by_ext = {e.m365_id: e for e in employees if e.m365_id}
    by_ext.update({e.external_id: e for e in employees if e.source == "m365" and e.external_id and e.external_id not in by_ext})
    by_guid = {e.ad_guid: e for e in employees if e.ad_guid}
    first = await id_owner(db, company)
    from app.services import employee_identity as ident
    uses_priority = await ident.uses_priority(db, company)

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
        emp = by_ext.get(u.object_id) or (by_guid.get(u.on_prem_guid) if u.on_prem_guid else None)
        if emp is None and wanted:
            emp = by_email.get(v["email"]) if v["email"] else None
            if emp is not None and emp.m365_id and emp.m365_id != u.object_id:
                emp = None
            if emp is None and v["full_name"]:
                emp = by_name.get(v["full_name"])
                if emp is not None and emp.external_id:
                    emp = None
        # the AD row of the same person while AD owns the people: M365 only fills empty fields (like AD does for M365)
        # …and a person who is already in Priority (the main list) under another source: M365 only fills empty fields
        secondary = emp is not None and ((emp.source == "ad" and first == "ad") or (emp.priority_linked and emp.source not in ("m365", "ad")))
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
        linked_before = {} if created else _linked(emp, settings)
        shown = {} if created else prop.before(emp, pctx)
        was_core = not created and ident.is_core(emp, uses_priority)       # already on «עובדים»
        for k in ("full_name", "email", "mobile_phone", "work_phone", "position", "username"):
            if v[k] and (not secondary or not getattr(emp, k)):
                setattr(emp, k, v[k])
        extra = dict(emp.extra_data or {})
        for m, key in meaning.items():           # the company keeps e.g. the e-mail in its own «מייל» field
            if key and key not in ef.BUILTIN_KEYS and v.get(m) and (not secondary or not extra.get(key)):
                extra[key] = v[m]
        for label, key in extra_keys.items():
            if v.get(label) and (not secondary or not extra.get(key)):
                extra[key] = v[label]
        emp.extra_data = extra
        diverted = prop.divert(emp, pctx, shown, "m365") if not created else []
        emp.m365_id = u.object_id
        if secondary:
            emp.synced_at = now
        else:
            emp.source, emp.external_id, emp.synced_at = "m365", u.object_id, now
        if secondary:
            pass                                 # AD owns: its leaving / returning counts, not M365's
        elif wanted and emp.terminated_date is not None:
            emp.terminated_date = None
            counts["restored"] += 1
        elif not wanted and emp.terminated_date is None:
            emp.terminated_date = u.deleted_at or now
            counts["terminated"] += 1
        after = (emp.full_name, emp.email, emp.mobile_phone, emp.work_phone, emp.position, emp.username, dict(emp.extra_data or {}),
                 emp.terminated_date)
        # what goes on to Priority only after an approval (the status of a leaver goes alone with auto_deactivate)
        if created:
            _pend(emp, new=True)
        else:
            linked_after = _linked(emp, settings)
            changed_cols = [c for c, v in linked_after.items() if linked_before.get(c, "") != v]
            status_changed = before[7] != emp.terminated_date
            if settle(emp, was_core, "m365", changed_cols, status_changed, bool(options.get("auto_deactivate")), diverted):
                counts["waiting_priority"] = counts.get("waiting_priority", 0) + 1
        if not created and after == before:
            counts["unchanged"] += 1
        elif not created:
            counts["updated"] += 1
    if schema_changed:
        company.employee_settings = settings
    await db.flush()
    from app.services.employee_identity import merge_duplicates
    counts.update(await merge_duplicates(db, company))      # pairs from before 2026-10-13
    return counts
