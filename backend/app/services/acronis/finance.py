"""
Acronis finance (docs/acronis/FINANCE.md, owner 2026-11-13): what every customer / partner of ours costs us in Acronis and
what they pay us — read-only towards Acronis, computed only from the local copy and uploaded files.

Prices (versions in acr_price_lists, current values in acr_price_items):
  cost  Acronis's price list (Excel: «SKU», «Commitment N» columns; an optional row under the header with each tier's
        monthly threshold). We pay the price of the tier in the settings (C7 now).
  sale  our price per SKU, one for every customer and partner, in USD without VAT — the «Unit cost» of Acronis's Billing
        report («expenses-report») or typed on «SKU ועלויות». A new sale list carries the earlier prices forward, so a SKU
        the file does not mention keeps its price.
  A month is priced by the version with the latest effective month ≤ it (the earliest version before the first one).

Quantities of a month per top-level tenant (our direct customers and partners — a partner's customers are not shown,
the partner's row is their sum, as Acronis bills it):
  report   the usage reports fetched from Acronis (billing.synced_cond) — «Production usage» of the period = what Acronis
           bills since 09.2026 (the highest daily production value, docs: «New Partner Billing Model 2026»)
  invoice  the distributor invoice lines of the month (acr_invoice_lines), when there is no report
  api      the current month without a report: the highest daily API value so far of each customer (a minimum for the month)
The actual cost is the invoice of the month when one is uploaded; otherwise the quantities × the tier price.

To the cent (checked against the invoices of 08.2026 and 10.2026 and the Billing report of 10.2026, owner 2026-11-14):
  cost     Acronis invoices every END customer apart — a partner's customers each get their own lines — and every line is
           round(quantity to 2 places × price, 2). So a partner's cost is the sum of its customers' lines (`_Top.leaves`),
           not its own row × price (that differs by cents).
  revenue  Acronis's Billing report charges a partner as ONE row: round(the partner's own quantity × our price, 2) per SKU;
           a customer's total there is round(the sum of the unrounded lines, 2); the report's total is the sum of its
           «Summary» lines, one per SKU: round(the SKU's whole quantity × price, 2) (so a total may differ by a cent from the
           sum of the lines shown — as in Acronis's report).
`_reconcile` lists every line where the report and the invoice differ (a customer Acronis did not invoice, a quantity, a price).
"""
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import (AcrCompanyLink, AcrDevice, AcrFinanceSettings, AcrInvoiceLine, AcrPriceItem, AcrPriceList, AcrSku,
                                AcrTenant, AcrUsageHistory, AcronisSettings)

GB = 1024 ** 3
SKU_RE = re.compile(r"^[A-Z0-9]{5,20}$")
TIER_RE = re.compile(r"^commitment\s*(\d+)\b", re.I)
SALE_PRICE_HEADERS = ("unit cost", "sale price", "price for customer", "מחיר ללקוח", "מחיר מכירה")
NAME_HEADERS = ("sku name", "product", "description", "name", "שם", "תיאור")
DEFAULTS = {"tier": None, "no_backup_days": 7}

# Per workload ↔ Per gigabyte (the backup service; docs/acronis/FINANCE.md): the workloads are paid in the WL model only, the cloud
# storage (Class 2) in both at a different price, the local storage only in the GB model
WORKLOAD_SKUS = {"Servers protected": "SPEAMSENS", "VMs protected": "SPFAMSENS", "Workstations protected": "SPGAMSENS",
                 "NAS protected": "SPD5MSENS", "Mobile devices protected": "SRBAMSENS", "Hosting servers protected": "SQ7AMSENS"}
STORAGE_WL_GB = {"G1": ("SPDAMSENS", "SPBAMSENS"), "G2": ("SPD2MSENS", "SPB2MSENS"), "azure": ("SQ1AMSENS", "SQ2AMSENS")}
STORAGE_GROUP = {"SPDAMSENS": "G1", "SPBAMSENS": "G1", "SPSAMSENS": "G1", "SPD2MSENS": "G2", "SPB2MSENS": "G2", "SPS2MSENS": "G2",
                 "SQ1AMSENS": "azure", "SQ2AMSENS": "azure"}
LOCAL_GB_SKU = "SP4BMSENS"
MODEL_EDITIONS = {"Per workload": "WL", "Per gigabyte": "GB"}
# a device's licence → its SKU (per-workload backup and the BDR bundles), for «licensed but no backup»
LICENSE_SKU = {"pw_base_workstations": "SPGAMSENS", "pw_base_vms": "SPFAMSENS", "pw_base_servers": "SPEAMSENS",
               "bndl_bdr_vms": "SBDBMSENS", "bndl_bdr_workstations": "SBDCMSENS"}
LICENSE_LABEL = {"pw_base_workstations": "תחנת עבודה", "pw_base_vms": "מכונה וירטואלית", "pw_base_servers": "שרת",
                 "bndl_bdr_vms": "BDR — מכונה וירטואלית", "bndl_bdr_workstations": "BDR — תחנת עבודה"}
COUNT_METRICS = ("Servers protected", "VMs protected", "Workstations protected", "Microsoft 365 Seats protected",
                 "Email and Collaboration Security mailboxes protected", "File Sync & Share users", "Users")


class FinanceFileError(ValueError):
    """The uploaded file is not the expected price list (Hebrew text)."""


def _txt(v) -> str:
    return str(v).replace("\xa0", " ").strip() if v is not None else ""


def _num(v) -> Optional[float]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_bounds(month: str) -> tuple[date, date]:
    try:
        y, m = (int(x) for x in month.split("-")[:2])
        start = date(y, m, 1)
    except (ValueError, TypeError):
        raise ValueError("חודש לא תקין (YYYY-MM)")
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def month_of_filename(name: str) -> Optional[date]:
    """«expenses-report-2026-11-13.xlsx» → 2026-11-01; «1292662_Acronis_10-2026.xlsx» → 2026-10-01."""
    for rx, order in ((r"(20\d\d)[-_.](\d{1,2})(?!\d)", "ym"), (r"(?<!\d)(\d{1,2})[-_.](20\d\d)(?!\d)", "my")):
        for m in re.finditer(rx, name or ""):
            a, b = int(m.group(1)), int(m.group(2))
            y, mo = (a, b) if order == "ym" else (b, a)
            if 1 <= mo <= 12:
                return date(y, mo, 1)
    return None


def classify(name: str) -> tuple[str, str]:
    """(category, model) of an Acronis price-list line: «Backup - WL - Server - …» → («Backup», «WL»)."""
    n = (name or "").strip()
    low = n.lower()
    parts = [p.strip() for p in n.split(" - ") if p.strip()]
    if low.startswith("solution-based"):
        return (parts[1] if len(parts) > 1 else "Solution-based"), "solution"
    if low.startswith(("bdr ", "ultimate protection", "security + rmm")):
        return (parts[0] if parts else n), "bundle"
    model = "WL" if (" - wl - " in f" {low} " or " wl " in f" {low} " or "per workload" in low) else \
        "GB" if (" - gb - " in f" {low} " or "gb/wl" in low or "per gb" in low or "per gigabyte" in low) else "other"
    return (parts[0] if parts else n)[:120], model


