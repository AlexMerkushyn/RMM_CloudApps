"""
Bought in C-Data ↔ used in Microsoft 365 (owner 2026-10-22). Per SKU of the tenant: licences in the tenant (all
subscriptions), of them bought through C-Data, assigned to users (consumed), free. Only our own copies are read.

A C-Data licence subscription is matched to a subscription of the tenant (m365_subscriptions), strongest first:
  id        OcpSubscriptionId = Microsoft's subscription / commerce id — in our tenants (checked 2026-10-22) Graph's ids
            never equal it, so this stays only for tenants where they do
  date      the same product and the same purchase day (Graph createdDateTime = C-Data BillingStartDate — exact on
            every pair checked 2026-10-22)
  quantity  the same product and the same quantity, when only one subscription of the tenant fits
The product is compared by name without «(NCE)» (Graph's friendly name — «Exchange Online (Plan 1)» — is C-Data's
display name); a name that only contains the other («Exchange Online Archiving for Exchange Online») needs the date.
Each subscription of the tenant is matched once.
"""
import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdLink, CdSubscription

MATCH_LABEL = {"id": "לפי מזהה המנוי", "date": "לפי המוצר ותאריך הרכישה", "quantity": "לפי המוצר והכמות"}


def norm(name: str) -> str:
    n = re.sub(r"\(\s*nce\s*\)|\bnce\b", " ", (name or "").lower())
    return re.sub(r"[^0-9a-z֐-׿]+", "", n)


def same_product(a: str, b: str) -> str:
    """'exact' | 'contains' | ''"""
    x, y = norm(a), norm(b)
    if not x or not y:
        return ""
    if x == y:
        return "exact"
    return "contains" if len(min(x, y, key=len)) >= 8 and (x in y or y in x) else ""


def _same_day(a, b) -> bool:
    return bool(a and b) and abs(a - b) <= timedelta(days=1)


def match_subscriptions(cd_subs: list, m_subs: list) -> dict:
    """{C-Data account id: (M365Subscription, how)} — one tenant subscription for one C-Data subscription"""
    out, taken = {}, set()
    by_id = {}
    for m in m_subs:
        for k in (m.commerce_id, (m.sub_id or "").lower()):
            if k:
                by_id[k] = m
    for s in cd_subs:
        m = by_id.get((s.ocp_id or "").lower())
        if m and m.id not in taken:
            out[s.account_id] = (m, "id")
            taken.add(m.id)
    for s in cd_subs:
        if s.account_id in out:
            continue
        cands = [(m, same_product(s.display_name or "", m.name or m.part_number or "")) for m in m_subs if m.id not in taken]
        cands = [(m, how) for m, how in cands if how]
        dated = [m for m, _ in cands if _same_day(m.created, s.billing_start)]
        if dated:
            best = sorted(dated, key=lambda m: (m.total != s.quantity, (m.status or "") != "Enabled"))[0]
            out[s.account_id] = (best, "date")
            taken.add(best.id)
            continue
        same_qty = [m for m, how in cands if how == "exact" and m.total == s.quantity and (m.status or "") != "Suspended"]
        if len(same_qty) == 1:
            out[s.account_id] = (same_qty[0], "quantity")
            taken.add(same_qty[0].id)
    return out


async def for_company(db: AsyncSession, company_id) -> dict:
    from app.models.m365 import M365Sku, M365Subscription, M365Tenant
    link = (await db.execute(select(CdLink).where(CdLink.company_id == company_id))).scalars().first()
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id))).scalars().first()
    out = {"linked": bool(link), "m365": bool(tenant and tenant.mode != "demo"), "skus": [], "unmatched": [], "ok": True}
    if not link:
        return out
    subs = (await db.execute(select(CdSubscription).where(CdSubscription.customer_id == link.account_id, CdSubscription.kind == "licence",
                                                          CdSubscription.removed_at.is_(None), CdSubscription.state == "Active"))).scalars().all()
    if not out["m365"]:
        out["unmatched"] = [_sub(s) for s in subs]
        return out
    msubs = (await db.execute(select(M365Subscription).where(M365Subscription.tenant_ref == tenant.id))).scalars().all()
    skus = {k.sku_id: k for k in (await db.execute(select(M365Sku).where(M365Sku.tenant_ref == tenant.id))).scalars()}
    matched = match_subscriptions(subs, msubs)
    groups: dict = {}
    for s in subs:
        if s.account_id not in matched:
            out["unmatched"].append(_sub(s))
            continue
        m, how = matched[s.account_id]
        g = groups.setdefault(m.sku_id, {"sku_id": m.sku_id, "part_number": m.part_number, "name": m.name, "cdata": 0, "subscriptions": []})
        g["cdata"] += s.quantity or 0
        g["subscriptions"].append({**_sub(s), "m365_total": m.total, "m365_status": m.status, "match": how, "match_label": MATCH_LABEL[how]})
    for sku_id, g in groups.items():
        k = skus.get(sku_id)
        g["in_tenant"] = k.enabled_units if k else None
        g["assigned"] = k.consumed_units if k else None
        g["free"] = (k.enabled_units - k.consumed_units) if k else None
        g["other_sources"] = (k.enabled_units - g["cdata"]) if k else None
        g["state"] = ("unused" if g["free"] and g["free"] > 0 else "over" if g["free"] is not None and g["free"] < 0 else "ok")
        out["skus"].append(g)
    out["skus"].sort(key=lambda g: (g["state"] == "ok", g["name"] or ""))
    out["ok"] = all(g["state"] == "ok" for g in out["skus"]) and not out["unmatched"]
    return out


def _sub(s: CdSubscription) -> dict:
    return {"account_id": s.account_id, "name": s.display_name, "quantity": s.quantity, "billing_type": s.billing_type,
            "contract_end": s.contract_end.isoformat() if s.contract_end else None,
            "unit_price": float(s.unit_price) if s.unit_price is not None else None, "currency": s.currency}
