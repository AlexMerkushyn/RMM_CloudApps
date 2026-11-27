"""
«הצעות קישור», «איחוד עובדים» and «מוסתרים» (owner 2026-10-19, docs/EMPLOYEES_SYNC_AUDIT.md §5):

- A match between rows — by e-mail → phone → name (services/employee_match.py) — never links or merges anything by itself.
  It becomes a suggestion: kind «employee» (a row a source brought ↔ an existing row) or kind «contact» (an employee ↔ a
  Priority contact). A person opens the comparison (`preview`): every field with the value of each side and where it came
  from; empty fields are filled from the other side; every differing value is a choice with its explanation. «איחוד»
  (`merge`) applies the choices; «לא אותו אדם» (`reject`) — the pair is never suggested again.
- The same comparison merges any rows a person marks on «עובדים» (`preview(rows)` / `merge(rows)`).
- After a merge into a Priority contact, a chosen value that differs from Priority's waits as a proposal and goes to Priority
  with «שליחה ל-Priority» (the portal's choice is what Priority gets). A value turned down from Microsoft 365 / AD is kept
  in `employees.decisions` so that source does not bring it again.
- Deleting = hiding (`hide`): the row stays with its ids, so no sync brings the person back; «מוסתרים» lists them, `restore`
  brings one back.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.models.company import Company
from app.models.employee import Employee, EmployeeLinkSuggestion
from app.services import employee_fields as ef
from app.services import employee_match as em

SOURCE_LABEL = {"priority": "Priority", "m365": "Microsoft 365", "ad": "Active Directory", "excel": "Excel", "": "הוזן בפורטל"}
STATUS_KEY = "__status__"
FILE_SIDE = "file"
EMPTY_SIDE = "empty"                 # «ריק»: the field is left empty (owner 2026-11-27)
EXISTING_LABEL = "העובד הקיים"       # the portal's employee next to an Excel row (its source is shown apart, owner 2026-11-27)
PASSWORD_COLUMN = "EPIL_SITEPASS"


class MergeError(Exception):
    """The rows cannot be merged (Hebrew text for the user)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _from(label: str) -> str:
    """«מ-Priority», «מהעובד הקיים»."""
    return f"מ{label}" if label.startswith("ה") else f"מ-{label}"


def side_label(e: Employee) -> str:
    if getattr(e, "_label", None):
        return e._label
    if e.priority_linked:
        return "Priority"
    return SOURCE_LABEL.get(e.source or "", e.source or "הוזן בפורטל")


def contact_ident(c: dict) -> str:
    from app.services.priority_sync.port import contact_id
    return contact_id(c) or f"{(c.get('NAME') or '').strip()}|{(c.get('FIRM') or '').strip()}"


def import_ident(values: Optional[dict]) -> str:
    v = values or {}
    return f"import:{em._name(v.get('full_name'))}|{(v.get('email') or '').strip().lower()}"


def values_of(e: Employee) -> dict:
    """An employee's values as JSON (an Excel row kept in a suggestion)."""
    out = {k: getattr(e, k) for k in ef.BUILTIN_KEYS}
    out["extra_data"] = dict(e.extra_data or {})
    out["terminated_date"] = e.terminated_date.isoformat() if e.terminated_date else None
    return out


def probe(company_id, values: dict, label: str) -> Employee:
    """A transient employee made of an Excel row's values (never added to the session) — one side of the comparison."""
    import uuid as _uuid
    v = dict(values or {})
    term = v.pop("terminated_date", None)
    e = Employee(id=_uuid.uuid4(), company_id=company_id, source="excel", extra_data=dict(v.pop("extra_data", None) or {}),
                 **{k: v.get(k) for k in ef.BUILTIN_KEYS})
    e.terminated_date = datetime.fromisoformat(term) if isinstance(term, str) and term else term
    e._label = label
    return e


def clean_contact(c: dict, custname: str) -> dict:
    """A contact as kept in a suggestion / our copy: never the site password."""
    return {**{k: v for k, v in c.items() if k != PASSWORD_COLUMN and not k.startswith("@")}, "_custname": custname}


# ---------- suggestions ----------

