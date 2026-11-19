"""
One person = one employee row, and which rows are the company's employees (owner 2026-10-13).

«עובדים» in «תיק לקוח» is the company's main list: the people that are in Priority (and the ones typed / imported from
Excel on the portal, which the sync takes to Priority). What Microsoft 365 / Active Directory bring is shown on the
M365 / AD tab until a person approves it and it is created in Priority — only then it joins «עובדים» (`is_core`).
A company without a Priority customer has no Priority to wait for: its approved imports join at once.

A person who is in both AD and M365 used to get two rows (each system kept its own id in `external_id` and refused a
row with another id). Now every row keeps both ids (`m365_id`, `ad_guid`); the exact link between the systems is the
AD objectGUID that M365 keeps for a user synced from AD (`onPremisesImmutableId` → `M365User.on_prem_guid`), then the
e-mail / UPN. `merge_duplicates` joins the pairs that already exist (never two rows that are both Priority contacts —
those are left for a person and counted as `conflicts`).
"""
import base64
import logging
import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee

log = logging.getLogger(__name__)
IMPORTED = ("m365", "ad")
FIELDS = ("full_name", "email", "work_phone", "mobile_phone", "position", "username")


def guid_from_immutable(value: Optional[str]) -> Optional[str]:
    """onPremisesImmutableId (base64 of the objectGUID bytes, little-endian) → the GUID text the AD script sends."""
    if not value:
        return None
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4))
        return str(uuid.UUID(bytes_le=raw)) if len(raw) == 16 else None
    except (ValueError, TypeError):
        return None


def pending_new(e: Employee) -> bool:
    return bool((e.m365_pending or {}).get("new"))


def stuck_imported(e: Employee) -> bool:
    """Imported (M365 / AD), active, no Priority contact and no mark at all: it was added to «עובדים» while the company had no
    Priority (or before the approval gate) — with Priority it belongs nowhere, so the tab offers it again (`approval.mark`
    accepts it as «legacy»). New approvals set the «approved» mark and never leave such a row (2026-10-31)."""
    return ((e.source or "") in IMPORTED and e.m365_pending is None and not e.priority_linked
            and e.terminated_date is None and e.delete_due_at is None and e.hidden_at is None)


def approved(e: Employee) -> bool:
    """Approved on the M365 / AD tab (owner 2026-10-17): on «עובדים», waiting for «עדכון ב-Priority» (nothing sent yet)."""
    return bool((e.m365_pending or {}).get("approved"))


def new_for_priority(e: Employee) -> bool:
    """Typed / Excel, active, without a contact: becomes one only by «עדכון ב-Priority» (owner 2026-10-17)."""
    return (e.source or "") not in IMPORTED and not e.priority_linked and e.terminated_date is None and e.delete_due_at is None


# the context of `outbox` (set on the rows by `annotate`); without it: everything allowed (tests, one row)
DEFAULT_CTX = {"uses_priority": True, "create": True, "status": True, "suggested": frozenset()}


def outbox(e: Employee) -> list[dict]:
    """THE one answer to «what goes to Priority for this employee» (owner 2026-10-19 — the page, the counts, the buttons
    and the engine's push all read it, so a button never lights for something that will not go):
    [{kind, columns?, blocked?}] — kind: fields (changes of a Priority contact), conflict (the portal and Priority
    differ — a person chooses), new (typed / Excel without a contact), approved (approved on the M365 / AD tab), status
    («לא פעיל» / «פעיל» changed on the portal), password (made on the portal, not sent). `blocked` = why it will not go
    (shown on the row; never counted as waiting)."""
    from app.services import employee_proposals as prop
    if e.delete_due_at is not None or e.hidden_at is not None:
        return []
    ctx = getattr(e, "_ctx", None) or DEFAULT_CTX
    if not ctx["uses_priority"]:
        return []
    out: list[dict] = []
    if e.priority_linked:
        props = prop.active(e)
        ok = sorted(c for c, p in props.items() if not p.get("conflict") and not p.get("refused"))
        conflicts = sorted(c for c, p in props.items() if p.get("conflict"))
        refused = sorted(c for c, p in props.items() if p.get("refused") and not p.get("conflict"))
        if ok:
            out.append({"kind": "fields", "columns": ok})
        if conflicts:
            out.append({"kind": "conflict", "columns": conflicts,
                        "blocked": "הערך בפורטל שונה מהערך ב-Priority — בחרו איזה להשאיר לפני השליחה"})
        if refused:
            out.append({"kind": "refused", "columns": refused,
                        "blocked": "Priority לא מקבלת את הערך — תקנו אותו או השאירו את הערך של Priority"})
        snap = (e.priority_fields or {}).get("_sync") or {}
        if "INACTIVE" in snap and ("Y" if e.terminated_date else "") != (snap.get("INACTIVE") or ""):
            out.append({"kind": "status"} if ctx["status"] else
                       {"kind": "status", "blocked": "סנכרון הסטטוס עם Priority כבוי בהגדרות — «לא פעיל» לא יישלח"})
        if e.site_password_dirty and e.site_password_enc:
            out.append({"kind": "password"})
        return out
    kind = "approved" if approved(e) else "new" if new_for_priority(e) else None
    if kind is None:
        return out
    return out + new_item(e, kind)