# ---------- files ----------

def _sheets(data: bytes):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise FinanceFileError("לא ניתן לקרוא את הקובץ כ-Excel")
    for ws in wb.worksheets:
        yield ws.title, [list(r) for r in ws.iter_rows(values_only=True)]


def _header(rows: list, want) -> Optional[int]:
    for i, r in enumerate(rows[:15]):
        cells = [_txt(c).lower() for c in r]
        if "sku" in cells and want(cells):
            return i
    return None


def parse_cost_list(data: bytes) -> dict:
    """Acronis's price list: {tiers: [{key: C7, label, threshold}], items: {sku: {name, dc_group, prices: {C7: …}}}}."""
    for _title, rows in _sheets(data):
        h = _header(rows, lambda cells: any(TIER_RE.match(c) for c in cells))
        if h is None:
            continue
        cells = [_txt(c).lower() for c in rows[h]]
        i_sku = cells.index("sku")
        i_name = next((cells.index(n) for n in NAME_HEADERS if n in cells), None)
        i_dc = next((cells.index(n) for n in ("dc group", "dc") if n in cells), None)
        tiers = {}
        for i, c in enumerate(cells):
            m = TIER_RE.match(c)
            if m:
                tiers[i] = {"key": f"C{m.group(1)}", "label": _txt(rows[h][i]), "threshold": None, "n": int(m.group(1))}
        items: dict = {}
        for r in rows[h + 1:]:
            sku = _txt(r[i_sku] if i_sku < len(r) else None).upper()
            if not sku:
                if not items:           # the row of thresholds right under the header (10000 / 15000)
                    for i, t in tiers.items():
                        v = _num(r[i]) if i < len(r) else None
                        if v is not None and t["threshold"] is None:
                            t["threshold"] = v
                continue
            if not SKU_RE.match(sku):
                continue
            prices = {t["key"]: v for i, t in tiers.items() if i < len(r) and (v := _num(r[i])) is not None}
            if not prices:
                continue
            name = _txt(r[i_name]) if i_name is not None and i_name < len(r) else ""
            items[sku] = {"name": re.sub(r"\s+", " ", name)[:300] or sku, "dc_group": _txt(r[i_dc])[:20] if i_dc is not None and i_dc < len(r) else None,
                          "prices": prices}
        if items:
            tier_list = sorted(tiers.values(), key=lambda t: t["n"])
            return {"tiers": [{"key": t["key"], "label": t["label"], "threshold": t["threshold"]} for t in tier_list], "items": items}
    raise FinanceFileError("זה לא מחירון של Acronis — חסרות העמודות «SKU» ו-«Commitment …»")


def parse_sale_list(data: bytes) -> dict:
    """Our prices: Acronis's Billing report (sheets «Summary» / «Customers»: SKU, Unit cost) or any sheet with «SKU» and a
    price column («Unit cost» / «Sale price» / «מחיר ללקוח»). {sku: {name, price}}; the first sheet that names a SKU wins."""
    items: dict = {}
    conflicts = 0
    cost_list = False
    for _title, rows in _sheets(data):
        if _header(rows, lambda cells: any(TIER_RE.match(c) for c in cells)) is not None:
            cost_list = True
            continue
        h = _header(rows, lambda cells: any(n in cells for n in SALE_PRICE_HEADERS))
        if h is None:
            continue
        cells = [_txt(c).lower() for c in rows[h]]
        i_sku = cells.index("sku")
        i_price = next(cells.index(n) for n in SALE_PRICE_HEADERS if n in cells)
        i_name = next((cells.index(n) for n in NAME_HEADERS if n in cells), None)
        seen_here: dict = {}
        for r in rows[h + 1:]:
            sku = _txt(r[i_sku] if i_sku < len(r) else None).upper()
            price = _num(r[i_price]) if i_price < len(r) else None
            if not SKU_RE.match(sku) or price is None:
                continue
            if sku in items and sku not in seen_here:
                if abs(items[sku]["price"] - price) > 1e-9:
                    conflicts += 1
                continue
            seen_here[sku] = True
            name = _txt(r[i_name]) if i_name is not None and i_name < len(r) else ""
            items.setdefault(sku, {"name": re.sub(r"\s+", " ", name)[:300] or sku, "price": price})
    if not items:
        if cost_list:
            raise FinanceFileError("זה מחירון העלות של Acronis — העלו אותו ב«טעינת מחירון Acronis»")
        raise FinanceFileError("לא נמצאו מחירים בקובץ — צריך עמודות «SKU» ו-«Unit cost» (דוח Billing של Acronis)")
    return {"items": items, "conflicts": conflicts}


# ---------- settings / versions ----------

async def get_settings(db: AsyncSession) -> dict:
    row = await db.get(AcrFinanceSettings, 1)
    s = {**DEFAULTS, **((row.settings if row else None) or {})}
    if not s.get("tier"):
        latest = await _latest_version(db, "cost", None)
        tiers = (latest.tiers if latest else None) or []
        s["tier"] = "C7" if any(t["key"] == "C7" for t in tiers) else (tiers[0]["key"] if tiers else None)
    try:
        s["no_backup_days"] = max(1, min(365, int(s.get("no_backup_days") or 7)))
    except (TypeError, ValueError):
        s["no_backup_days"] = 7
    return s


async def save_settings(db: AsyncSession, values: dict, user: str) -> dict:
    row = await db.get(AcrFinanceSettings, 1)
    if row is None:
        row = AcrFinanceSettings(id=1, settings={})
        db.add(row)
    row.settings = {**(row.settings or {}), **{k: v for k, v in values.items() if k in DEFAULTS and v is not None}}
    row.updated_by = user
    await db.commit()
    return await get_settings(db)


async def _latest_version(db: AsyncSession, kind: str, month: Optional[date]) -> Optional[AcrPriceList]:
    q = select(AcrPriceList).where(AcrPriceList.kind == kind)
    if month is not None:
        found = (await db.execute(q.where(AcrPriceList.effective_month <= month).order_by(AcrPriceList.effective_month.desc()).limit(1))).scalars().first()
        if found:
            return found
        return (await db.execute(q.order_by(AcrPriceList.effective_month).limit(1))).scalars().first()
    return (await db.execute(q.order_by(AcrPriceList.effective_month.desc()).limit(1))).scalars().first()


def invoice_in(data: bytes) -> Optional[dict]:
    """Acronis's price-list file carries the month's invoice on its first sheet (1292662_Acronis_10-2026.xlsx): what it holds, or None."""
    from app.services.acronis import billing
    try:
        lines = billing.parse_invoice(data)
    except billing.BillingFileError:
        return None
    day = max((l["invoice_date"] for l in lines if l["invoice_date"]), default=None)
    return {"rows": len(lines), "date": day.isoformat() if day else None, "total": round(sum(l["total"] for l in lines), 2)}


