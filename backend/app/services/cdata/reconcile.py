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

Free licences (in the tenant, not assigned) of a SKU bought through C-Data are a saving (owner 2026-10-23): at most what
C-Data sold can go down — inside the full-refund window at once, otherwise at the (monthly / yearly) renewal through the
renewal settings (reduce_hint). unused_all() gives them over every linked company for the overview and the alerts.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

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


REDUCE = {"refund": "אפשר להקטין עכשיו עם החזר מלא — עד {d}", "month": "אפשר להקטין בחידוש החודשי — {d}",
          "renewal": "אפשר להקטין בחידוש — {d} («הגדרות חידוש» במנוי)"}


def reduce_hint(subs: list, now: datetime) -> Optional[dict]:
    """the earliest moment the C-Data quantity can go down: inside the full-refund window, at the monthly (P1M) or the
    yearly renewal (through the renewal settings)"""
    best = None
    for s in subs:
        if s.full_refund_end and s.full_refund_end > now:
            h = {"when": "refund", "date": s.full_refund_end}
        elif s.contract_end:
            monthly = s.commitment_months == 1 or (s.billing_type or "").endswith("P1M")
            h = {"when": "month" if monthly else "renewal", "date": s.contract_end}
        else:
            continue
        h["account_id"] = s.account_id
        if best is None or h["date"] < best["date"]:
            best = h
    if best:
        best["text"] = REDUCE[best["when"]].format(d=best["date"].astimezone().strftime("%d/%m/%Y"))
        best["date"] = best["date"].isoformat()
    return best


def build(subs: list, m_subs: list, skus: dict, now: Optional[datetime] = None) -> dict:
    """the reconcile of one tenant: SKU groups (bought / in the tenant / assigned / free / other sources + what can be
    saved) and the C-Data subscriptions not found in the tenant"""
    now = now or datetime.now(timezone.utc)
    out = {"skus": [], "unmatched": []}
    matched = match_subscriptions(subs, m_subs)
    groups: dict = {}
    rows: dict = {}
    for s in subs:
        if s.account_id not in matched:
            out["unmatched"].append(_sub(s))
            continue
        m, how = matched[s.account_id]
        g = groups.setdefault(m.sku_id, {"sku_id": m.sku_id, "part_number": m.part_number, "name": m.name, "cdata": 0, "subscriptions": []})
        g["cdata"] += s.quantity or 0
        g["subscriptions"].append({**_sub(s), "m365_total": m.total, "m365_status": m.status, "match": how, "match_label": MATCH_LABEL[how]})
        rows.setdefault(m.sku_id, []).append(s)
    for sku_id, g in groups.items():
        k = skus.get(sku_id)
        g["in_tenant"] = k.enabled_units if k else None
        g["assigned"] = k.consumed_units if k else None
        g["free"] = (k.enabled_units - k.consumed_units) if k else None
        g["other_sources"] = (k.enabled_units - g["cdata"]) if k else None
        g["state"] = ("unused" if g["free"] and g["free"] > 0 else "over" if g["free"] is not None and g["free"] < 0 else "ok")
        g["saving"] = None
        if g["state"] == "unused":
            # what can go down in C-Data: the free licences, at most what C-Data sold (others may come from another source)
            n = min(g["free"], g["cdata"])
            hint = reduce_hint([s for s in rows[sku_id] if (s.quantity or 0) > 0], now)
            price = next((s for s in rows[sku_id] if hint and s.account_id == hint["account_id"]), rows[sku_id][0])
            g["saving"] = {"licences": n, "currency": price.currency, "unit_price": float(price.unit_price) if price.unit_price is not None else None,
                           "monthly": float(price.unit_price * n) if price.unit_price is not None else None,
                           "monthly_cost": float(price.unit_cost * n) if price.unit_cost is not None else None, "reduce": hint}
        out["skus"].append(g)
    out["skus"].sort(key=lambda g: (g["state"] == "ok", g["name"] or ""))
    return out


async def _m365(db: AsyncSession, tenant_refs: list) -> tuple[dict, dict]:
    from app.models.m365 import M365Sku, M365Subscription
    msubs: dict = {}
    skus: dict = {}
    if tenant_refs:
        for m in (await db.execute(select(M365Subscription).where(M365Subscription.tenant_ref.in_(tenant_refs)))).scalars():
            msubs.setdefault(m.tenant_ref, []).append(m)
        for k in (await db.execute(select(M365Sku).where(M365Sku.tenant_ref.in_(tenant_refs)))).scalars():
            skus.setdefault(k.tenant_ref, {})[k.sku_id] = k
    return msubs, skus


