"""
The Excel import with Microsoft 365 (owner 2026-11-26) — only when the person ticks «לבדוק התאמה מול Microsoft 365»:

* A NEW row of the file (no existing employee matched) is compared with the company's Microsoft 365 users (local copy
  `m365_users`, never a call to Microsoft): the e-mail, else a phone, else the exact name (services/employee_match.py) — only
  one user may fit, only a user no employee of the company is linked to yet, and one user for one row.
* For every field either side has, the person decides where the value comes from: the file, Microsoft 365 or nothing
  («להשאיר ריק») — also when one side is empty. A template (`SOURCE_MODES`, per field) decides for every row at once and is
  remembered for the company (`employee_settings.import_m365`); a row can be changed by hand (`rows[n][field]`), or told
  «לא אותו אדם» (`rows[n]["__link__"] = "no"`).
* The new employee is linked to the user (`m365_id`, approved — it is on «עובדים» at once); every Microsoft 365 value the person
  did not take is remembered in `employees.decisions`, so the sync does not bring it back (as a merge does).
* M365 values go only into fields the company already has (built-in, the fields with that meaning, «שם פרטי» / «שם משפחה» and
  the fields the M365 sync uses — services/m365/employees_sync.EXTRA); the import never adds fields for them.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import employee_fields as ef
from app.services import employee_match as em

LINK = "__link__"
KINDS = ("person", "unlicensed")


async def availability(db: AsyncSession, company_id, user) -> dict:
    """Can this person tick the box for this company, and why not."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings, user_can
    from app.models.m365 import M365Tenant, M365User
    if not module_enabled(await get_module_settings(db), "m365"):
        return {"available": False, "reason": "מודול Microsoft 365 כבוי", "users": 0}
    if not (user_can(user, "portfolio.m365", "read") or user_can(user, "m365.view", "read")):
        return {"available": False, "reason": "אין לכם הרשאה לצפות במשתמשי Microsoft 365", "users": 0}
    tenants = select(M365Tenant.id).where(M365Tenant.company_id == company_id)
    users = (await db.execute(select(M365User.id).where(M365User.tenant_ref.in_(tenants), M365User.deleted_at.is_(None)))).all()
    if not users:
        return {"available": False, "reason": "לחברה אין חשבון Microsoft 365 מחובר (או שעוד לא נקראו משתמשים)", "users": 0}
    return {"available": True, "reason": None, "users": len(users)}


def field_sources(settings: dict) -> dict:
    """{field key: the key of the M365 value (values_of)} — only fields the company has and shows."""
    from app.services.m365.employees_sync import EXTRA, EXTRA_ALIASES
    fields = [f for f in settings["fields"] if f["visible"]]
    out = {}
    for k in ("full_name", "email", "mobile_phone", "work_phone", "position", "username"):
        if any(f["key"] == k for f in fields):
            out[k] = k
    for meaning in ("email", "mobile_phone", "work_phone"):
        k = ef.meaning_field(settings, meaning)
        if k and k not in out:
            out[k] = meaning
    own = [f for f in fields if not f["builtin"]]
    for label, attr, _t, _in_table, col in EXTRA:
        if attr == "english_name":
            continue
        names = {ef._norm(label)} | {ef._norm(a) for a in EXTRA_ALIASES.get(label, set())}
        f = (next((x for x in own if col and x.get("priority") == col), None)
             or next((x for x in own if ef._norm(x["label"]) in names), None))
        if f is not None and f["key"] not in out:
            out[f["key"]] = label
    for part, (_key, label, _col, _names) in ef.NAME_PARTS.items():
        f = ef.name_part_field(settings["fields"], part)
        if f is not None and f["visible"]:
            out[f["key"]] = label
    return out


def pick(mode: str, file_v, m365_v) -> str:
    """The side a template mode takes for one field."""
    has_f, has_m = ef.plain_text(file_v) != "", ef.plain_text(m365_v) != ""
    if mode == "file_m365":
        return "file" if has_f or not has_m else "m365"
    if mode == "m365_file":
        return "m365" if has_m or not has_f else "file"
    return mode if mode in ("file", "m365", "none") else "file"


