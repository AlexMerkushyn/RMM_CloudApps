"""
Microsoft 365 / Active Directory users → «עובדים» — ONE function for both (2026-10-19; the two copies in
m365/employees_sync.py and ad_sync/push.py had drifted apart).

- A user is the same employee only by its systems' ids: its own id (M365 object id / AD objectGUID), or the other system's
  row of the same object (the AD objectGUID M365 keeps for a user synced from AD). Nothing else links: a new user whose
  e-mail → phone → name looks like an existing employee becomes a NEW row (waiting on its tab, as every new person) plus a
  «הצעת קישור» to that employee (services/employee_links.py) — a person compares and merges, or says «not the same»
  (owner 2026-10-19).
- A hidden employee («מוסתרים») is never touched or brought back.
- A value a person turned down for a field in a merge (`employees.decisions[field][source]`) is not brought again (until
  the source has another value).
- Who owns a person both systems have: `primary` (the AD option; auto = M365 when the company has a tenant) — the other only
  fills empty fields; a person already in Priority under another source (typed, Excel, from Priority) is filled only too.
- On a Priority-linked employee the changes become proposals (employee_proposals.divert); `settle` decides whether a change
  waits on the tab or on «עובדים».
"""
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.services import employee_fields as ef

BUILTIN = ("full_name", "email", "mobile_phone", "work_phone", "position", "username")


class Person:
    """A user of the source: `id` (its own), `link` (the other system's id of the same object), `wanted` (should be an
    active employee), `create` (may be added when new), `gone_at` (when it left), `values` (built-in keys + EXTRA labels)."""
    def __init__(self, id: str, values: dict, wanted: bool, link: Optional[str] = None, create: bool = True,
                 gone_at: Optional[datetime] = None):
        self.id, self.values, self.wanted, self.link, self.create, self.gone_at = id, values, wanted, link, create, gone_at