async def preview(db: AsyncSession, kind: str, filename: str, data: bytes, month: Optional[date]) -> dict:
    """What an upload would change (nothing saved)."""
    parsed = parse_cost_list(data) if kind == "cost" else parse_sale_list(data)
    month = month_start(month or month_of_filename(filename) or datetime.now(timezone.utc).date())
    items = {i.sku: i for i in (await db.execute(select(AcrPriceItem))).scalars().all()}
    new, changed, missing = [], [], []
    same = 0
    for sku, it in parsed["items"].items():
        cur = items.get(sku)
        if kind == "cost":
            if cur is None or not cur.prices:
                new.append({"sku": sku, "name": it["name"], "prices": it["prices"]})
            elif any(abs((cur.prices or {}).get(k, -1) - v) > 1e-9 for k, v in it["prices"].items()):
                changed.append({"sku": sku, "name": it["name"], "old": cur.prices, "new": it["prices"]})
            else:
                same += 1
        else:
            if cur is None or cur.sale_price is None:
                new.append({"sku": sku, "name": it["name"], "price": it["price"]})
            elif abs(cur.sale_price - it["price"]) > 1e-9:
                changed.append({"sku": sku, "name": it["name"], "old": cur.sale_price, "new": it["price"]})
            else:
                same += 1
    if kind == "cost":
        missing = [{"sku": s, "name": i.name} for s, i in sorted(items.items()) if i.in_cost_list and s not in parsed["items"]]
    existing = (await db.execute(select(AcrPriceList).where(AcrPriceList.kind == kind, AcrPriceList.effective_month == month))).scalars().first()
    latest = await _latest_version(db, kind, None)
    return {"kind": kind, "month": month.isoformat()[:7], "rows": len(parsed["items"]), "tiers": parsed.get("tiers") or [],
            "new": new, "changed": changed, "missing": missing, "unchanged": same, "conflicts": parsed.get("conflicts", 0),
            "invoice": invoice_in(data) if kind == "cost" else None,
            "replaces": existing is not None, "current": latest is None or month >= latest.effective_month}


async def apply(db: AsyncSession, kind: str, filename: str, data: bytes, month: Optional[date], user: str) -> dict:
    parsed = parse_cost_list(data) if kind == "cost" else parse_sale_list(data)
    month = month_start(month or month_of_filename(filename) or datetime.now(timezone.utc).date())
    if kind == "sale":       # carry the earlier prices forward: a SKU the file does not name keeps its price
        prev = await _latest_version(db, "sale", month)
        base = dict(prev.items) if prev and prev.effective_month <= month else {}
        items = {**base, **parsed["items"]}
    else:
        items = parsed["items"]
    await db.execute(delete(AcrPriceList).where(AcrPriceList.kind == kind, AcrPriceList.effective_month == month))
    db.add(AcrPriceList(kind=kind, effective_month=month, filename=(filename or "")[:255] or None, tiers=parsed.get("tiers") or [],
                        items=items, rows=len(parsed["items"]), uploaded_by=user))
    await db.flush()
    await rebuild_current(db, kind)
    await db.commit()
    inv = invoice_in(data) if kind == "cost" else None
    if inv:          # the invoice sheet of the same file: the month's actual cost (and the check of our estimate against it)
        from app.services.acronis import billing
        await billing.import_invoice(db, filename or "invoice.xlsx", data, user)
    return {"kind": kind, "month": month.isoformat()[:7], "rows": len(parsed["items"]), "invoice": inv}


async def rebuild_current(db: AsyncSession, kind: str) -> None:
    """acr_price_items from the newest version of `kind` (a version for an earlier month only prices that month)."""
    latest = await _latest_version(db, kind, None)
    items = {i.sku: i for i in (await db.execute(select(AcrPriceItem))).scalars().all()}
    src = (latest.items if latest else None) or {}
    if kind == "cost":
        for it in items.values():
            it.in_cost_list = it.sku in src
    else:
        for it in items.values():
            if it.sku not in src:
                it.sale_price, it.sale_source = None, None
    for sku, v in src.items():
        it = items.get(sku)
        if it is None:
            it = AcrPriceItem(sku=sku, prices={}, in_cost_list=False)
            db.add(it)
            items[sku] = it
        if kind == "cost":
            cat, model = classify(v.get("name") or sku)
            it.name, it.dc_group, it.category, it.model = v.get("name") or it.name, v.get("dc_group"), cat, model
            it.prices, it.in_cost_list = v.get("prices") or {}, True
        else:
            if not it.name:
                it.name = v.get("name")
                it.category, it.model = classify(it.name or sku)
            if it.sale_price != v.get("price") or it.sale_source is None:
                it.sale_source = v.get("source") or "file"
            it.sale_price = v.get("price")


async def set_sale_price(db: AsyncSession, sku: str, price: Optional[float], user: str) -> None:
    """A price typed on «SKU ועלויות»: written into the newest sale version (so it prices the months from it on) and the current item."""
    sku = sku.strip().upper()
    if not SKU_RE.match(sku):
        raise FinanceFileError("קוד SKU לא תקין")
    latest = await _latest_version(db, "sale", None)
    if latest is None:
        latest = AcrPriceList(kind="sale", effective_month=month_start(datetime.now(timezone.utc).date()), filename=None, tiers=[], items={},
                              rows=0, uploaded_by=user)
        db.add(latest)
    items = dict(latest.items or {})
    if price is None:
        items.pop(sku, None)
    else:
        name = items.get(sku, {}).get("name")
        if not name:
            it = await db.get(AcrPriceItem, sku)
            sk = await db.get(AcrSku, sku)
            name = (it.name if it else None) or (sk.description if sk else None) or sku
        items[sku] = {"name": name, "price": round(float(price), 6), "source": "manual", "by": user}
    latest.items = items
    await db.flush()
    await rebuild_current(db, "sale")
    it = await db.get(AcrPriceItem, sku)
    if it is not None and price is not None:
        it.sale_source, it.sale_updated_by = "manual", user
    await db.commit()


async def delete_version(db: AsyncSession, vid: int) -> Optional[str]:
    v = await db.get(AcrPriceList, vid)
    if not v:
        return None
    kind = v.kind
    await db.delete(v)
    await db.flush()
    await rebuild_current(db, kind)
    await db.commit()
    return kind