async def pairs(db: AsyncSession, company_id) -> tuple[set, set]:
    """(open, rejected) pairs of the company: (employee id, other employee id / contact ident)."""
    rows = (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == company_id,
                                                                  EmployeeLinkSuggestion.status.in_(("open", "rejected"))))).scalars().all()
    open_, rejected = set(), set()
    for s in rows:
        other = str(s.other_id) if s.other_id else import_ident(s.values) if s.kind == "import" else contact_ident(s.contact or {})
        for pair in ((str(s.employee_id), other), (other, str(s.employee_id))):
            (open_ if s.status == "open" else rejected).add(pair)
    return open_, rejected


async def suggest(db: AsyncSession, company_id, employee: Employee, how: str, other: Optional[Employee] = None,
                  contact: Optional[dict] = None, custname: str = "", known: Optional[tuple] = None,
                  values: Optional[dict] = None) -> Optional[EmployeeLinkSuggestion]:
    """A new open suggestion unless the pair is open or was rejected. `known` = pairs() of the company (saves a query).
    `values` (kind «import», 2026-10-20): an Excel row that looks like `employee` — not an employee until a person decides."""
    open_, rejected = known if known is not None else await pairs(db, company_id)
    ident = str(other.id) if other is not None else import_ident(values) if values is not None else contact_ident(contact or {})
    pair = (str(employee.id), ident)
    if pair in open_ or pair in rejected:
        return None
    kind = "employee" if other is not None else "import" if values is not None else "contact"
    s = EmployeeLinkSuggestion(company_id=company_id, kind=kind, employee_id=employee.id,
                               other_id=other.id if other is not None else None, values=values,
                               contact=clean_contact(contact, custname) if contact is not None else None, matched_by=how, status="open")
    db.add(s)
    open_.add(pair)
    open_.add((ident, str(employee.id)))
    return s


def _contact_summary(c: dict) -> dict:
    from app.services.priority_sync.engine import portal_name
    return {"name": portal_name(c), "email": c.get("EMAIL") or "", "phone": c.get("CELLPHONE") or c.get("PHONENUM") or "",
            "position": c.get("POSITIONDES") or "", "inactive": (c.get("INACTIVE") or "") == "Y"}


def _employee_summary(e: Employee) -> dict:
    return {"id": str(e.id), "name": e.full_name, "email": e.email or "", "phone": e.mobile_phone or e.work_phone or "",
            "position": e.position or "", "source": e.source or "", "label": side_label(e), "inactive": e.terminated_date is not None,
            "linked": e.priority_linked}


def explain_match(how: str, a: dict, b: dict) -> str:
    """Why the two look like the same person (shown on the suggestion)."""
    if how == "email":
        return f"אותה כתובת מייל: {a.get('email') or b.get('email')}"
    if how == "phone":
        return f"אותו מספר טלפון: {a.get('phone') or b.get('phone')}"
    return f"אותו שם: {a.get('name')}"


async def listing(db: AsyncSession, company: Company) -> list[dict]:
    rows = (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == company.id,
                                                                  EmployeeLinkSuggestion.status == "open")
                             .order_by(EmployeeLinkSuggestion.created_at))).scalars().all()
    ids = {s.employee_id for s in rows} | {s.other_id for s in rows if s.other_id}
    emps = {e.id: e for e in (await db.execute(select(Employee).where(Employee.id.in_(ids)))).scalars().all()} if ids else {}
    out = []
    for s in rows:
        e = emps.get(s.employee_id)
        o = emps.get(s.other_id) if s.other_id else None
        if e is None or e.hidden_at or (s.other_id and (o is None or o.hidden_at)):
            continue
        a = _employee_summary(e)
        b = _employee_summary(o) if o is not None else \
            {**_employee_summary(probe(company.id, s.values, "שורה מקובץ Excel")), "id": None} if s.kind == "import" else \
            {**_contact_summary(s.contact or {}), "label": "איש קשר ב-Priority", "linked": True}
        out.append({"id": str(s.id), "kind": s.kind, "matched_by": s.matched_by, "how": em.HOW.get(s.matched_by, s.matched_by),
                    "why": explain_match(s.matched_by, a, b), "employee": a, "other": b, "created_at": s.created_at.isoformat() if s.created_at else None})
    return out


# ---------- the comparison ----------

def _canon(f: dict, v) -> str:
    from app.services.priority_sync.columns import COLUMNS
    from app.services.priority_sync.engine import canon
    if v is None:
        return ""
    if f.get("priority") in COLUMNS:
        return canon(f["priority"], v)
    if f["type"] == "checkbox":
        return "Y" if v is True else ""
    if f["type"] == "date":
        return ef.parse_date(v) or ""
    return ef.plain_text(v).strip().lower()