class Matcher:
    def __init__(self, users: list, linked: set, settings: dict):
        from app.services.m365.employees_sync import values_of
        self.settings = settings
        self.sources = field_sources(settings)
        self.pool = []
        for u in users:
            if u.deleted_at is not None or (u.kind or "") not in KINDS or u.object_id in linked:
                continue
            v = values_of(u)
            self.pool.append((u, em.of_values(v), v))
        self.used: dict = {}           # object id → the file row that took it

    @classmethod
    async def load(cls, db: AsyncSession, company_id, employees: list, settings: dict) -> "Matcher":
        from app.models.m365 import M365Tenant, M365User
        tenants = select(M365Tenant.id).where(M365Tenant.company_id == company_id)
        users = (await db.execute(select(M365User).where(M365User.tenant_ref.in_(tenants)))).scalars().all()
        return cls(users, {e.m365_id for e in employees if e.m365_id}, settings)

    def find(self, values: dict, name: str, row: int) -> tuple[Any, str, Optional[str]]:
        """(user, rule, note) — the one user this row looks like, or (None, "", why not)."""
        emails = [values.get("email"), values.get("username")]
        phones = [values.get("mobile_phone"), values.get("work_phone")]
        for meaning, bucket in (("email", emails), ("mobile_phone", phones), ("work_phone", phones)):
            k = ef.meaning_field(self.settings, meaning)
            if k and k not in ef.BUILTIN_KEYS:
                bucket.append(values.get(k))
        target = em.keys(emails, phones, name)
        hits, how = em.find(target, [(item, keys) for item, keys, _v in self.pool])
        if not hits:
            return None, "", None
        if len(hits) > 1:
            return None, how, f"נמצאו {len(hits)} משתמשי Microsoft 365 מתאימים לפי {em.HOW.get(how, how)} — לא קושר"
        u = hits[0]
        if u.object_id in self.used:
            return None, how, f"משתמש Microsoft 365 «{u.upn}» כבר הותאם לשורה {self.used[u.object_id]}"
        self.used[u.object_id] = row
        return u, how, None

    def values(self, u) -> dict:
        v = next(v for item, _k, v in self.pool if item is u)
        return {key: v.get(src) for key, src in self.sources.items()}


def choose(settings: dict, file_values: dict, m365_values: dict, template: dict, row_choice: dict) -> tuple[dict, list]:
    """(the values the employee gets, the per-field report). Values are coerced to the field types; a value of M365 that does
    not fit the field counts as empty."""
    fields = {f["key"]: f for f in settings["fields"]}
    keys = [f["key"] for f in settings["fields"] if f["visible"] and (f["key"] in file_values or f["key"] in m365_values)]
    out, report = {}, []
    for k in keys:
        f = fields[k]
        fv = file_values.get(k)
        mv, problem = ef.coerce(f, m365_values.get(k)) if ef.plain_text(m365_values.get(k)) else (None, None)
        if problem:
            mv = None
        mode = template.get(k) or ef.DEFAULT_SOURCE_MODE
        side = row_choice.get(k) if row_choice.get(k) in ("file", "m365", "none") else pick(mode, fv, mv)
        value = fv if side == "file" else mv if side == "m365" else None
        if value not in (None, ""):
            out[k] = value
        report.append({"key": k, "label": f["label"], "file": ef.plain_text(fv), "m365": ef.plain_text(mv), "choice": side,
                       "manual": k in row_choice})
    return out, report


def link_new(emp, u, m365_values: dict, chosen: dict, settings: dict, actor: str) -> None:
    """The new employee belongs to the user; the M365 values not taken are remembered (the sync does not bring them)."""
    emp.m365_id = u.object_id
    emp.m365_pending = {"approved": {"by": actor, "at": datetime.now(timezone.utc).isoformat()}}
    fields = {f["key"]: f for f in settings["fields"]}
    decisions = dict(emp.decisions or {})
    for k, raw in m365_values.items():
        if ef.plain_text(raw) == "" or k not in fields:
            continue
        mv, problem = ef.coerce(fields[k], raw)
        if problem or ef.plain_text(chosen.get(k)) == ef.plain_text(mv):
            continue
        decisions.setdefault(k, {})["m365"] = raw if not isinstance(raw, datetime) else raw.isoformat()
    emp.decisions = decisions or None