async def price_table(db: AsyncSession) -> dict:
    """«SKU ועלויות» for who may see finance: every SKU we know (price list, invoices, usage reports) with its prices."""
    s = await get_settings(db)
    latest = await _latest_version(db, "cost", None)
    tiers = (latest.tiers if latest else None) or []
    items = {i.sku: i for i in (await db.execute(select(AcrPriceItem))).scalars().all()}
    skus = {k.sku: k for k in (await db.execute(select(AcrSku))).scalars().all()}
    used = set((await db.execute(select(AcrUsageHistory.sku).where(AcrUsageHistory.sku.isnot(None)).distinct())).scalars().all())
    rows = []
    for sku in sorted(set(items) | set(skus)):
        it, k = items.get(sku), skus.get(sku)
        prices = (it.prices if it else None) or {}
        cost = prices.get(s["tier"]) if s["tier"] else None
        if cost is None and k is not None:
            cost = k.price
        sale = it.sale_price if it else None
        name = (it.name if it and it.name else None) or (k.description if k else sku)
        cat, model = (it.category, it.model) if it and it.category else classify(name)
        rows.append({"sku": sku, "name": name, "category": cat, "model": model, "dc_group": it.dc_group if it else None,
                     "prices": prices, "cost": cost, "sale_price": sale, "sale_source": it.sale_source if it else None,
                     "margin": round((sale - cost) / sale * 100, 1) if sale and cost is not None else None,
                     "in_cost_list": bool(it and it.in_cost_list), "invoice_price": k.price if k else None,
                     "unit_type": k.unit_type if k else None, "dc": k.dc if k else None,
                     "last_invoice": k.last_invoice.isoformat() if k and k.last_invoice else None, "note": k.note if k else None,
                     "in_use": sku in used or bool(k and k.lines)})
    # what we use and pay for first, then the rest of the price list, then SKUs Acronis does not bill (its «C…» items)
    rows.sort(key=lambda r: (not r["in_use"] or r["cost"] is None, not r["in_cost_list"], r["sku"]))
    versions = (await db.execute(select(AcrPriceList).order_by(AcrPriceList.kind, AcrPriceList.effective_month.desc()))).scalars().all()
    return {"tier": s["tier"], "tiers": tiers, "settings": s, "rows": rows,
            "versions": [{"id": v.id, "kind": v.kind, "month": v.effective_month.isoformat()[:7], "filename": v.filename, "rows": v.rows,
                          "uploaded_by": v.uploaded_by, "uploaded_at": v.uploaded_at.isoformat() if v.uploaded_at else None} for v in versions]}


# ---------- pricing of a month ----------

async def pricing_for(db: AsyncSession, month: date) -> dict:
    s = await get_settings(db)
    cur = {i.sku: i for i in (await db.execute(select(AcrPriceItem))).scalars().all()}
    cv = await _latest_version(db, "cost", month)
    sv = await _latest_version(db, "sale", month)
    tiers = (cv.tiers if cv else None) or []
    by_tier: dict = defaultdict(dict)
    for sku, v in ((cv.items if cv else None) or {}).items():
        for k, p in (v.get("prices") or {}).items():
            by_tier[k][sku] = p
    for sku, it in cur.items():            # SKUs the version does not have: the current prices
        for k, p in (it.prices or {}).items():
            by_tier[k].setdefault(sku, p)
    sale = {sku: v.get("price") for sku, v in ((sv.items if sv else None) or {}).items() if v.get("price") is not None}
    for sku, it in cur.items():
        if it.sale_price is not None:
            sale.setdefault(sku, it.sale_price)
    names = {sku: it.name for sku, it in cur.items() if it.name}
    for sku, d in (await db.execute(select(AcrSku.sku, AcrSku.description))).all():
        names.setdefault(sku, d)
    known = set(cur) | {sku for sku, in (await db.execute(select(AcrSku.sku).where(AcrSku.lines > 0))).all()}
    invoice_price = dict((await db.execute(select(AcrSku.sku, AcrSku.price).where(AcrSku.price.isnot(None)))).all())
    tier = s["tier"]
    cost = dict(by_tier.get(tier) or {}) if tier else {}
    for sku, p in invoice_price.items():          # no price list yet: what the last invoice charged
        cost.setdefault(sku, p)
    return {"tier": tier, "tiers": tiers, "by_tier": dict(by_tier), "cost": cost, "sale": sale, "names": names, "known": known,
            "cost_list": {"month": cv.effective_month.isoformat()[:7], "filename": cv.filename} if cv else None,
            "sale_list": {"month": sv.effective_month.isoformat()[:7], "filename": sv.filename} if sv else None,
            "settings": s}


# ---------- quantities ----------

def path_parts(path: str) -> tuple[list, bool]:
    """(segments below our account, has_root): API / relinked paths are «Root / Partner / Customer», a CSV that was not relinked «/Partner/Customer»."""
    p = (path or "").strip()
    if p.startswith("/"):
        return [x.strip() for x in p.strip("/").split("/") if x.strip()], False
    parts = [x.strip() for x in p.split(" / ") if x.strip()]
    return parts[1:], True


def top_of(path: str) -> Optional[str]:
    parts, _ = path_parts(path)
    return parts[0] if parts else None


def _val(r) -> float:
    v = r.production if r.production is not None else r.value
    return (v or 0.0) / GB if r.unit == "bytes" else (v or 0.0)


async def _report_rows(db: AsyncSession, start: date, end: date) -> list:
    from app.services.acronis.billing import synced_cond
    cond = await synced_cond(db)
    rows = (await db.execute(select(AcrUsageHistory).where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond)
                             .order_by(AcrUsageHistory.day, AcrUsageHistory.id))).scalars().all()
    # the last report of the month per tenant / metric / edition (a month-end report beats a partial one)
    return list({(r.tenant_path, r.metric, r.edition): r for r in rows}.values())


async def _api_rows(db: AsyncSession, start: date, end: date) -> list:
    """Month so far from the API snapshots: per tenant / metric / edition the highest day (Acronis bills the peak)."""
    rows = (await db.execute(select(AcrUsageHistory).where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end,
                                                           AcrUsageHistory.source == "api"))).scalars().all()
    best: dict = {}
    for r in rows:
        k = (r.tenant_path, r.metric, r.edition)
        if k not in best or (r.value or 0) > (best[k].value or 0):
            best[k] = r
    return list(best.values())


async def _sku_map(db: AsyncSession) -> dict:
    """(metric, edition) → SKU, learned from the reports that show SKUs (the API rows have none)."""
    out: dict = {}
    for m, e, s in (await db.execute(select(AcrUsageHistory.metric, AcrUsageHistory.edition, AcrUsageHistory.sku)
                                     .where(AcrUsageHistory.sku.isnot(None)).distinct())).all():
        out[(m, e)] = s
    return out


def _lookup_sku(skus: dict, metric: str, edition: str) -> Optional[str]:
    if (metric, edition) in skus:
        return skus[(metric, edition)]
    for (m, e), s in skus.items():          # «Microsoft 365 Seats protected» → «… (Acronis Storage G1)»
        if e == edition and m.startswith(metric + " ("):
            return s
    return None


class _Top:
    def __init__(self, name: str):
        self.name = name
        self.uuid: Optional[str] = None
        self.kind: Optional[str] = None
        self.path: Optional[str] = None
        self.qty: dict = defaultdict(float)             # sku → quantity
        self.metrics: list = []                          # (metric, edition, storage_type, sku, value)
        self.invoice: Optional[float] = None
        self.invoice_qty: dict = defaultdict(float)
        # end customers (what Acronis invoices): «» for a direct customer itself, «Customer» / «Partner / Customer» below a partner
        self.leaves: dict = defaultdict(lambda: defaultdict(float))     # leaf → sku → quantity
        self.inv_lines: list = []                                        # (leaf, sku, quantity, price, total)