def new_item(e: Employee, kind: str) -> list[dict]:
    """The outbox of a person without a contact (also what approving an M365 / AD person would do — the tab's plan)."""
    ctx = getattr(e, "_ctx", None) or DEFAULT_CTX
    out: list[dict] = []
    if e.terminated_date is not None:
        out.append({"kind": kind, "blocked": "העובד לא פעיל — לא נוצר לו איש קשר ב-Priority"})
    elif str(e.id) in ctx["suggested"]:
        out.append({"kind": kind, "blocked": "נמצא איש קשר / עובד דומה — אשרו או דחו את «הצעת הקישור» לפני השליחה"})
    elif not ctx["create"]:
        out.append({"kind": kind, "blocked": "יצירת אנשי קשר חדשים ב-Priority כבויה בהגדרות הסנכרון"})
    else:
        out.append({"kind": kind})
        if e.site_password_dirty and e.site_password_enc:
            out.append({"kind": "password"})
    return out


def priority_changes(e: Employee) -> list[str]:
    """What «סנכרון ... ל-Priority» sends for this employee now (the kinds of `outbox` that are not blocked)."""
    return [x["kind"] for x in outbox(e) if not x.get("blocked")]


async def context(db, company: Company) -> dict:
    """The context of `outbox` for a company: the sync settings, whether it uses Priority, its open link suggestions."""
    from app.models.employee import EmployeeLinkSuggestion
    from app.services.priority_sync.settings import load
    _row, opts = await load(db)
    rows = (await db.execute(select(EmployeeLinkSuggestion.employee_id, EmployeeLinkSuggestion.other_id).where(
        EmployeeLinkSuggestion.company_id == company.id, EmployeeLinkSuggestion.status == "open"))).all()
    counts: dict = {}
    for a, b in rows:
        for x in (a, b):
            if x:
                counts[str(x)] = counts.get(str(x), 0) + 1
    return {"uses_priority": await uses_priority(db, company), "create": bool(opts["create_in_priority"]),
            "status": bool(opts["status_sync"]), "suggested": frozenset(counts), "suggestion_counts": counts}


async def annotate(db, company: Company, rows) -> dict:
    """Put the company's context on the rows (their `outbox` / `priority_changes` / `link_suggestions` read it)."""
    ctx = await context(db, company)
    for e in rows:
        e._ctx = ctx
        e._suggestions = ctx["suggestion_counts"].get(str(e.id), 0)
    return ctx


def is_core(e: Employee, uses_priority: bool) -> bool:
    """Does the row belong on «עובדים»: not imported, or already a Priority contact, or approved (waiting for «עדכון ב-
    Priority»), or (no Priority) approved."""
    if (e.source or "") not in IMPORTED or e.priority_linked or approved(e):
        return True
    return not uses_priority and not pending_new(e)


async def on_employees_page(db: AsyncSession, rows: list) -> list:
    """[(Employee, Company), …] → only the people shown on «עובדים» (`is_core`): M365 / AD users still waiting on «אישור לעובדים» are
    not there, so a phone number must not find them either (owner 2026-11-19: a test M365 account with the owner's mobile in another
    company made his own number «many people» — the voice assistant did not recognise him)."""
    uses: dict = {}
    out = []
    for e, c in rows:
        if c.id not in uses:
            uses[c.id] = await uses_priority(db, c)
        if is_core(e, uses[c.id]):
            out.append((e, c))
    return out


