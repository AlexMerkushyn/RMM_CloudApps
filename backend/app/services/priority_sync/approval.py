"""
The approval of what Microsoft 365 brought (owner's rule 2026-10-05: users appear on the portal first, Priority gets them
only after a manual approval) — on top of the one Priority writer, the employees ↔ Priority sync (engine.run).

- `plan`: the employees waiting (employee.m365_pending) and what an approval would write to Priority (a dry run that treats
  them as approved) — in the shape of the M365 «שליחה ל-Priority» screen (create / update with old → new / deactivate).
- `execute`: the chosen employees are approved — one engine run for them alone writes their contacts and clears the flag.
- `auto_deactivate`: M365 employees who left, already linked to a contact, get INACTIVE='Y' without an approval (tenant option).
The M365 push history (m365_push_runs) keeps working: every approval / nightly run writes one.
"""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.m365 import M365PushRun
from app.models.priority_sync import PriorityCustomer
from app.services import portfolio_home as ph
from app.services.priority_sync import engine
from app.services.priority_sync.columns import COLUMNS, STATUS
from app.services.priority_sync.port import SyncError


def _changes(row: dict) -> list:
    out = []
    for col, (old, new) in (row.get("push") or {}).items():
        label = "לא פעיל" if col == STATUS else COLUMNS.get(col, (col,))[0]
        out.append({"field": col, "label": label, "old": "" if old is None else str(old), "new": "" if new is None else str(new)})
    return out


def _action(row: dict) -> str:
    a = row.get("action")
    if a == "create_priority":
        return "create"
    if a == "error":
        return "error"
    if a in ("skipped", "suggested", "missing"):
        return "skipped"
    push = row.get("push") or {}
    if push.get(STATUS) and str(push[STATUS][1]) == "Y" and len(push) == 1:
        return "deactivate"
    if push or row.get("password") in ("set", "update"):       # a password alone is an update too (never in the row itself)
        return "update"
    return "unchanged" if a in ("update", "linked", "unchanged") else "none"


async def _with_suggestions(db: AsyncSession, company: Company, rows: list) -> None:
    """The open «הצעת קישור» of each person: the tab opens the comparison from the row (owner 2026-10-19)."""
    from app.models.employee import EmployeeLinkSuggestion
    sugg: dict = {}
    for s_ in (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == company.id,
                                                                      EmployeeLinkSuggestion.status == "open"))).scalars().all():
        for x in (s_.employee_id, s_.other_id):
            if x:
                sugg.setdefault(str(x), str(s_.id))
    for r in rows:
        if r["employee_id"] in sugg:
            r["suggestion"] = sugg[r["employee_id"]]


async def local_plan(db: AsyncSession, company: Company, source: Optional[str] = None) -> dict:
    """A company without Priority (no customer number / the sync off): what M365 / AD brought waits for an approval
    that only adds it to «עובדים» (nothing goes anywhere)."""
    from app.services import employee_identity as ident
    q = select(Employee).where(Employee.company_id == company.id, Employee.delete_due_at.is_(None), Employee.hidden_at.is_(None),
                               Employee.source.in_(ident.IMPORTED))
    if source:
        q = q.where(Employee.source == source)
    every = (await db.execute(q.order_by(Employee.full_name))).scalars().all()
    rows = [{"employee_id": str(e.id), "name": e.full_name, "email": e.email or "", "source": e.source, "match": "",
             "action": "add_local" if ident.pending_new(e) else "in_employees", "changes": [], "warnings": [],
             "terminated": e.terminated_date is not None, "pending": e.m365_pending, "approved": not ident.pending_new(e), "key": None}
            for e in every]
    await _with_suggestions(db, company, rows)
    return {"local": True, "custname": None, "customer": None, "rows": rows, "only_in_priority": [],
            "counts": {"add_local": sum(1 for r in rows if r["action"] == "add_local"), "in_employees": sum(1 for r in rows if r["action"] == "in_employees")},
            "rules": [], "mock": False, "demo": False}