def _raw(e: Employee, f: dict):
    return getattr(e, f["key"]) if f["builtin"] else (e.extra_data or {}).get(f["key"])


def _show(f: dict, v) -> str:
    if v is None or v == "":
        return ""
    if f["type"] == "checkbox":
        return "כן" if v is True or str(v).upper() in ("Y", "TRUE", "1") else "לא"
    return ef.plain_text(v)


class Side:
    def __init__(self, sid: str, label: str, values: dict, terminated: Optional[bool], employee: Optional[Employee] = None,
                 contact: Optional[dict] = None):
        self.id, self.label, self.values, self.terminated, self.employee, self.contact = sid, label, values, terminated, employee, contact


def _sides(settings: dict, rows: list, contact: Optional[dict]) -> list:
    from app.services.priority_sync.engine import contact_value, field_map
    out = []
    with_file = any(getattr(e, "_label", None) for e in rows)
    for e in rows:
        sid = FILE_SIDE if getattr(e, "_label", None) else str(e.id)      # an Excel row: the same id in the check and the import
        # next to an Excel row the portal's employee is «העובד הקיים» — its source («Microsoft 365») read as a lookup in M365
        label = EXISTING_LABEL if with_file and sid != FILE_SIDE else side_label(e)
        out.append(Side(sid, label, {f["key"]: _raw(e, f) for f in settings["fields"]}, e.terminated_date is not None, employee=e))
    if contact is not None:
        fmap = field_map(settings)
        vals = {f["key"]: None for f in settings["fields"]}
        for col, f in fmap.items():
            vals[f["key"]] = contact_value(col, contact)
        out.append(Side("contact", "Priority", vals, (contact.get("INACTIVE") or "") == "Y", contact=contact))
    return out


def _pick_keep(rows: list, contact: Optional[dict]) -> Employee:
    """The row that stays: the Priority contact, else the M365 / AD one, else a typed one — never a transient Excel row."""
    from app.services import employee_identity as ident
    real = [e for e in rows if not getattr(e, "_label", None)] or rows
    for test in (lambda e: e.priority_linked, lambda e: bool(e.m365_id), lambda e: bool(e.ad_guid),
                 lambda e: (e.source or "") not in ident.IMPORTED):
        hit = next((e for e in real if test(e)), None)
        if hit is not None:
            return hit
    return real[0]


def check(rows: list, contact: Optional[dict]) -> Optional[str]:
    """Why these rows cannot be one person (None = they can)."""
    if len(rows) + (contact is not None) < 2:
        return "בחרו לפחות שני עובדים לאיחוד"
    if any(e.hidden_at for e in rows):
        return "עובד מוסתר לא מאוחד — שחזרו אותו קודם"
    if any(e.delete_due_at for e in rows):
        return "עובד שממתין למחיקה לא מאוחד — בטלו את המחיקה קודם"
    linked = {((e.priority_key or {}).get("NAME"), (e.priority_key or {}).get("FIRM")) for e in rows if e.priority_linked}
    if len(linked) > 1:
        return ("שני העובדים הם אנשי קשר שונים ב-Priority — אי אפשר לאחד אותם בפורטל. "
                "אם זה אותו אדם, מחקו את איש הקשר הכפול ב-Priority או הסתירו אחד מהם בפורטל")
    for attr, name in (("m365_id", "Microsoft 365"), ("ad_guid", "Active Directory")):
        if len({getattr(e, attr) for e in rows if getattr(e, attr)}) > 1:
            return f"אלה שני משתמשים שונים ב-{name} — אי אפשר לאחד אותם"
    return None