async def _collect(db: AsyncSession, start: date, end: date, source: Optional[str] = None) -> tuple[dict, str, dict]:
    """Per top-level tenant: quantities per SKU, metrics, the invoice. Returns (tops, source used, which sources exist)."""
    tops: dict = {}

    def top(name: str) -> _Top:
        key = name.strip().lower()
        if key not in tops:
            tops[key] = _Top(name.strip())
        return tops[key]

    rep = await _report_rows(db, start, end) if source in (None, "report") else []
    have = {"report": bool(rep)}
    inv_lines = (await db.execute(select(AcrInvoiceLine).where(
        func.coalesce(AcrInvoiceLine.start, AcrInvoiceLine.invoice_date) >= start,
        func.coalesce(AcrInvoiceLine.start, AcrInvoiceLine.invoice_date) <= end))).scalars().all()
    have["invoice"] = bool(inv_lines)
    used = "report" if rep else None
    rows = rep
    if not rep and source in (None, "api"):
        today = datetime.now(timezone.utc).date()
        if start <= today <= end + timedelta(days=1) or source == "api":
            rows = await _api_rows(db, start, end)
            if rows:
                used = "api"
    have["api"] = used == "api"
    skus = await _sku_map(db) if used == "api" else {}
    for r in rows:
        if r.tenant_kind not in ("partner", "customer", "folder", "unit"):
            continue
        parts, _ = path_parts(r.tenant_path)
        if not parts:
            continue
        t = top(parts[0])
        is_top = len(parts) == 1
        if is_top:
            t.uuid, t.kind, t.path = r.tenant_uuid or t.uuid, r.tenant_kind, r.tenant_path
        leaf = " / ".join(parts[1:])
        if used == "report":
            v, sku = _val(r), r.sku
            if r.tenant_kind == "customer" and sku and v:
                t.leaves[leaf][sku] += v
            if not is_top:           # the top row of a partner already holds the sum of its customers' peaks
                continue
        else:
            # API: a partner's own row is not the bill — add up its customers (each one's peak); a direct customer is itself
            if r.tenant_kind != "customer":
                continue
            v, sku = ((r.value or 0.0) / GB if r.unit == "bytes" else (r.value or 0.0)), _lookup_sku(skus, r.metric, r.edition)
            if sku and v:
                t.leaves[leaf][sku] += v
        t.metrics.append((r.metric, r.edition or "", r.storage_type, sku, v))
        if sku and v:
            t.qty[sku] += v
    for l in inv_lines:
        segs = [x.strip() for x in (l.customer or "").split("/") if x.strip()]
        if not segs:
            continue
        t = top(segs[0])
        t.invoice = (t.invoice or 0.0) + (l.total or 0.0)
        if l.sku:
            t.invoice_qty[l.sku] += (l.quantity or 0.0)
            t.inv_lines.append((" / ".join(segs[1:]), l.sku, l.quantity or 0.0, l.price, l.total or 0.0))
    if used is None and inv_lines:
        used = "invoice"
    for t in tops.values():
        if not t.qty and t.invoice_qty:
            t.qty = t.invoice_qty
    # names / kinds / uuids of tenants seen only on an invoice
    if any(t.uuid is None for t in tops.values()):
        roots = {(n or "").strip().lower() for n in (await db.execute(select(AcronisSettings.tenant_name))).scalars().all() if n}
        for at in (await db.execute(select(AcrTenant).where(AcrTenant.kind.in_(("partner", "customer"))))).scalars().all():
            parts, _ = path_parts(at.path or "")
            if len(parts) == 1 and parts[0].lower() in tops and tops[parts[0].lower()].uuid is None:
                t = tops[parts[0].lower()]
                t.uuid, t.kind, t.path = at.uuid, at.kind, at.path
        for k in [k for k in tops if k in roots]:
            tops.pop(k)
    return tops, used or "none", have


def money(qty: float, price: Optional[float]) -> Optional[float]:
    """One line as Acronis writes it: the quantity to 2 places × the price, to the cent."""
    return round(round(qty, 2) * price, 2) if price is not None else None


def leaf_cost(t: _Top, sku: str, price: Optional[float]) -> Optional[float]:
    """What Acronis invoices for a SKU of a top-level tenant: a line per end customer, each rounded (a partner without customer
    rows — its own quantity)."""
    if price is None:
        return None
    parts = [q for leaf in t.leaves.values() for s, q in leaf.items() if s == sku]
    return round(sum(money(q, price) for q in parts), 2) if parts else money(t.qty.get(sku, 0.0), price)


def _lines(t: _Top, pr: dict) -> list:
    """A line per SKU. A SKU that no price list and no invoice knows (Acronis's own «C…» items: DR cloud servers, M365 shared seats,
    Teams …) is not billed by Acronis — `billed` False, cost 0, and it is not a missing price.
    `cost` is the invoice's amount of the SKU when the tenant is on the month's invoice, else `cost_estimate` (the price list)."""
    out = []
    inv: dict = defaultdict(float)
    inv_q: dict = defaultdict(float)
    for _leaf, sku, q, _p, total in t.inv_lines:
        inv[sku] += total
        inv_q[sku] += q
    invoiced = t.invoice is not None
    qtys = dict(t.qty)
    for sku in inv:                       # on the invoice but not in the report
        qtys.setdefault(sku, inv_q[sku])
    for sku, q in sorted(qtys.items(), key=lambda x: -(x[1] * (pr["cost"].get(x[0]) or 0))):
        c, s = pr["cost"].get(sku), pr["sale"].get(sku)
        billed = c is not None or sku in pr["known"]
        if not billed:
            c, s = 0.0, (s if s is not None else 0.0)
        est = leaf_cost(t, sku, c) if sku in t.qty else money(q, c)
        cost = round(inv.get(sku, 0.0), 2) if invoiced else est
        rev = money(q, s)
        out.append({"sku": sku, "name": pr["names"].get(sku) or sku, "qty": round(q, 2),
                    "cost_price": c, "cost": cost, "cost_estimate": est, "cost_invoice": round(inv[sku], 2) if sku in inv else (0.0 if invoiced else None),
                    "sale_price": s, "revenue": rev,
                    "profit": round(rev - cost, 2) if cost is not None and rev is not None else None,
                    "priced": c is not None, "billed": billed, "only_invoice": sku not in t.qty})
    return out


