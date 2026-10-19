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


def approved(e: Employee) -> bool:
    """Approved on the M365 / AD tab (owner 2026-10-17): on «עובדים», waiting for «עדכון ב-Priority» (nothing sent yet)."""
    return bool((e.m365_pending or {}).get("approved"))


def new_for_priority(e: Employee) -> bool:
    """Typed / Excel, active, without a contact: becomes one only by «עדכון ב-Priority» (owner 2026-10-17)."""
    return (e.source or "") not in IMPORTED and not e.priority_linked and e.terminated_date is None and e.delete_due_at is None


def priority_changes(e: Employee) -> list[str]:
    """What this employee has on the portal and Priority does not (owner 2026-10-18 — it goes to Priority only by a person's
    «סנכרון ... ל-Priority» on «עובדים»; «סנכרן עכשיו מ-Priority» would replace it, «בדיקה» warns):
    fields — waiting changes of a Priority contact (employees.proposed); approved — approved on the M365 / AD tab;
    new — typed / Excel without a contact; password — «סיסמה לאתר» made on the portal and not sent; status — «לא פעיל» /
    «פעיל» changed on the portal since the last sync."""
    from app.services import employee_proposals as prop
    out = []
    if e.delete_due_at is not None:
        return out
    if e.priority_linked and prop.active(e):
        out.append("fields")
    if approved(e):
        out.append("approved")
    if new_for_priority(e) and getattr(e, "_create_new", True):
        out.append("new")         # only while the sync settings let «סנכרון ... ל-Priority» create a contact
    if e.site_password_dirty and e.site_password_enc and (e.priority_linked or "new" in out or "approved" in out):
        out.append("password")
    snap = (e.priority_fields or {}).get("_sync") or {}
    if e.priority_linked and "INACTIVE" in snap and ("Y" if e.terminated_date else "") != (snap.get("INACTIVE") or ""):
        out.append("status")
    return out


async def mark_create_new(db, rows) -> None:
    """Tell priority_changes whether «new» counts: only while the sync settings let the button create a contact
    (create_in_priority and a direction to Priority) — else the button could never send them and stayed lit (2026-10-19)."""
    from app.services.priority_sync.settings import load
    _row, opts = await load(db)
    ok = bool(opts["create_in_priority"]) and opts["direction"] in ("both", "to_priority")
    for e in rows:
        e._create_new = ok


def is_core(e: Employee, uses_priority: bool) -> bool:
    """Does the row belong on «עובדים»: not imported, or already a Priority contact, or approved (waiting for «עדכון ב-
    Priority»), or (no Priority) approved."""
    if (e.source or "") not in IMPORTED or e.priority_linked or approved(e):
        return True
    return not uses_priority and not pending_new(e)


async def uses_priority(db: AsyncSession, company: Company) -> bool:
    """The company's employees go to Priority: it has its Priority customer number («מספר לקוח ב-Priority» on «דף הבית»)
    — the same condition the approval needs."""
    from app.services import portfolio_home as ph
    return bool(ph.custname_of(company.portfolio_data))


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
    """The M365 row and the AD row of the same person → one row (kept: the Priority contact, else the owner's row)."""
    from app.models.m365 import M365Tenant, M365User
    out = {"merged": 0, "conflicts": 0}
    rows = (await db.execute(select(Employee).where(Employee.company_id == company.id, Employee.delete_due_at.is_(None)))).scalars().all()
    m365_rows = [e for e in rows if e.m365_id and not e.ad_guid]
    ad_rows = [e for e in rows if e.ad_guid and not e.m365_id]
    if not m365_rows or not ad_rows:
        return out
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company.id))).scalars().first()
    on_prem = {}
    if tenant:
        on_prem = {u.object_id: u.on_prem_guid for u in (await db.execute(
            select(M365User).where(M365User.tenant_ref == tenant.id, M365User.on_prem_guid.isnot(None)))).scalars()}
    by_guid = {e.ad_guid: e for e in ad_rows}
    by_mail = {}
    for e in ad_rows:
        for k in {_email(e), (e.username or "").strip().lower()} - {""}:
            by_mail.setdefault(k, e)
    first = await owner(db, company)
    gone = set()
    for m in m365_rows:
        a = by_guid.get(on_prem.get(m.m365_id) or "") or by_mail.get(_email(m)) or by_mail.get((m.username or "").strip().lower())
        if a is None or a.id in gone:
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
    if out["merged"]:
        await db.flush()
    return out