def preview(settings: dict, rows: list, contact: Optional[dict] = None) -> dict:
    """The comparison of a merge: per field the value of every side and the state — «same», «filled» (empty here, taken from
    the other), «conflict» (a person chooses; the default is the Priority side) — with the explanation."""
    from app.services.priority_sync.columns import COLUMNS
    blocked = check(rows, contact)
    sides = _sides(settings, rows, contact)
    keep = _pick_keep(rows, contact)
    linked_side = next((s for s in sides if s.contact is not None or (s.employee is not None and s.employee.priority_linked)), None)
    fields = []
    for f in settings["fields"]:
        vals = [{"side": s.id, "label": s.label, "value": _show(f, s.values.get(f["key"]))} for s in sides]
        distinct = {}
        for s in sides:
            c = _canon(f, s.values.get(f["key"]))
            if c:
                distinct.setdefault(c, s.id)
        if not distinct:
            continue
        col = f.get("priority") if f.get("priority") in COLUMNS else None
        state = "same" if len(distinct) == 1 and all(_canon(f, s.values.get(f["key"])) for s in sides) else \
            "filled" if len(distinct) == 1 else "conflict"
        item = {"key": f["key"], "label": f["label"], "priority": col, "values": vals, "state": state}
        if state == "filled":
            src = next(s for s in sides if _canon(f, s.values.get(f["key"])))
            item["choice"] = src.id
            item["explain"] = f"ריק בצד אחד — יושלם {_from(src.label)}"
        elif state == "conflict":
            default = linked_side.id if linked_side is not None and _canon(f, linked_side.values.get(f["key"])) else \
                next(iter(distinct.values()))
            item["choice"] = default
            parts = " · ".join(f"{v['label']}: «{v['value']}»" for v in vals if v["value"])
            item["explain"] = f"הערכים שונים ({parts}) — בחרו איזה להשאיר."
            if col and linked_side is not None:
                item["explain"] += (" ערך שונה מ-Priority יישלח ל-Priority בלחיצה על «שליחה ל-Priority»."
                                    if COLUMNS[col][3] else " העמודה נקבעת ב-Priority בלבד — יישאר הערך של Priority.")
            if f["key"] == "full_name" and not (linked_side is not None):
                item["explain"] += " אם אחרי האיחוד יהיו «שם פרטי» ו«שם משפחה» — השם המלא ייבנה מהם."
        else:
            item["choice"] = next(iter(distinct.values()))
        # «ריק» (owner 2026-11-27): a filled or differing field may be left empty — not the name (it is built from the
        # first and last name), not a required field, not a column Priority alone sets for a linked employee. A writable
        # Priority column of a linked employee may be emptied too (owner 2026-11-27, 2nd round): Priority keeps its value
        # and the empty one waits as a proposal for «שליחה ל-Priority», like every other chosen value (`merge`)
        prio_only = bool(col and linked_side is not None and not COLUMNS[col][3])
        item["can_empty"] = state != "same" and f["key"] != "full_name" and not f.get("required") and not prio_only
        # why «(ריק)» is not offered (owner 2026-11-27, 3rd round: «part has the empty option and part doesn't») — the dialog
        # shows the radio disabled with this reason, so every field with an empty side looks the same
        item["empty_why"] = None if item["can_empty"] or state == "same" else \
            "השם המלא נבנה מ«שם פרטי» ו«שם משפחה» — אי אפשר להשאיר אותו ריק." if f["key"] == "full_name" else \
            "שדה חובה — אי אפשר להשאיר אותו ריק." if f.get("required") else \
            "השדה נקבע ב-Priority בלבד — אי אפשר להשאיר אותו ריק." if prio_only else None
        fields.append(item)
    statuses = {s.id: s.terminated for s in sides if s.terminated is not None}
    status = None
    if len(set(statuses.values())) > 1:
        default = linked_side.id if linked_side is not None else keep and str(keep.id)
        status = {"key": STATUS_KEY, "label": "סטטוס", "state": "conflict", "choice": default,
                  "values": [{"side": s.id, "label": s.label, "value": "לא פעיל" if s.terminated else "פעיל"} for s in sides],
                  "explain": "באחד הצדדים העובד פעיל ובשני לא פעיל — בחרו את הסטטוס."}
    notes = []
    if linked_side is not None:
        notes.append("אחרי האיחוד העובד מקושר לאיש הקשר ב-Priority. ערכים שבחרתם ושונים מ-Priority מסומנים כשינוי, ונשלחים "
                     "ל-Priority רק בלחיצה על «שליחה ל-Priority».")
    if any(s.employee is not None and (s.employee.source or "") in ("m365", "ad") for s in sides):
        notes.append("ערך שלא נבחר מ-Microsoft 365 / Active Directory לא יחזור בסנכרון הבא (אלא אם ישתנה שם).")
    return {"blocked": blocked, "keep": str(keep.id), "sides": [{
            **(_employee_summary(s.employee) if s.employee is not None else _contact_summary(s.contact or {})), "id": s.id, "label": s.label,
            "origin": side_label(s.employee) if s.employee is not None and s.label == EXISTING_LABEL else None}
            for s in sides],
            "fields": fields, "status": status, "notes": notes, "conflicts": sum(1 for x in fields if x["state"] == "conflict") + (1 if status else 0)}