async def mark(db: AsyncSession, company: Company, ids: set, user_name: str) -> dict:
    """«אישור לעובדים» on the M365 / AD tab (owner 2026-10-17): the employees join «עובדים» marked «approved» — NOTHING is
    written to Priority; «עדכון ב-Priority» there sends them (execute), «ביטול» there takes the approval back (unmark)."""
    from datetime import datetime, timezone
    from app.services import employee_identity as ident
    rows = (await db.execute(select(Employee).where(Employee.company_id == company.id, Employee.delete_due_at.is_(None)))).scalars().all()
    n = 0
    for e in rows:
        if str(e.id) not in ids or ident.approved(e):
            continue
        legacy = (e.source or "") in ident.IMPORTED and not e.priority_linked and e.terminated_date is None   # from before the gate
        if e.m365_pending is None and not legacy:
            continue
        e.m365_pending = {**(e.m365_pending or {}), "approved": {"by": user_name, "at": datetime.now(timezone.utc).isoformat()}}
        from app.services import employee_history as hist
        hist.record(db, e, "decision", "manual", user_name, note="אושר לעובדים (בלשונית האישור) — ממתין לשליחה ל-Priority")
        n += 1
    db.add(M365PushRun(company_id=company.id, custname=ph.custname_of(company.portfolio_data), trigger="approved", user_name=user_name,
                       counts={"approved": n}, rows=[]))
    await db.commit()
    return {"counts": {"approved": n}, "rows": []}


def unmark(e: Employee) -> bool:
    """«ביטול» on «עובדים» of an approved employee: the approval goes — back to its M365 / AD tab, nothing sent."""
    p = dict(e.m365_pending or {})
    if not p.pop("approved", None):
        return False
    e.m365_pending = p if set(p) - {"at"} else None
    return True


async def approve_local(db: AsyncSession, company: Company, ids: set) -> dict:
    """…and its approval: the rows join «עובדים». They get the «approved» mark like with Priority (not an empty mark — owner's bug
    2026-10-31: people approved before the company was connected to Priority fell out of «עובדים» and could not be offered again);
    when the company gets Priority they simply wait there for «עדכון ב-Priority»."""
    from datetime import datetime, timezone
    rows = (await db.execute(select(Employee).where(Employee.company_id == company.id))).scalars().all()
    n = 0
    for e in rows:
        if str(e.id) in ids and (e.m365_pending or {}).get("new"):
            p = {k: v for k, v in e.m365_pending.items() if k != "new"}
            e.m365_pending = {**p, "approved": {"by": "אישור (בלי Priority)", "at": datetime.now(timezone.utc).isoformat()}}
            n += 1
    # the history row also tells «עובדים» which arrivals were already reviewed (routers/employees.waiting_counts)
    db.add(M365PushRun(company_id=company.id, custname=None, trigger="local", user_name=None, counts={"add_local": n}, rows=[]))
    await db.commit()
    return {"counts": {"add_local": n}, "rows": []}


CACHE_MINUTES = 30


async def cached_contacts(db: AsyncSession, company: Company, fresh: bool = False) -> Optional[list]:
    """Our copy of the company's contacts (priority_sync_companies.contacts, written by every read) while it is recent —
    the approval tabs read it instead of Priority (paid per call); `fresh` (the «רענון מ-Priority» button) forces a read."""
    from datetime import datetime, timedelta, timezone
    from app.models.priority_sync import PrioritySyncCompany
    if fresh:
        return None
    st = await db.get(PrioritySyncCompany, company.id)
    if st is None or st.contacts is None or not st.contacts_at:
        return None
    if datetime.now(timezone.utc) - st.contacts_at > timedelta(minutes=CACHE_MINUTES):
        return None
    cust = ph.custname_of(company.portfolio_data)
    if any((c.get("_custname") or cust) != cust for c in st.contacts):
        return None
    return [dict(c) for c in st.contacts]


