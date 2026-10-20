"""
The history of an employee (owner 2026-10-20): what changed, when, by whom and from where — every writer records here.

    snap = history.snapshot(e)                 # before the change
    ...change the employee...
    history.changed(db, e, snap, source, actor, action="update")   # writes a row only if something differs

Sources: manual (the portal's form / page), excel, m365, ad, priority (the sync read it), merge, system. Actions: create,
update, status, pull (from Priority), push (to Priority), create_contact, conflict, error, merge, hide, restore, link,
password, decision. Passwords are never written — only «נוצרה» / «נשלחה». Field labels are the company's.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Employee, EmployeeHistory
from app.services import employee_fields as ef

STATUS = "__status__"
MAX_ROWS_PER_EMPLOYEE = 500


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if v is True:
        return "כן"
    if v is False:
        return "לא"
    return ef.plain_text(v)


def snapshot(e: Employee) -> dict:
    out = {k: getattr(e, k) for k in ef.BUILTIN_KEYS}
    out.update(dict(e.extra_data or {}))
    out[STATUS] = "לא פעיל" if e.terminated_date else "פעיל"
    return out


def diff(settings: Optional[dict], before: dict, after: dict) -> list[dict]:
    labels = {f["key"]: f["label"] for f in (settings or {}).get("fields", [])}
    out = []
    for k in list(dict.fromkeys(list(before) + list(after))):
        a, b = _text(before.get(k)), _text(after.get(k))
        if a != b:
            out.append({"field": k, "label": "סטטוס" if k == STATUS else labels.get(k, k), "old": a, "new": b})
    return out


def record(db: AsyncSession, e: Employee, action: str, source: str, actor: Optional[str] = None,
           changes: Optional[list] = None, note: Optional[str] = None) -> None:
    """One history row (added to the session; committed with the change). Never fails the change."""
    try:
        if e.id is None or e.company_id is None:
            return
        db.add(EmployeeHistory(company_id=e.company_id, employee_id=e.id, source=(source or "manual")[:16], actor=(actor or None),
                               action=action[:24], changes=changes or None, note=(note or None) and note[:2000]))
    except Exception:            # pragma: no cover — the history is a bonus
        pass


def changed(db: AsyncSession, e: Employee, before: dict, source: str, actor: Optional[str] = None, action: str = "update",
            settings: Optional[dict] = None, note: Optional[str] = None) -> bool:
    """Record the difference since `before` (a snapshot()); nothing when nothing changed."""
    ch = diff(settings, before, snapshot(e))
    if not ch and not note:
        return False
    record(db, e, action, source, actor, ch, note)
    return True


def columns_changes(settings: Optional[dict], items: dict) -> list[dict]:
    """{Priority column: (old, new)} → rows with the company's labels (the sync's pull / push)."""
    from app.services.priority_sync.columns import COLUMNS, PASSWORD
    by_col = {f.get("priority"): f["label"] for f in (settings or {}).get("fields", []) if f.get("priority")}
    out = []
    for col, (old, new) in items.items():
        if col == PASSWORD:
            out.append({"field": col, "label": "סיסמה לאתר", "old": "", "new": "(נשלחה)"})
            continue
        label = "סטטוס (לא פעיל)" if col == "INACTIVE" else by_col.get(col) or COLUMNS.get(col, (col,))[0]
        out.append({"field": col, "label": label, "old": _text(old), "new": _text(new)})
    return out


async def listing(db: AsyncSession, company_id, employee_id, limit: int = 300) -> list[dict]:
    from sqlalchemy import desc, select
    rows = (await db.execute(select(EmployeeHistory).where(EmployeeHistory.company_id == company_id,
                                                           EmployeeHistory.employee_id == employee_id)
                             .order_by(desc(EmployeeHistory.id)).limit(limit))).scalars().all()
    return [{"id": r.id, "at": r.at.isoformat() if r.at else None, "source": r.source, "actor": r.actor, "action": r.action,
             "changes": r.changes or [], "note": r.note} for r in rows]