async def merge(db: AsyncSession, company: Company, rows: list, choices: dict, user_name: str, contact: Optional[dict] = None,
                custname: str = "", note: Optional[str] = None, source: str = "merge") -> Employee:
    """Apply a merge (`choices`: {field key | STATUS_KEY: side id}); the other rows are removed. Not committed."""
    from app.services import employee_identity as ident
    from app.services import employee_proposals as prop
    from app.services.priority_sync.columns import COLUMNS, STATUS
    from app.services.priority_sync.engine import SNAP, canon, field_map, set_portal
    from app.services.priority_sync.port import key_of
    from app.services.priority_sync.settings import load, pushes
    reason = check(rows, contact)
    if reason:
        raise MergeError(reason)
    settings = ef.normalize_settings(company.employee_settings)
    plan = preview(settings, rows, contact)
    from app.services import employee_history as hist
    before = hist.snapshot(next(e for e in rows if str(e.id) == plan["keep"]))
    sides = {s.id: s for s in _sides(settings, rows, contact)}
    keep = next(e for e in rows if str(e.id) == plan["keep"])
    others = [e for e in rows if e is not keep]
    _r, opts = await load(db)
    fmap = field_map(settings)
    by_key = {f["key"]: f for f in settings["fields"]}
    linked = keep.priority_linked or contact is not None
    prio_side = sides.get("contact") or (sides.get(str(keep.id)) if keep.priority_linked else None)
    decisions = dict(keep.decisions or {})
    for item in plan["fields"]:
        f = by_key[item["key"]]
        pick = choices.get(f["key"], item["choice"]) if item["state"] in ("conflict", "filled") else item["choice"]
        if pick == EMPTY_SIDE and item["can_empty"]:
            chosen = None
        elif pick in sides and (item["can_empty"] or _canon(f, sides[pick].values.get(f["key"]))):
            chosen = sides[pick].values.get(f["key"])                  # an empty side is a «ריק» — only where that is allowed
        else:
            raise MergeError(f"בחירה לא תקינה בשדה «{f['label']}»")
        col = item["priority"]
        if linked and col and prio_side is not None:
            pv = prio_side.values.get(f["key"])
            set_portal(keep, f, pv)
            if canon(col, chosen) != canon(col, pv) and COLUMNS[col][3] and pushes(opts, col):
                prop.propose(keep, col, chosen, "merge")              # the portal's choice goes to Priority by «שליחה»
        else:
            set_portal(keep, f, chosen)
        for s in sides.values():                                   # what M365 / AD brought and was not chosen stays out
            src = (s.employee.source or "") if s.employee is not None else ""
            v = s.values.get(f["key"])
            if src in ("m365", "ad") and v not in (None, "") and _canon(f, v) != _canon(f, chosen):
                decisions.setdefault(f["key"], {})[src] = v if not isinstance(v, datetime) else v.isoformat()
    if plan["status"]:
        pick = choices.get(STATUS_KEY, plan["status"]["choice"])
        if pick in sides:
            keep.terminated_date = (keep.terminated_date or _now()) if sides[pick].terminated else None
    # ids, password, links
    for e in others:
        keep.m365_id = keep.m365_id or e.m365_id
        keep.ad_guid = keep.ad_guid or e.ad_guid
        if not keep.site_password_enc and e.site_password_enc:
            keep.site_password_enc, keep.site_password_at, keep.site_password_dirty = e.site_password_enc, e.site_password_at, e.site_password_dirty
    if not keep.priority_linked:
        src_linked = next((e for e in others if e.priority_linked), None)
        if src_linked is not None:                                  # never: check() keeps the linked one
            keep.priority_key, keep.priority_fields = src_linked.priority_key, src_linked.priority_fields
    if contact is not None:
        cols = [c for c in fmap if opts["fields"][c]["direction"] != "off"]
        keep.priority_key = key_of(custname, contact)
        pf = dict(keep.priority_fields or {})
        pf[SNAP] = {**{c: canon(c, contact.get(c)) for c in cols}, STATUS: "Y" if (contact.get(STATUS) or "") == "Y" else ""}
        pf.pop("_error", None)
        keep.priority_fields = pf
        keep.priority_synced_at = _now()
    if keep.priority_linked:
        keep.m365_pending = None
    elif (keep.source or "") in ident.IMPORTED and not ident.approved(keep):
        keep.m365_pending = {"approved": {"by": user_name, "at": _now().isoformat()}}      # merged by a person: on «עובדים»
    vals = {k: getattr(keep, k) for k in ef.BUILTIN_KEYS} | dict(keep.extra_data or {})
    keep.full_name = ef.display_name(settings, vals) or keep.full_name        # «שם פרטי» + «שם משפחה» when both are there
    keep.decisions = decisions or None
    pf = dict(keep.priority_fields or {})
    pf["_merged"] = (pf.get("_merged") or [])[-9:] + [{"by": user_name, "at": _now().isoformat(),
                                                       "names": [e.full_name for e in others] + ([contact.get("NAME")] if contact else [])}]
    keep.priority_fields = pf
    for attr in ("extra_data", "priority_fields", "decisions"):
        flag_modified(keep, attr)
    # their suggestions are settled; the merged rows go
    gone = {e.id for e in others}
    for s in (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == company.id,
                                                                    EmployeeLinkSuggestion.status == "open"))).scalars().all():
        if s.employee_id in gone or s.other_id in gone or (contact is not None and s.employee_id == keep.id and s.contact
                                                           and contact_ident(s.contact) == contact_ident(contact)):
            s.status, s.decided_at, s.decided_by = "merged", _now(), user_name
    names = [e.full_name for e in others] + ([contact.get("NAME")] if contact else [])
    hist.changed(db, keep, before, source, user_name, "merge", settings,
                 note=note or (("קושר לאיש קשר ב-Priority: " if contact is not None else "אוחד עם: ") + ", ".join(n or "" for n in names)))
    from app.services import employee_devices as devs
    await devs.move_links(db, [e.id for e in others if inspect(e).persistent], keep.id)     # their computers stay with the person
    for e in others:
        if inspect(e).persistent:
            await db.delete(e)
    return keep