def _combine(ids: list, msubs: dict, skus: dict) -> tuple[list, dict]:
    """A company may have several Microsoft 365 accounts (owner 2026-10-30): their subscriptions go into one list, and a SKU's
    units are summed over the accounts that have it — the C-Data licences of the customer are compared with all of them."""
    from types import SimpleNamespace
    subs = [m for i in ids for m in msubs.get(i, [])]
    merged: dict = {}
    for i in ids:
        for sku_id, k in skus.get(i, {}).items():
            c = merged.get(sku_id)
            if c is None:
                merged[sku_id] = SimpleNamespace(enabled_units=k.enabled_units or 0, consumed_units=k.consumed_units or 0, sku_id=sku_id)
            else:
                c.enabled_units += k.enabled_units or 0
                c.consumed_units += k.consumed_units or 0
    return subs, merged


async def _active_licences(db: AsyncSession, customer_ids: list) -> dict:
    out: dict = {}
    if customer_ids:
        q = select(CdSubscription).where(CdSubscription.customer_id.in_(customer_ids), CdSubscription.kind == "licence",
                                         CdSubscription.removed_at.is_(None), CdSubscription.state == "Active")
        for s in (await db.execute(q)).scalars():
            out.setdefault(s.customer_id, []).append(s)
    return out


async def for_company(db: AsyncSession, company_id) -> dict:
    from app.models.m365 import M365Tenant
    link = (await db.execute(select(CdLink).where(CdLink.company_id == company_id))).scalars().first()
    # a company may have several accounts: all the real ones are compared with C-Data (docs/m365/README.md § Несколько аккаунтов)
    tenant_ids = [i for (i,) in (await db.execute(select(M365Tenant.id).where(M365Tenant.company_id == company_id, M365Tenant.mode != "demo")
                                                   .order_by(M365Tenant.id))).all()]
    out = {"linked": bool(link), "m365": bool(tenant_ids), "skus": [], "unmatched": [], "ok": True}
    if not link:
        return out
    subs = (await _active_licences(db, [link.account_id])).get(link.account_id, [])
    if not out["m365"]:
        out["unmatched"] = [_sub(s) for s in subs]
        return out
    msubs, skus = await _m365(db, tenant_ids)
    all_subs, all_skus = _combine(tenant_ids, msubs, skus)
    out.update(build(subs, all_subs, all_skus))
    out["ok"] = all(g["state"] == "ok" for g in out["skus"]) and not out["unmatched"]
    return out


async def unused_all(db: AsyncSession) -> dict:
    """bought and not assigned, over every company linked to a C-Data customer with a real Microsoft 365 connection —
    the overview, the alerts (a handful of queries, whatever the number of companies)"""
    from app.models.company import Company
    from app.models.m365 import M365Tenant
    links = (await db.execute(select(CdLink))).scalars().all()
    tenants: dict = {}
    for t in (await db.execute(select(M365Tenant).where(M365Tenant.company_id.in_([ln.company_id for ln in links] or [None]),
                                                          M365Tenant.mode != "demo").order_by(M365Tenant.id))).scalars():
        tenants.setdefault(t.company_id, []).append(t.id)       # every real account of a company
    names = {c.id: c.name for c in (await db.execute(select(Company.id, Company.name).where(Company.id.in_(list(tenants) or [None])))).all()}
    usable = [ln for ln in links if ln.company_id in tenants]
    subs = await _active_licences(db, [ln.account_id for ln in usable])
    msubs, skus = await _m365(db, [i for ids in tenants.values() for i in ids])
    rows = []
    for ln in usable:
        all_subs, all_skus = _combine(tenants[ln.company_id], msubs, skus)
        for g in build(subs.get(ln.account_id, []), all_subs, all_skus)["skus"]:
            if g["state"] == "unused" and g["saving"] and g["saving"]["licences"] > 0:
                rows.append({"company_id": str(ln.company_id), "company": names.get(ln.company_id), "customer_id": ln.account_id, "sku_id": g["sku_id"],
                             "name": g["name"] or g["part_number"], "free": g["free"], "in_tenant": g["in_tenant"], "assigned": g["assigned"],
                             "cdata": g["cdata"], "other_sources": g["other_sources"], **{k: g["saving"][k] for k in ("licences", "currency", "unit_price", "monthly", "monthly_cost", "reduce")}})
    rows.sort(key=lambda r: -(r["monthly"] or 0))
    return {"companies": len(usable), "linked": len(links), "rows": rows, "licences": sum(r["licences"] for r in rows),
            "monthly": sum(r["monthly"] or 0 for r in rows), "currency": next((r["currency"] for r in rows if r["currency"]), "USD")}


def _sub(s: CdSubscription) -> dict:
    return {"account_id": s.account_id, "name": s.display_name, "quantity": s.quantity, "billing_type": s.billing_type,
            "contract_end": s.contract_end.isoformat() if s.contract_end else None,
            "unit_price": float(s.unit_price) if s.unit_price is not None else None, "currency": s.currency}