async def plan(db: AsyncSession, company: Company, port, opts: dict, demo: bool = False, source: Optional[str] = None,
               fresh: bool = False) -> dict:
    """What approving would write to Priority. `source` = only what M365 («m365») or AD («ad») brought — each tab
    shows its own people. Imported rows that are not Priority contacts and wait for nothing (from before the approval
    gate) are offered too, so nobody falls between «עובדים» and the tab."""
    from app.services import employee_identity as ident
    custname = ph.custname_of(company.portfolio_data)
    if not custname:
        raise SyncError("לחברה לא הוגדר מספר לקוח ב-Priority — מלאו אותו בדף הבית (מידע כללי ← «מספר לקוח ב-Priority»)")
    q = select(Employee).where(Employee.company_id == company.id, Employee.delete_due_at.is_(None), Employee.hidden_at.is_(None))
    if source:
        q = q.where(Employee.source == source)
    every = (await db.execute(q)).scalars().all()
    employees = [e for e in every
                 if e.m365_pending is not None or ((e.source or "") in ident.IMPORTED and not e.priority_linked and e.terminated_date is None)]
    # already on «עובדים» (sent to Priority) — shown on the tab marked, nothing to approve (owner 2026-10-17)
    done = [e for e in every if e.m365_pending is None and e.priority_linked and (e.source or "") in ident.IMPORTED]
    ids = {str(e.id) for e in employees}
    by_id = {str(e.id): e for e in employees}
    rows = []
    if ids:
        contacts = await cached_contacts(db, company, fresh)
        rec = await engine.run(db, company, port, opts, "m365_check", "מערכת", dry_run=True, only=ids, approve=ids, mode="push",
                               contacts=contacts, cached=contacts is not None, suggest=True)
        if rec.status == "error":
            raise SyncError(rec.error or "Priority")
        for r in rec.rows or []:
            if not r.get("employee_id") or r["employee_id"] not in by_id:
                continue
            e = by_id[r["employee_id"]]
            rows.append({"employee_id": r["employee_id"], "name": r["name"], "email": (e.email or ""), "source": e.source or "manual",
                         "match": r.get("match") or "", "action": _action(r), "changes": _changes(r), "warnings": r.get("warnings") or [],
                         "terminated": e.terminated_date is not None, "pending": e.m365_pending, "approved": ident.approved(e),
                         "key": None if r.get("action") == "create_priority" else (e.priority_key and {"NAME": e.priority_key.get("NAME"), "FIRM": e.priority_key.get("FIRM")})})
    for e in sorted(done, key=lambda x: x.full_name or ""):
        rows.append({"employee_id": str(e.id), "name": e.full_name, "email": e.email or "", "source": e.source, "match": "", "action": "in_employees",
                     "changes": [], "warnings": [], "terminated": e.terminated_date is not None, "pending": None, "approved": True, "key": None})
    await _with_suggestions(db, company, rows)
    cust = await db.get(PriorityCustomer, custname)
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ("create", "update", "deactivate", "unchanged", "none", "in_employees", "skipped")}
    counts["approved"] = sum(1 for r in rows if r.get("approved") and r["action"] != "in_employees")
    return {"custname": custname, "customer": {"custname": custname, "custdes": cust.custdes if cust else "", "status": (cust.statdes or "") if cust else ""},
            "rows": rows, "only_in_priority": [], "counts": counts, "rules": [], "mock": bool(getattr(port, "mock", False)), "demo": demo}


async def execute(db: AsyncSession, company: Company, port, opts: dict, ids: set, user_name: str, trigger: str = "approved",
                  approve: bool = True) -> M365PushRun:
    """The chosen employees approved: their M365 changes are written to Priority now (one run for them alone).
    approve=False: the run for them writes only what does not wait for an approval (the nightly deactivation)."""
    rec = await engine.run(db, company, port, opts, "m365_approved" if approve else "m365_auto", user_name, only=ids,
                           approve=ids, mode="push", kinds=None if approve else {"status"})
    if rec.status == "error":
        raise SyncError(rec.error or "Priority")
    results, counts = [], {"create": 0, "update": 0, "deactivate": 0, "error": 0, "skipped": 0, "none": 0}
    for r in rec.rows or []:
        if not r.get("employee_id"):
            continue
        a = _action(r)
        status = "error" if a == "error" else "skipped" if a in ("skipped", "none") else "ok"
        if a in counts:
            counts[a] += 1
        results.append({"employee_id": r["employee_id"], "name": r["name"], "action": a, "status": status, "message": r.get("error") or "; ".join(r.get("warnings") or [])})
    run = M365PushRun(company_id=company.id, custname=ph.custname_of(company.portfolio_data), trigger=trigger, user_name=user_name,
                      counts=counts, rows=results)
    db.add(run)
    await db.commit()
    return run


async def auto_deactivate(db: AsyncSession, company: Company, port, opts: dict, source: str = "m365") -> Optional[M365PushRun]:
    """Employees Microsoft 365 / AD (`source`) says left, linked to a contact: INACTIVE='Y' without an approval (the
    tenant's / the AD source's «auto_deactivate»; AD since 2026-10-19 — like M365). Only the status goes."""
    if not ph.custname_of(company.portfolio_data):
        return None
    leavers = (await db.execute(select(Employee).where(Employee.company_id == company.id, Employee.source == source,
                                                       Employee.hidden_at.is_(None),
                                                       Employee.terminated_date.isnot(None), Employee.priority_key.isnot(None),
                                                       Employee.delete_due_at.is_(None)))).scalars().all()
    ids = {str(e.id) for e in leavers if (((e.priority_fields or {}).get(engine.SNAP) or {}).get(STATUS) or "") != "Y"}
    if not ids:
        return None
    return await execute(db, company, port, opts, ids, "מערכת", trigger=f"auto-deactivate-{source}" if source != "m365" else "auto-deactivate",
                         approve=False)