async def reject(db: AsyncSession, company: Company, s: EmployeeLinkSuggestion, user_name: str) -> Optional[Employee]:
    """«לא אותו אדם»: never suggested again. A Priority contact nobody has becomes its own employee now (when the settings
    add contacts as employees). Not committed."""
    s.status, s.decided_at, s.decided_by = "rejected", _now(), user_name
    if s.kind == "import" and s.values:                 # another person: the Excel row becomes its own employee
        e = probe(company.id, s.values, "")
        e._label = None
        db.add(e)
        from app.services import employee_history as hist
        hist.changed(db, e, {}, "excel", user_name, "create", note="נוסף מקובץ Excel (סומן «לא אותו אדם» כמו עובד קיים)")
        return e
    if s.kind != "contact" or not s.contact:
        return None
    from app.services.priority_sync.settings import load
    _r, opts = await load(db)
    if not opts["create_on_portal"]:
        return None
    c = s.contact
    rows = (await db.execute(select(Employee).where(Employee.company_id == company.id, Employee.priority_key.isnot(None)))).scalars().all()
    ident = contact_ident(c)
    if any(contact_ident({"PHONE": (e.priority_key or {}).get("id"), "NAME": (e.priority_key or {}).get("NAME"),
                          "FIRM": (e.priority_key or {}).get("FIRM")}) == ident for e in rows):
        return None
    others = (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == company.id,
                                                                    EmployeeLinkSuggestion.status == "open",
                                                                    EmployeeLinkSuggestion.kind == "contact"))).scalars().all()
    if any(o.id != s.id and contact_ident(o.contact or {}) == ident for o in others):
        return None                                   # still suggested for another employee
    from app.services.priority_sync.engine import new_from_contact
    settings = ef.normalize_settings(company.employee_settings)
    return new_from_contact(db, company, settings, opts, c, c.get("_custname") or "")


# ---------- hidden ----------

async def hide(db: AsyncSession, e: Employee, user_name: str, reason: str = "deleted") -> None:
    e.hidden_at, e.hidden_by, e.hidden_reason = _now(), user_name, reason
    e.delete_due_at = None
    for s in (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.status == "open",
                                                                    (EmployeeLinkSuggestion.employee_id == e.id) |
                                                                    (EmployeeLinkSuggestion.other_id == e.id)))).scalars().all():
        s.status, s.decided_at, s.decided_by = "rejected", _now(), user_name


def restore(e: Employee) -> None:
    e.hidden_at, e.hidden_by, e.hidden_reason = None, None, None