def _reconcile(t: _Top, pr: dict) -> Optional[dict]:
    """The report against the month's invoice, line by line (end customer × SKU): what Acronis did not invoice, invoiced without a
    report line, or invoiced with another quantity / price. None when the tenant is not on an invoice."""
    if t.invoice is None:
        return None
    rep: dict = {}
    for leaf, skus in t.leaves.items():
        for sku, q in skus.items():
            if pr["cost"].get(sku) is not None and round(q, 2):
                rep[(leaf.lower(), sku)] = (leaf, round(q, 2))
    if not t.leaves:
        for sku, q in t.qty.items():
            if pr["cost"].get(sku) is not None and round(q, 2):
                rep[("", sku)] = ("", round(q, 2))
    inv: dict = {}
    for leaf, sku, q, p, total in t.inv_lines:
        e = inv.setdefault((leaf.lower(), sku), {"leaf": leaf, "qty": 0.0, "total": 0.0, "price": p})
        e["qty"] += q
        e["total"] += total
    lines, est = [], 0.0
    for key in sorted(set(rep) | set(inv)):
        sku = key[1]
        c = pr["cost"].get(sku)
        a, b = rep.get(key), inv.get(key)
        mine = money(a[1], c) if a else 0.0
        est += mine or 0.0
        theirs = round(b["total"], 2) if b else 0.0
        kind = "only_report" if b is None else "only_invoice" if a is None else \
            "qty" if abs(a[1] - round(b["qty"], 2)) > 0.004 else "price" if abs(mine - theirs) > 0.004 else None
        if kind:
            lines.append({"customer": (a[0] if a else b["leaf"]) or t.name, "sku": sku, "name": pr["names"].get(sku) or sku, "kind": kind,
                          "report_qty": a[1] if a else None, "invoice_qty": round(b["qty"], 2) if b else None,
                          "price": c, "invoice_price": b["price"] if b else None,
                          "report_cost": mine if a else None, "invoice_cost": theirs if b else None, "diff": round(theirs - (mine or 0.0), 2)})
    return {"estimate": round(est, 2), "invoice": round(t.invoice, 2), "diff": round(t.invoice - est, 2), "lines": lines}


def _end_customers(t: _Top, pr: dict) -> list:
    """A partner's end customers with what Acronis invoices for each (the price list; the partner pays us as one row)."""
    out = []
    for leaf, skus in t.leaves.items():
        if not leaf:
            continue
        lines = [{"sku": s, "name": pr["names"].get(s) or s, "qty": round(q, 2), "price": pr["cost"].get(s), "cost": money(q, pr["cost"].get(s))}
                 for s, q in sorted(skus.items()) if round(q, 2)]
        out.append({"name": leaf, "cost": round(sum(l["cost"] or 0 for l in lines), 2), "lines": lines})
    return sorted(out, key=lambda c: -c["cost"])


def _metric_sum(t: _Top, pred) -> float:
    return sum(v for (m, e, st, sku, v) in t.metrics if pred(m, e))


def _usage(t: _Top) -> dict:
    counts = {m: round(_metric_sum(t, lambda mm, e, m=m: mm == m), 2) for m in COUNT_METRICS}
    counts = {k: v for k, v in counts.items() if v}
    workloads = sum(counts.get(m, 0) for m in ("Servers protected", "VMs protected", "Workstations protected"))
    cloud = _metric_sum(t, lambda m, e: m.startswith("Cloud Storage (") and m.endswith(") used - Total"))
    class2 = _metric_sum(t, lambda m, e: m.startswith("Cloud Storage (") and m.endswith(") used - Class 2"))
    local = _metric_sum(t, lambda m, e: m == "Local Storage used total")
    return {"counts": counts, "workloads": round(workloads, 2), "cloud_gb": round(cloud, 2), "class2_gb": round(class2, 2),
            "local_gb": round(local, 2)}


def compare_models(t: _Top, pr: dict) -> Optional[dict]:
    """The backup service of a tenant in both models (docs/acronis/FINANCE.md): Per workload = workloads + cloud Class 2 at the WL storage
    price (local storage free); Per gigabyte = cloud Class 2 at the GB price + local storage (workloads free). Solution-based bundles
    and the other services (Email Security, M365 seats, DR, …) cost the same either way and are left out."""
    work: dict = defaultdict(float)
    store: dict = defaultdict(float)          # storage group (G1 / G2 / azure) → Class 2 GB
    editions: set = set()
    local = 0.0
    solution = False
    for (m, e, st, sku, v) in t.metrics:
        if e == "Solution-based":
            solution = solution or bool(v)
            continue
        if m == "Local Storage used total":
            local += v
            continue
        model = MODEL_EDITIONS.get(e)
        if not model:
            continue
        if m in WORKLOAD_SKUS and v:
            work[m] += v
            editions.add(model)
        elif m.startswith("Cloud Storage (") and m.endswith(") used - Class 2") and v:
            g = STORAGE_GROUP.get(sku or "") or ("azure" if (st or "").lower().find("azure") >= 0 else "G1")
            store[g] += v
            editions.add(model)
    if not work and not store:
        return None

    def price_line(label: str, sku: Optional[str], q: float) -> dict:
        c, s = (pr["cost"].get(sku), pr["sale"].get(sku)) if sku else (0.0, 0.0)
        return {"label": label, "sku": sku, "qty": round(q, 2), "cost_price": c, "sale_price": s,
                "cost": round(q * c, 2) if c is not None else None, "revenue": round(q * s, 2) if s is not None else None}

    wl, gb = [], []
    for m, q in sorted(work.items()):
        wl.append(price_line(m, WORKLOAD_SKUS[m], q))
        gb.append({**price_line(m, None, q), "free": True})
    for g, q in sorted(store.items()):
        wl_sku, gb_sku = STORAGE_WL_GB[g]
        label = f"Cloud Storage Class 2 ({'Azure' if g == 'azure' else 'Acronis ' + g})"
        wl.append(price_line(label, wl_sku, q))
        gb.append(price_line(label, gb_sku, q))
    if local:
        wl.append({**price_line("Local Storage", None, local), "free": True})
        gb.append(price_line("Local Storage", LOCAL_GB_SKU, local))

    def total(lines: list) -> dict:
        missing = [l["sku"] for l in lines if l["sku"] and (l["cost"] is None or l["revenue"] is None)]
        cost = round(sum(l["cost"] or 0 for l in lines), 2)
        rev = round(sum(l["revenue"] or 0 for l in lines), 2)
        return {"lines": lines, "cost": cost, "revenue": rev, "profit": round(rev - cost, 2), "missing": missing}

    a, b = total(wl), total(gb)
    current = "mixed" if len(editions) > 1 else (editions.pop() if editions else None)
    cheaper = "WL" if a["cost"] <= b["cost"] else "GB"
    return {"current": current, "WL": a, "GB": b, "cheaper": cheaper, "saving": round(abs(a["cost"] - b["cost"]), 2),
            "more_profit": "WL" if a["profit"] >= b["profit"] else "GB", "customer_cheaper": "WL" if a["revenue"] <= b["revenue"] else "GB",
            "solution_based": solution}


