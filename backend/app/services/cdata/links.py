"""
A C-Data customer ↔ a portal company (cdata_links, one-to-one like Acronis / ScreenConnect — owner 2026-10-21): the
portal SUGGESTS, a person links. Evidence, strongest first:
  tenant   the customer's Microsoft tenant is the tenant of the company's Microsoft 365 connection   → high
  domain   a customer domain is a domain of the company (its M365 tenant, «מעקב דומיינים», its «בית»)   → medium
  name     the names are alike                                                                     → low
Only our own tables are read.
"""
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdCustomer, CdLink
from app.models.company import Company

STOP = {"ltd", "inc", "llc", "co", "בעמ", "בע\"מ", "בע'מ", "limited", "the", "group", "ח.פ"}
RANK = {"high": 0, "medium": 1, "low": 2}


def words(name: str) -> set[str]:
    n = re.sub(r"[^\w֐-׿ ]+", " ", (name or "").lower())
    return {w for w in n.split() if len(w) > 1 and w not in STOP}


def alike(a: str, b: str) -> bool:
    wa, wb = words(a), words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


async def evidence(db: AsyncSession) -> dict:
    """tenant → company, domain → company, the companies (id → name)."""
    from app.models.domain import Domain
    from app.models.m365 import M365Tenant
    companies = {c.id: c.name for c in (await db.execute(select(Company).where(Company.is_active.isnot(False)))).scalars()}
    tenants, domains = {}, {}
    for t in (await db.execute(select(M365Tenant).where(M365Tenant.mode != "demo"))).scalars():
        if t.company_id in companies:
            tenants[(t.tenant_id or "").lower()] = t.company_id
            for d in t.domains or []:
                domains.setdefault(str(d).lower(), t.company_id)
    for d in (await db.execute(select(Domain).where(Domain.company_id.isnot(None)))).scalars():
        if d.company_id in companies:
            domains.setdefault(d.url.lower(), d.company_id)
    return {"tenants": tenants, "domains": domains, "companies": companies}


def suggest_one(c: CdCustomer, ev: dict, taken: set) -> dict | None:
    hits = []
    if c.tenant_id and ev["tenants"].get(c.tenant_id) and ev["tenants"][c.tenant_id] not in taken:
        hits.append((ev["tenants"][c.tenant_id], "high", "אותו tenant של Microsoft 365"))
    for d in c.domains or []:
        cid = ev["domains"].get(d.lower())
        if cid and cid not in taken:
            hits.append((cid, "medium", f"הדומיין {d}"))
    for cid, name in ev["companies"].items():
        if cid not in taken and alike(c.name, name):
            hits.append((cid, "low", "שם דומה"))
    if not hits:
        return None
    cid, conf, reason = sorted(hits, key=lambda h: RANK[h[1]])[0]
    return {"company_id": str(cid), "company": ev["companies"].get(cid), "confidence": conf, "reason": reason}


async def links_map(db: AsyncSession) -> dict:
    return {ln.account_id: ln for ln in (await db.execute(select(CdLink))).scalars()}


async def link(db: AsyncSession, account_id: int, company_id, user_name: str) -> CdLink:
    """One-to-one: refused (ValueError with the reason) when either side is already linked elsewhere."""
    other = (await db.execute(select(CdLink).where(CdLink.company_id == company_id))).scalars().first()
    if other and other.account_id != account_id:
        raise ValueError("החברה כבר משויכת ללקוח אחר ב-C-Data — בטלו את השיוך קודם")
    cur = await db.get(CdLink, account_id)
    if cur and cur.company_id != company_id:
        raise ValueError("הלקוח כבר משויך לחברה אחרת — בטלו את השיוך קודם")
    if cur:
        return cur
    row = CdLink(account_id=account_id, company_id=company_id, linked_by=user_name)
    db.add(row)
    await db.commit()
    return row
