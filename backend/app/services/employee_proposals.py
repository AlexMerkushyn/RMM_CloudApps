"""
Priority is the company's main list (owner 2026-10-13, «Значения Priority + отметка»).

A Priority-linked employee always shows Priority's values. What Microsoft 365 / AD / an Excel import / a person changes in
a field linked to a Priority column that the portal may write is not written into the field: it waits in
`employees.proposed` = {column: {"new": portal value, "src": m365|ad|excel|manual, "at", "dismissed"?}} and the page marks
the field (Priority's value → the proposed one). Nothing goes by itself: «עדכון ב-Priority» (one row or the chosen ones)
runs the one Priority writer for those employees as approved (engine.run uses the proposals as the portal values, and on
success writes them into the fields); «ביטול» marks a proposal dismissed — the same value from the same source is not
raised again, a different one is. A proposal Priority already has is dropped by the sync.

Writers call `before(e, ctx)` before they set values and `divert(e, ctx, snapshot, src)` after.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm.attributes import flag_modified

from app.models.employee import Employee


def context(settings: dict, opts: Optional[dict]) -> dict:
    """{field key: (column, field)} of the fields whose changes become proposals: linked to a Priority column the portal
    writes (the column writable, the sync on to Priority for it)."""
    from app.services.priority_sync.columns import COLUMNS
    from app.services.priority_sync.settings import pushes
    out = {}
    for f in settings["fields"]:
        col = f.get("priority")
        if col in COLUMNS and COLUMNS[col][3] and (opts is None or pushes(opts, col)):
            out[f["key"]] = (col, f)
    return out


async def load_context(db, settings: dict) -> dict:
    from app.services.priority_sync.settings import load
    _row, opts = await load(db)
    return context(settings, opts)


def _raw(e: Employee, f: dict):
    return getattr(e, f["key"]) if f["builtin"] else (e.extra_data or {}).get(f["key"])


def before(e: Employee, ctx: dict) -> dict:
    return {k: _raw(e, f) for k, (_c, f) in ctx.items()}


def active(e: Employee) -> dict:
    return {c: p for c, p in (e.proposed or {}).items() if not p.get("dismissed")}


def divert(e: Employee, ctx: dict, snapshot: dict, src: str) -> list:
    """After a writer set values: on a Priority-linked employee every changed linked field goes back to its value
    (Priority's) and the new value becomes a proposal. Returns the columns proposed."""
    if not e.priority_linked or not ctx:
        return []
    from app.services.priority_sync.engine import canon, set_portal
    props = dict(e.proposed or {})
    out = []
    now = datetime.now(timezone.utc).isoformat()
    for key, (col, f) in ctx.items():
        new, old = _raw(e, f), snapshot.get(key)
        if canon(col, new) == canon(col, old):
            continue
        set_portal(e, f, old)
        if f["builtin"] and key == "full_name" and not old:
            continue
        cur = props.get(col)
        if cur and cur.get("dismissed") and canon(col, cur.get("new")) == canon(col, new) and cur.get("src") == src:
            continue                                  # dismissed by a person: the same value is not raised again
        props[col] = {"new": new if not isinstance(new, datetime) else new.isoformat(), "src": src, "at": now}
        out.append(col)
    if props != (e.proposed or {}):
        e.proposed = props or None
        flag_modified(e, "proposed")
    return out


def propose(e: Employee, col: str, value, src: str) -> None:
    """A value for a column straight from the sync (the first link of an imported person whose value Priority has another)."""
    props = dict(e.proposed or {})
    cur = props.get(col)
    if cur and cur.get("dismissed") and cur.get("new") == value:
        return
    props[col] = {"new": value, "src": src, "at": datetime.now(timezone.utc).isoformat()}
    e.proposed = props
    flag_modified(e, "proposed")


def drop(e: Employee, cols=None, dismiss: bool = False) -> None:
    props = dict(e.proposed or {})
    for c in list(props):
        if cols is None or c in cols:
            if dismiss:
                props[c] = {**props[c], "dismissed": True}
            else:
                props.pop(c)
    e.proposed = props or None
    flag_modified(e, "proposed")
