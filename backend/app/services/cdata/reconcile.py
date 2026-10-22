"""
Bought in C-Data ↔ used in Microsoft 365 (owner 2026-10-22). A C-Data licence subscription carries OcpSubscriptionId =
Microsoft's commerceSubscriptionId, which the M365 module keeps on m365_subscriptions.commerce_id — an exact match, no
guessing by names. Per SKU of the tenant: licences in the tenant (all subscriptions), of them bought through C-Data,
assigned to users (consumed), free. Only our own copies are read.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdLink, CdSubscription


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
    by_commerce = {m.commerce_id: m for m in msubs if m.commerce_id}
    groups: dict = {}
    for s in subs:
        m = by_commerce.get((s.ocp_id or "").lower())
        if not m:
            out["unmatched"].append(_sub(s))
            continue
        g = groups.setdefault(m.sku_id, {"sku_id": m.sku_id, "part_number": m.part_number, "name": m.name, "cdata": 0, "subscriptions": []})
        g["cdata"] += s.quantity or 0
        g["subscriptions"].append({**_sub(s), "m365_total": m.total, "m365_status": m.status})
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