async def uses_priority(db: AsyncSession, company: Company) -> bool:
    """The company's employees go to Priority: it has its Priority customer number («מספר לקוח ב-Priority» on «דף הבית»)
    and the Priority sync module is on (off = like a company without Priority: nothing waits for it, 2026-10-19)."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services import portfolio_home as ph
    if not ph.custname_of(company.portfolio_data):
        return False
    return module_enabled(await get_module_settings(db), "priority_sync")


async def owner(db: AsyncSession, company: Company) -> str:
    """Which system owns a person that both bring: the AD option «primary» (auto = M365 when the company has a tenant)."""
    from app.models.ad_sync import AdSyncSource
    from app.models.m365 import M365Tenant
    from app.services.ad_sync import settings as ads
    src = await db.get(AdSyncSource, company.id)
    primary = ads.normalize(src.options if src else {})["primary"] if src else "auto"
    if primary in ("m365", "ad"):
        return primary
    has_m365 = (await db.execute(select(M365Tenant.id).where(M365Tenant.company_id == company.id).limit(1))).first() is not None
    return "m365" if has_m365 else "ad"


def _email(e: Employee) -> str:
    return (e.email or "").strip().lower()


async def merge_duplicates(db: AsyncSession, company: Company) -> dict:
    """The M365 row and the AD row of the SAME directory object (the objectGUID M365 keeps for a user synced from AD) →
    one row (kept: the Priority contact, else the owner's row). Rows that only share an e-mail are not merged by themselves
    any more (owner 2026-10-19): they become a «הצעת קישור»."""
    from app.models.m365 import M365Tenant, M365User
    from app.services import employee_links as links
    out = {"merged": 0, "conflicts": 0}
    rows = (await db.execute(select(Employee).where(Employee.company_id == company.id, Employee.delete_due_at.is_(None),
                                                    Employee.hidden_at.is_(None)))).scalars().all()
    m365_rows = [e for e in rows if e.m365_id and not e.ad_guid]
    ad_rows = [e for e in rows if e.ad_guid and not e.m365_id]
    if not m365_rows or not ad_rows:
        return out
    tenant_ids = [i for (i,) in (await db.execute(select(M365Tenant.id).where(M365Tenant.company_id == company.id))).all()]     # all the company's accounts
    on_prem = {}
    if tenant_ids:
        on_prem = {u.object_id: (u.on_prem_guid or "").lower() for u in (await db.execute(
            select(M365User).where(M365User.tenant_ref.in_(tenant_ids), M365User.on_prem_guid.isnot(None)))).scalars()}
    by_guid = {e.ad_guid: e for e in ad_rows}
    by_mail = {}
    for e in ad_rows:
        for k in {_email(e), (e.username or "").strip().lower()} - {""}:
            by_mail.setdefault(k, e)
    first = await owner(db, company)
    known = await links.pairs(db, company.id)
    gone = set()
    for m in m365_rows:
        a = by_guid.get(on_prem.get(m.m365_id) or "")
        if a is None:
            b = by_mail.get(_email(m)) or by_mail.get((m.username or "").strip().lower())
            if b is not None and b.id not in gone:
                await links.suggest(db, company.id, b, "email", other=m, known=known)
            continue
        if a.id in gone:
            continue
        if m.priority_linked and a.priority_linked:
            out["conflicts"] += 1                     # two Priority contacts: a person decides which one stays
            log.warning("employees %s / %s of %s: the same person, both in Priority", m.id, a.id, company.name)
            continue
        keep, drop = (m, a) if m.priority_linked else (a, m) if a.priority_linked else ((m, a) if first == "m365" else (a, m))
        for f in FIELDS:
            if not getattr(keep, f) and getattr(drop, f):
                setattr(keep, f, getattr(drop, f))
        extra = dict(keep.extra_data or {})
        for k, v in (drop.extra_data or {}).items():
            if v not in (None, "") and extra.get(k) in (None, ""):
                extra[k] = v
        keep.extra_data = extra
        keep.m365_id, keep.ad_guid = m.m365_id, a.ad_guid
        if keep.terminated_date is not None and drop.terminated_date is None:
            keep.terminated_date = None                # active in one of the systems = active
        await db.delete(drop)
        gone.add(drop.id)
        out["merged"] += 1
    await db.flush()
    return out