async def apply(db: AsyncSession, company: Company, source: str, people: list, primary: str, auto_deactivate: bool,
                employees: Optional[list] = None, before_fill: Optional[Callable] = None) -> dict:
    """source «m365» | «ad»; primary «m365» | «ad» (resolved). Returns the counts (not committed)."""
    from app.services import employee_history as hist
    from app.services import employee_identity as ident
    from app.services import employee_links as links
    from app.services import employee_match as em
    from app.services import employee_proposals as prop
    from app.services.m365 import employees_sync as m365e
    from app.services.priority_sync.settings import load as load_priority
    from sqlalchemy import select
    other = "ad" if source == "m365" else "m365"
    own_attr, other_attr = ("m365_id", "ad_guid") if source == "m365" else ("ad_guid", "m365_id")
    settings = ef.normalize_settings(company.employee_settings)
    _row, popts = await load_priority(db)
    settings, extra_keys, schema_changed = m365e._ensure_fields(settings, {c: v["label"] for c, v in popts["fields"].items()})
    meaning = {m: ef.meaning_field(settings, m) for m in ("email", "mobile_phone", "work_phone")}
    pctx = prop.context(settings, popts)
    if employees is None:
        employees = (await db.execute(select(Employee).where(Employee.company_id == company.id))).scalars().all()
    norm = (lambda x: (x or "").lower()) if source == "ad" else (lambda x: x or "")
    by_id = {norm(getattr(e, own_attr)): e for e in employees if getattr(e, own_attr)}
    by_id.update({norm(e.external_id): e for e in employees if e.source == source and e.external_id and norm(e.external_id) not in by_id})
    by_link = {norm(getattr(e, other_attr)) if other == "ad" else getattr(e, other_attr): e for e in employees if getattr(e, other_attr)}
    uses_priority = await ident.uses_priority(db, company)
    known = await links.pairs(db, company.id)
    # who a new user may look like: the rows on the page and the others' rows — never hidden / waiting ones, never a row
    # this source already owns (that one is another user of the same system)
    pool = [(e, em.of_employee(e, settings)) for e in employees
            if e.hidden_at is None and e.delete_due_at is None and not getattr(e, own_attr)]
    now = datetime.now(timezone.utc)
    counts = {"created": 0, "updated": 0, "terminated": 0, "restored": 0, "unchanged": 0, "secondary": 0, "suggested": 0,
              "fields_added": int(schema_changed)}
    new_rows = []
    for p in people:
        v = p.values
        emp = by_id.get(norm(p.id)) or (by_link.get(p.link) if p.link else None)
        if emp is not None and emp.hidden_at is not None:
            continue                                     # «מוסתרים»: never brought back
        secondary = emp is not None and ((emp.source == other and primary == other)
                                         or (emp.priority_linked and emp.source not in ident.IMPORTED))
        created = False
        if emp is None:
            if not p.wanted or not p.create:
                continue
            emp = Employee(id=uuid.uuid4(), company_id=company.id, full_name=v.get("full_name") or "—", extra_data={})
            db.add(emp)
            counts["created"] += 1
            created = True
            new_rows.append(emp)
        before = tuple(getattr(emp, k) for k in BUILTIN) + (dict(emp.extra_data or {}), emp.terminated_date)
        snap = hist.snapshot(emp) if not created else {}
        linked_before = {} if created else m365e._linked(emp, settings)
        shown = {} if created else prop.before(emp, pctx)
        was_core = not created and ident.is_core(emp, uses_priority)
        turned_down = emp.decisions or {}

        def wants(key: str, value) -> bool:
            if value in (None, ""):
                return False
            if str((turned_down.get(key) or {}).get(source, "\0")) == str(value):
                return False                             # a person chose another value for this field (a merge)
            return True

        for k in BUILTIN:
            if wants(k, v.get(k)) and (not secondary or not getattr(emp, k)):
                setattr(emp, k, v[k])
        extra = dict(emp.extra_data or {})
        for m, key in meaning.items():
            if key and key not in ef.BUILTIN_KEYS and wants(key, v.get(m)) and (not secondary or not extra.get(key)):
                extra[key] = v[m]
        for label, key in extra_keys.items():
            if wants(key, v.get(label)) and (not secondary or not extra.get(key)):
                extra[key] = v[label]
        emp.extra_data = extra
        composed = ef.display_name(settings, {k: getattr(emp, k) for k in ef.BUILTIN_KEYS} | extra)
        if composed and not emp.priority_linked:         # a Priority contact keeps Priority's NAME (the sync owns it)
            emp.full_name = composed                     # «שם פרטי» + «שם משפחה», not the Display Name (owner 2026-11-26)
        diverted = prop.divert(emp, pctx, shown, source) if not created else []
        setattr(emp, own_attr, p.id.lower() if source == "ad" else p.id)
        if secondary:
            emp.synced_at = now
            counts["secondary"] += 1
        else:
            emp.source, emp.external_id, emp.synced_at = source, p.id, now
            if p.wanted and emp.terminated_date is not None:
                emp.terminated_date = None
                counts["restored"] += 1
            elif not p.wanted and emp.terminated_date is None:
                emp.terminated_date = p.gone_at or now
                counts["terminated"] += 1
        after = tuple(getattr(emp, k) for k in BUILTIN) + (dict(emp.extra_data or {}), emp.terminated_date)
        label = "Microsoft 365" if source == "m365" else "Active Directory"
        if created:
            hist.changed(db, emp, {}, source, "מערכת", "create", settings, note=f"הגיע מ-{label}")
        elif diverted:
            hist.record(db, emp, "proposal", source, "מערכת", note=f"שינויים מ-{label} ממתינים ל«שליחה ל-Priority»: " + ", ".join(diverted))
        else:
            hist.changed(db, emp, snap, source, "מערכת", "status" if before[-1] != emp.terminated_date else "update", settings)
        if created:
            m365e._pend(emp, new=True)
            hits, how = em.find(em.of_values(v), pool)
            for e2 in hits[:3]:
                await db.flush()
                if await links.suggest(db, company.id, e2, how, other=emp, known=known) is not None:
                    counts["suggested"] += 1
        else:
            changed_cols = [c for c, val in m365e._linked(emp, settings).items() if linked_before.get(c, "") != val]
            status_changed = before[-1] != emp.terminated_date
            if m365e.settle(emp, was_core, source, changed_cols, status_changed, auto_deactivate, diverted):
                counts["waiting_priority"] = counts.get("waiting_priority", 0) + 1
            counts["unchanged" if after == before else "updated"] += 1
    if schema_changed:
        company.employee_settings = settings
    await db.flush()
    counts.update(await ident.merge_duplicates(db, company))      # M365 + AD rows of the same object (by GUID only)
    return counts