async def _devices_without_backup(db: AsyncSession, days: int) -> dict:
    """Licensed machines with no successful backup for `days` days, per top-level tenant (today's state)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    paths = dict((await db.execute(select(AcrTenant.uuid, AcrTenant.path))).all())
    out: dict = defaultdict(list)
    q = select(AcrDevice.tenant_uuid, AcrDevice.name, AcrDevice.type, AcrDevice.license, AcrDevice.last_success, AcrDevice.resource_id) \
        .where(AcrDevice.license.isnot(None), AcrDevice.type.in_(("resource.machine", "resource.virtual_machine.vmwesx", "resource.virtual_machine.mshyperv")))
    for tu, name, typ, lic, last, rid in (await db.execute(q)).all():
        if last is not None and last >= cutoff:
            continue
        top = top_of(paths.get(tu) or "")
        if not top:
            continue
        out[top.lower()].append({"name": name, "license": lic, "kind": LICENSE_LABEL.get(lic, lic), "sku": LICENSE_SKU.get(lic),
                                 "last_success": last.isoformat() if last else None, "resource_id": rid})
    return out


async def _companies(db: AsyncSession, uuids: list) -> dict:
    from app.models.company import Company
    links = (await db.execute(select(AcrCompanyLink.tenant_uuid, AcrCompanyLink.company_id).where(AcrCompanyLink.tenant_uuid.in_([u for u in uuids if u] or ["-"])))).all()
    if not links:
        return {}
    names = {str(i): n for i, n in (await db.execute(select(Company.id, Company.name))).all()}
    return {tu: {"id": cid, "name": names.get(str(cid))} for tu, cid in links}


def _row(t: _Top, pr: dict, nobackup: list) -> dict:
    lines = _lines(t, pr)
    est = round(sum(l["cost_estimate"] or 0 for l in lines if not l["only_invoice"]), 2)
    rev_raw = sum(round(l["qty"], 2) * l["sale_price"] for l in lines if l["sale_price"] is not None)      # as the Billing report totals
    rev = round(rev_raw, 2)
    cost = round(t.invoice, 2) if t.invoice is not None else est
    profit = round(rev - cost, 2)
    u = _usage(t)
    cmp = compare_models(t, pr)
    nobackup = [{**d, "cost": pr["cost"].get(d["sku"]) if d["sku"] else None} for d in nobackup]
    waste = round(sum(d["cost"] or 0 for d in nobackup), 2)
    storage_cost = sum(l["cost"] or 0 for l in lines if STORAGE_GROUP.get(l["sku"]))
    return {"name": t.name, "uuid": t.uuid, "kind": t.kind, "path": t.path, "cost": cost, "cost_estimate": est,
            "cost_invoice": round(t.invoice, 2) if t.invoice is not None else None, "revenue": rev, "profit": profit,
            "margin": round(profit / rev * 100, 1) if rev else None,
            "missing_cost": [l["sku"] for l in lines if l["cost_estimate"] is None and l["qty"]],
            "missing_sale": [l["sku"] for l in lines if l["revenue"] is None and l["qty"] and l["billed"]],
            "usage": u, "profit_per_workload": round(profit / u["workloads"], 2) if u["workloads"] else None,
            "cost_per_gb": round(storage_cost / u["class2_gb"], 4) if u["class2_gb"] and storage_cost else None,
            "model": cmp["current"] if cmp else None, "best_model": cmp["cheaper"] if cmp else None,
            "model_gain": cmp["saving"] if cmp and cmp["current"] in ("WL", "GB") and cmp["cheaper"] != cmp["current"] else 0.0,
            "end_customers": len([k for k in t.leaves if k]),
            "no_backup": len(nobackup), "no_backup_cost": waste, "_lines": lines, "_cmp": cmp, "_nobackup": nobackup, "_rev_raw": rev_raw}


def _commitment(tops: dict, pr: dict, spend: float) -> Optional[dict]:
    tiers = [t for t in pr["tiers"] if t.get("threshold") is not None]
    if not pr["tier"] or not pr["tiers"]:
        return None
    cur = next((t for t in pr["tiers"] if t["key"] == pr["tier"]), None)
    later = [t for t in tiers if cur is None or (t.get("threshold") or 0) > (cur.get("threshold") or 0)]
    nxt = min(later, key=lambda t: t["threshold"]) if later else None
    out = {"tier": pr["tier"], "label": cur["label"] if cur else pr["tier"], "threshold": cur.get("threshold") if cur else None,
           "spend": round(spend, 2), "below_threshold": bool(cur and cur.get("threshold") and spend < cur["threshold"]), "next": None}
    if nxt:
        nxt_prices = pr["by_tier"].get(nxt["key"]) or {}
        saving = 0.0
        for t in tops.values():
            for sku in t.qty:
                a, b = pr["cost"].get(sku), nxt_prices.get(sku)
                if a is not None and b is not None:
                    saving += leaf_cost(t, sku, a) - leaf_cost(t, sku, b)
        out["next"] = {"tier": nxt["key"], "label": nxt["label"], "threshold": nxt["threshold"], "gap": round(max(0.0, nxt["threshold"] - spend), 2),
                       "progress": round(spend / nxt["threshold"] * 100, 1) if nxt["threshold"] else None, "saving": round(saving, 2)}
    return out


async def overview(db: AsyncSession, month: str, source: Optional[str] = None) -> dict:
    start, end = month_bounds(month)
    pr = await pricing_for(db, start)
    tops, used, have = await _collect(db, start, end, source)
    nob = await _devices_without_backup(db, pr["settings"]["no_backup_days"])
    comp = await _companies(db, [t.uuid for t in tops.values()])
    rows = []
    by_sku: dict = {}
    rec_lines, rec_est, rec_inv = [], 0.0, 0.0
    for key, t in tops.items():
        if not t.qty and t.invoice is None:
            continue
        r = _row(t, pr, nob.get(key, []))
        r["company"] = comp.get(t.uuid or "")
        rows.append(r)
        for l in r["_lines"]:
            b = by_sku.setdefault(l["sku"], {"sku": l["sku"], "name": l["name"], "qty": 0.0, "cost": 0.0, "revenue": 0.0, "customers": 0,
                                             "cost_price": l["cost_price"], "sale_price": l["sale_price"], "billed": l["billed"],
                                             "missing_cost": False, "missing_sale": False})
            b["qty"] += l["qty"]
            b["cost"] += l["cost"] or 0
            b["revenue"] += l["revenue"] or 0
            b["customers"] += 1
            b["missing_cost"] = b["missing_cost"] or (l["cost_estimate"] is None and bool(l["qty"]))
            b["missing_sale"] = b["missing_sale"] or (l["revenue"] is None and bool(l["qty"]) and l["billed"])
        rec = _reconcile(t, pr) if used == "report" else None
        if rec:
            rec_est += rec["estimate"]
            rec_inv += rec["invoice"]
            rec_lines += [{**l, "top": t.name} for l in rec["lines"]]
            if rec["lines"]:
                r["invoice_diff"] = rec["diff"]
    rows.sort(key=lambda r: -r["revenue"])
    skus = [{**b, "qty": round(b["qty"], 2), "cost": round(b["cost"], 2),
             "revenue": money(b["qty"], b["sale_price"]) or 0.0} for b in by_sku.values()]       # the «Summary» line of the Billing report
    for b in skus:
        b["profit"] = round(b["revenue"] - b["cost"], 2)
    skus.sort(key=lambda b: -b["cost"])
    totals = {k: round(sum(r[k] or 0 for r in rows), 2) for k in ("cost", "cost_estimate", "no_backup_cost")}
    totals["revenue"] = round(sum(b["revenue"] for b in skus), 2)
    totals["profit"] = round(totals["revenue"] - totals["cost"], 2)
    totals["margin"] = round(totals["profit"] / totals["revenue"] * 100, 1) if totals["revenue"] else None
    totals["no_backup"] = sum(r["no_backup"] for r in rows)
    totals["model_gain"] = round(sum(r["model_gain"] for r in rows), 2)
    invoiced = any(r["cost_invoice"] is not None for r in rows)
    devices = sorted(({**d, "customer": r["name"]} for r in rows for d in r["_nobackup"]), key=lambda d: (-(d["cost"] or 0), d["customer"], d["name"] or ""))
    commitment = _commitment(tops, pr, totals["cost"])
    if commitment:           # the same quantities at every tier of the price list
        commitment["at"] = [{"tier": tr["key"], "label": tr["label"], "threshold": tr.get("threshold"),
                             "cost": round(sum(leaf_cost(t, sku, p) for t in tops.values() for sku in t.qty
                                               if (p := (pr["by_tier"].get(tr["key"]) or {}).get(sku)) is not None), 2)} for tr in pr["tiers"]]
    out = {"month": month, "source": used, "sources": have, "invoiced": invoiced, "by_sku": skus, "no_backup_devices": devices,
           # the report against the invoice: equal to the cent, or the lines that differ
           "reconcile": {"estimate": round(rec_est, 2), "invoice": round(rec_inv, 2), "diff": round(rec_inv - rec_est, 2),
                         "lines": sorted(rec_lines, key=lambda l: -abs(l["diff"]))} if invoiced and used == "report" else None,
           "pricing": {"tier": pr["tier"], "tiers": pr["tiers"], "cost_list": pr["cost_list"], "sale_list": pr["sale_list"]},
           "settings": pr["settings"], "totals": totals, "commitment": commitment,
           # without any sale list every SKU would «miss» its price — the page says so once instead
           "missing_prices": sorted({s for r in rows for s in r["missing_cost"] + (r["missing_sale"] if pr["sale_list"] else [])}),
           "rows": [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]}
    today = datetime.now(timezone.utc).date()
    if start <= today <= end and used != "api":          # the current month: what it costs so far (the peaks so far = at least this)
        cur = await overview(db, month, "api") if used == "report" else None
        out["forecast"] = cur["totals"] if cur else None
    elif start <= today <= end:
        out["forecast"] = totals
    return out


async def months(db: AsyncSession) -> list:
    """Months that have data: fetched reports, invoices, the current month (API)."""
    from app.services.acronis.billing import synced_cond
    cond = await synced_cond(db)
    found = {d.isoformat()[:7] for d in (await db.execute(select(AcrUsageHistory.day).where(cond).distinct())).scalars().all() if d}
    found |= {d.isoformat()[:7] for d in (await db.execute(select(func.coalesce(AcrInvoiceLine.start, AcrInvoiceLine.invoice_date)).distinct())).scalars().all() if d}
    found.add(datetime.now(timezone.utc).date().isoformat()[:7])
    return sorted(found, reverse=True)


async def detail(db: AsyncSession, month: str, name: str) -> Optional[dict]:
    start, end = month_bounds(month)
    pr = await pricing_for(db, start)
    tops, used, _have = await _collect(db, start, end)
    t = tops.get(name.strip().lower())
    if t is None:
        return None
    nob = await _devices_without_backup(db, pr["settings"]["no_backup_days"])
    r = _row(t, pr, nob.get(name.strip().lower(), []))
    r["company"] = (await _companies(db, [t.uuid])).get(t.uuid or "")
    r["lines"], r["comparison"], r["devices_no_backup"] = r.pop("_lines"), r.pop("_cmp"), r.pop("_nobackup")
    r.pop("_rev_raw")
    r["source"] = used
    r["reconcile"] = _reconcile(t, pr) if used == "report" else None
    r["customers"] = _end_customers(t, pr)
    # every metric of the tenant in the month, with the SKU Acronis gives it and whether it is charged
    r["usage_lines"] = sorted(({"metric": m, "edition": e, "sku": sku, "qty": round(v, 2),
                                "billed": bool(sku) and pr["cost"].get(sku) is not None} for (m, e, _st, sku, v) in t.metrics if v),
                              key=lambda x: (not x["billed"], x["metric"], x["edition"]))
    r["history"] = await _history(db, name, start)
    fc = _forecast(r["history"])
    if fc:
        per_gb = r["cost_per_gb"] or pr["cost"].get("SPDAMSENS")
        sale_gb = pr["sale"].get("SPDAMSENS")
        fc["cost_per_gb"], fc["sale_per_gb"] = per_gb, sale_gb
        fc["extra_cost"] = {k: round((v - fc["base_gb"]) * per_gb, 2) if per_gb else None for k, v in fc["class2_gb"].items()}
    r["forecast"] = fc
    return r


async def _history(db: AsyncSession, name: str, until: date, n: int = 12) -> list:
    """The tenant over the last months that have a report (or an invoice): storage, cost, revenue, profit."""
    out = []
    for m in [m for m in await months(db) if m <= until.isoformat()[:7]][:n]:
        s, e = month_bounds(m)
        pr = await pricing_for(db, s)
        tops, used, _ = await _collect(db, s, e)
        t = tops.get(name.strip().lower())
        if t is None or used == "none":
            continue
        r = _row(t, pr, [])
        out.append({"month": m, "source": used, "cost": r["cost"], "revenue": r["revenue"], "profit": r["profit"],
                    "cloud_gb": r["usage"]["cloud_gb"], "class2_gb": r["usage"]["class2_gb"], "local_gb": r["usage"]["local_gb"],
                    "workloads": r["usage"]["workloads"]})
    return sorted(out, key=lambda x: x["month"])


def _forecast(hist: list) -> Optional[dict]:
    """Storage growth (least squares over the months with a report) → 3 / 6 / 12 months ahead, and what it adds to the cost."""
    pts = [(int(h["month"][:4]) * 12 + int(h["month"][5:7]), h["class2_gb"], h) for h in hist if h["source"] in ("report", "invoice") and h["class2_gb"]]
    if len(pts) < 2:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    var = sum((x - mx) ** 2 for x in xs)
    if not var:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
    ahead = {str(k): round(max(0.0, ys[-1] + slope * k), 2) for k in (3, 6, 12)}
    return {"slope_gb_per_month": round(slope, 2), "from_month": pts[0][2]["month"], "to_month": pts[-1][2]["month"], "points": len(pts),
            "class2_gb": ahead, "base_gb": round(ys[-1], 2)}
