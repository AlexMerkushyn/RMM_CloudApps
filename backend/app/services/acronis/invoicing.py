"""
Invoices to partners for Acronis usage (docs/acronis/BILLING.md «Тарифы и счета»). Only the portal's own data:
the usage history (acr_usage_history) and imported Acronis invoices (our cost) — nothing is sent anywhere.

A tariff (acr_tariffs.settings, or a plan's own `custom`) — every option is a choice made on the portal:
  currency            ILS | USD | EUR
  vat_mode            add (prices before VAT) | included (prices include VAT) | none;  vat_percent
  calc                last | max | avg — how a period's quantity is taken from the daily values (as the usage report)
  qty_rounding        none | up_1 | nearest_1 | down_1 | up_10 | up_100 — billable quantity (GB / units)
  money_rounding      cents | whole | whole_up
  discount_percent, minimum_total (the invoice is topped up to it), show_zero_lines, notes (printed)
  lines               [{metric, label, unit_price, free_units, min_charge, enabled}] — a metric of the history
                      (exact, or «Cloud Storage used - …» = every location together); quantity in GB for storage
  fixed               [{label, amount, enabled}] — fixed monthly charges
  cost_rate           optional: 1 USD in the tariff's currency, to show the margin against the Acronis invoice
"""
import math
import uuid
from collections import defaultdict
from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcrBillingImport, AcrBillingPlan, AcrInvoiceLine, AcrTariff, AcrUsageHistory
from app.services.acronis.billing import GB, combined
from app.utils.spreadsheet import safe_row

CURRENCIES = {"ILS": "₪", "USD": "$", "EUR": "€"}
VAT_MODES = ("add", "included", "none")
CALCS = ("last", "max", "avg")
QTY_ROUNDING = ("none", "up_1", "nearest_1", "down_1", "up_10", "up_100")
MONEY_ROUNDING = ("cents", "whole", "whole_up")
DEFAULT_SETTINGS = {
    "currency": "ILS", "vat_mode": "add", "vat_percent": 18.0, "calc": "last", "qty_rounding": "none", "money_rounding": "cents",
    "discount_percent": 0.0, "minimum_total": 0.0, "show_zero_lines": False, "notes": "", "cost_rate": None,
    "lines": [
        {"metric": "Local Storage used total", "label": "אחסון מקומי (GB)", "unit_price": 0.0, "free_units": 0.0, "min_charge": 0.0, "enabled": True},
        {"metric": "Cloud Storage used - Total", "label": "אחסון בענן Acronis (GB)", "unit_price": 0.0, "free_units": 0.0, "min_charge": 0.0, "enabled": True},
    ],
    "fixed": [],
}
STATUSES = ("draft", "approved", "sent", "cancelled")


def _num(v, default: float = 0.0, lo: float = 0.0, hi: float = 1e9) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(x) else min(max(x, lo), hi)


def normalize(s: Optional[dict]) -> dict:
    """Any stored / sent settings → a complete, valid tariff."""
    s = s or {}
    out = {**DEFAULT_SETTINGS}
    out["currency"] = s.get("currency") if s.get("currency") in CURRENCIES else "ILS"
    out["vat_mode"] = s.get("vat_mode") if s.get("vat_mode") in VAT_MODES else "add"
    out["vat_percent"] = _num(s.get("vat_percent"), 18.0, 0, 100)
    out["calc"] = s.get("calc") if s.get("calc") in CALCS else "last"
    out["qty_rounding"] = s.get("qty_rounding") if s.get("qty_rounding") in QTY_ROUNDING else "none"
    out["money_rounding"] = s.get("money_rounding") if s.get("money_rounding") in MONEY_ROUNDING else "cents"
    out["discount_percent"] = _num(s.get("discount_percent"), 0, 0, 100)
    out["minimum_total"] = _num(s.get("minimum_total"))
    out["show_zero_lines"] = bool(s.get("show_zero_lines"))
    out["notes"] = str(s.get("notes") or "")[:2000]
    rate = s.get("cost_rate")
    out["cost_rate"] = _num(rate, 0, 0, 1e6) or None if rate not in (None, "") else None
    if "lines" in s:
        out["lines"] = [{"metric": str(l.get("metric") or "")[:300], "label": str(l.get("label") or l.get("metric") or "")[:200],
                         "unit_price": _num(l.get("unit_price"), 0, 0, 1e7), "free_units": _num(l.get("free_units")),
                         "min_charge": _num(l.get("min_charge")), "enabled": l.get("enabled", True) is not False}
                        for l in (s.get("lines") or [])[:50] if isinstance(l, dict) and l.get("metric")]
    out["fixed"] = [{"label": str(f.get("label") or "")[:200], "amount": _num(f.get("amount"), 0, -1e7, 1e7), "enabled": f.get("enabled", True) is not False}
                    for f in (s.get("fixed") or [])[:30] if isinstance(f, dict) and f.get("label")]
    return out


def round_qty(q: float, mode: str) -> float:
    if mode == "up_1":
        return float(math.ceil(q - 1e-9))
    if mode == "nearest_1":
        return float(math.floor(q + 0.5))
    if mode == "down_1":
        return float(math.floor(q + 1e-9))
    if mode == "up_10":
        return float(math.ceil(q / 10 - 1e-9) * 10)
    if mode == "up_100":
        return float(math.ceil(q / 100 - 1e-9) * 100)
    return round(q, 2)


def round_money(v: float, mode: str) -> float:
    if mode == "whole":
        return float(math.floor(v + 0.5))
    if mode == "whole_up":
        return float(math.ceil(v - 1e-9))
    return round(v + 1e-9, 2)


# ---------- usage of a tenant in a period ----------

async def quantities(db: AsyncSession, path: str, start: date, end: date, calc: str) -> dict:
    """metric → {qty (GB for storage), unit} for one tenant: every metric as it is and «Cloud Storage used - …» of all
    locations together; days follow `calc`, like the usage report (the latest source wins for the same day)."""
    rows = (await db.execute(select(AcrUsageHistory).where(AcrUsageHistory.tenant_path == path, AcrUsageHistory.day >= start,
                                                           AcrUsageHistory.day <= end).order_by(AcrUsageHistory.id))).scalars().all()
    rows.sort(key=lambda r: (r.source == "csv", r.id))          # a report / file from Acronis beats the API snapshot (as in the usage report)
    rows = list({(r.metric, r.edition, r.day): r for r in rows}.values())
    series: dict = defaultdict(lambda: defaultdict(float))
    units: dict = {}
    for r in rows:
        for col in {r.metric, combined(r.metric)}:
            series[col][r.day] += r.value
            units[col] = r.unit
    out = {}
    for col, days in series.items():
        if calc == "max":
            v = max(days.values())
        elif calc == "avg":
            v = sum(days.values()) / len(days)
        else:
            v = days[max(days)]
        out[col] = {"qty": v / GB if units[col] == "bytes" else v, "unit": "GB" if units[col] == "bytes" else (units[col] or ""),
                    "days": len(days), "last_day": max(days).isoformat()}
    return out


def totals(data: dict) -> dict:
    """Lines (calculated or edited by hand) → discount, minimum, VAT and totals; `data` holds settings / lines / fixed."""
    s = data["settings"]
    mr = s["money_rounding"]
    for l in data["lines"]:
        if l.get("manual_amount") is None:
            billable = max(0.0, round_qty(max(0.0, _num(l.get("qty")) - _num(l.get("free_units"))), s["qty_rounding"]))
            amount = billable * _num(l.get("unit_price"))
            if _num(l.get("min_charge")) and _num(l.get("qty")) > 0 and amount < _num(l["min_charge"]):
                amount = _num(l["min_charge"])
                l["note"] = "חיוב מינימום"
            l["billable"] = billable
            l["amount"] = round_money(amount, mr)
        else:
            l["amount"] = round_money(_num(l["manual_amount"], 0, -1e9, 1e9), mr)
    subtotal = round_money(sum(l["amount"] for l in data["lines"] if l.get("enabled", True))
                           + sum(f["amount"] for f in data["fixed"] if f.get("enabled", True)), mr)
    discount = round_money(subtotal * s["discount_percent"] / 100, mr)
    net = subtotal - discount
    topup = round_money(s["minimum_total"] - net, mr) if s["minimum_total"] and net < s["minimum_total"] else 0.0
    net = round_money(net + topup, mr)
    if s["vat_mode"] == "add":
        vat = round_money(net * s["vat_percent"] / 100, mr)
        total = round_money(net + vat, mr)
    elif s["vat_mode"] == "included":
        total = net
        vat = round_money(net - net / (1 + s["vat_percent"] / 100), mr)
        net = round_money(total - vat, mr)
    else:
        vat, total = 0.0, net
    data.update({"subtotal": subtotal, "discount": discount, "minimum_topup": topup, "net": net, "vat": vat, "total": total})
    cost = data.get("cost") or {}
    if cost.get("usd") is not None:
        rate = s.get("cost_rate") or (1.0 if s["currency"] == "USD" else None)
        cost["in_currency"] = round(cost["usd"] * rate, 2) if rate else None
        cost["margin"] = round(net - cost["in_currency"], 2) if rate else None
    return data


async def acronis_cost(db: AsyncSession, name: str, start: date, end: date) -> Optional[dict]:
    """What Acronis billed us for this tenant in imported invoices dated within the period (USD): lines of the name
    itself and of its customers («Partner/Customer» in the distributor's invoice)."""
    from sqlalchemy import or_
    esc = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    lines = (await db.execute(select(AcrInvoiceLine).join(AcrBillingImport, AcrBillingImport.id == AcrInvoiceLine.import_id)
                              .where(or_(AcrInvoiceLine.customer.ilike(esc), AcrInvoiceLine.customer.ilike(esc + "/%")),
                                     AcrInvoiceLine.invoice_date >= start,
                                     AcrInvoiceLine.invoice_date <= end))).scalars().all()
    if not lines:
        return None
    return {"usd": round(sum(l.total for l in lines), 2), "lines": len(lines)}


async def calculate(db: AsyncSession, settings: dict, path: str, name: str, start: date, end: date) -> dict:
    s = normalize(settings)
    q = await quantities(db, path, start, end, s["calc"])
    lines = []
    for l in s["lines"]:
        if not l["enabled"]:
            continue
        got = q.get(l["metric"]) or {}
        line = {"id": uuid.uuid4().hex[:8], "metric": l["metric"], "label": l["label"], "qty": round(got.get("qty", 0.0), 2),
                "unit": got.get("unit") or ("GB" if "Storage" in l["metric"] else ""), "free_units": l["free_units"],
                "unit_price": l["unit_price"], "min_charge": l["min_charge"], "manual_amount": None, "enabled": True,
                "found": bool(got)}
        if got.get("qty") or s["show_zero_lines"] or l["min_charge"]:
            lines.append(line)
    data = {"settings": s, "lines": lines, "fixed": [{**f, "id": uuid.uuid4().hex[:8]} for f in s["fixed"] if f["enabled"]],
            "cost": await acronis_cost(db, name, start, end), "has_usage": bool(q)}
    return totals(data)


# ---------- tariffs and plans ----------

async def default_tariff(db: AsyncSession) -> Optional[AcrTariff]:
    return (await db.execute(select(AcrTariff).order_by(AcrTariff.is_default.desc(), AcrTariff.id).limit(1))).scalars().first()


async def effective(db: AsyncSession, plan: Optional[AcrBillingPlan]) -> tuple[dict, str]:
    """The settings a plan bills with, and where they come from (own settings / a tariff / the default tariff)."""
    if plan and plan.custom:
        return normalize(plan.custom), "custom"
    t = await db.get(AcrTariff, plan.tariff_id) if plan and plan.tariff_id else None
    if t:
        return normalize(t.settings), t.name
    t = await default_tariff(db)
    return (normalize(t.settings), t.name) if t else (normalize({}), "")


async def billable_tenants(db: AsyncSession, start: date, end: date) -> list[dict]:
    """Partners with usage in the period (whom we bill), plus anyone with a plan."""
    rows = (await db.execute(select(AcrUsageHistory.tenant_path, AcrUsageHistory.tenant_name, AcrUsageHistory.tenant_kind)
                             .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, AcrUsageHistory.tenant_kind == "partner").distinct())).all()
    out = {p: {"path": p, "name": n, "kind": k} for p, n, k in rows}
    for pl in (await db.execute(select(AcrBillingPlan))).scalars().all():
        out.setdefault(pl.tenant_path, {"path": pl.tenant_path, "name": pl.tenant_name, "kind": None})
    return sorted(out.values(), key=lambda t: t["name"].lower())


# ---------- export ----------

def invoice_out(inv) -> dict:
    return {"id": inv.id, "tenant_path": inv.tenant_path, "tenant_name": inv.tenant_name, "period_from": inv.period_from.isoformat(),
            "period_to": inv.period_to.isoformat(), "currency": inv.currency, "net": inv.net, "vat": inv.vat, "total": inv.total,
            "status": inv.status, "notes": inv.notes, "data": inv.data, "created_by": inv.created_by,
            "created_at": inv.created_at.isoformat() if inv.created_at else None, "updated_at": inv.updated_at.isoformat() if inv.updated_at else None}


STATUS_LABEL = {"draft": "טיוטה", "approved": "מאושר", "sent": "נשלח", "cancelled": "בוטל"}


def to_xlsx(invoices: list[dict]) -> bytes:
    """One sheet per invoice and, for several, a summary sheet first (RTL)."""
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    head_fill, white = PatternFill("solid", fgColor="1F4E79"), Font(bold=True, color="FFFFFF")

    def header(ws, row):
        ws.append(safe_row(row))
        for cell in ws[ws.max_row]:
            cell.font, cell.fill = white, head_fill

    first = wb.active
    if len(invoices) > 1:
        first.title = "סיכום"
        first.sheet_view.rightToLeft = True
        header(first, ["לקוח", "תקופה", "מטבע", "לפני מע\"מ", "מע\"מ", "סה\"כ", "עלות Acronis", "רווח", "מצב"])
        for i in invoices:
            cost = i["data"].get("cost") or {}
            first.append(safe_row([i["data"].get("bill_to") or i["tenant_name"], f"{i['period_from']} – {i['period_to']}", i["currency"], i["net"], i["vat"], i["total"],
                          cost.get("in_currency"), cost.get("margin"), STATUS_LABEL.get(i["status"], i["status"])]))
        for col in "ABCDEFGHI":
            first.column_dimensions[col].width = 18
    for n, i in enumerate(invoices):
        ws = first if len(invoices) == 1 and n == 0 else wb.create_sheet()
        ws.title = (i["tenant_name"] or "invoice")[:28].replace("/", "-").replace(":", " ") + ("" if len(invoices) == 1 else f" {n + 1}")
        ws.sheet_view.rightToLeft = True
        d, sym = i["data"], CURRENCIES.get(i["currency"], i["currency"])
        ws.append(safe_row([f"חשבון שימוש Acronis — {d.get('bill_to') or i['tenant_name']}"]))
        ws["A1"].font = Font(bold=True, size=14)
        ws.append(safe_row([f"תקופה: {i['period_from']} – {i['period_to']} · מטבע: {i['currency']} · מצב: {STATUS_LABEL.get(i['status'], i['status'])}"]))
        ws.append([])
        header(ws, ["פריט", "מדד", "כמות", "יחידה", "חינם", "לחיוב", f"מחיר ליחידה ({sym})", f"סכום ({sym})", "הערה"])
        for l in d["lines"]:
            if l.get("enabled", True):
                ws.append(safe_row([l["label"], l.get("metric"), l.get("qty"), l.get("unit"), l.get("free_units"), l.get("billable"), l.get("unit_price"), l["amount"], l.get("note")]))
        for f in d["fixed"]:
            if f.get("enabled", True):
                ws.append(safe_row([f["label"], "", "", "", "", "", "", f["amount"]]))
        ws.append([])
        s = d["settings"]
        summary = [("סכום ביניים", d["subtotal"])]
        if d.get("discount"):
            summary.append((f"הנחה {s['discount_percent']:g}%", -d["discount"]))
        if d.get("minimum_topup"):
            summary.append(("השלמה למינימום", d["minimum_topup"]))
        summary += [("לפני מע\"מ", d["net"]), (f"מע\"מ {s['vat_percent']:g}%" if s["vat_mode"] != "none" else "מע\"מ", d["vat"]), ("סה\"כ לתשלום", d["total"])]
        for label, v in summary:
            ws.append(safe_row(["", "", "", "", "", "", label, v]))
            ws.cell(ws.max_row, 7).font = Font(bold=True)
        notes = "\n".join(x for x in (s.get("notes"), i.get("notes")) if x)
        if notes:
            ws.append([])
            ws.append(safe_row([notes]))
        for col, w in zip("ABCDEFGHI", (30, 34, 12, 8, 10, 12, 18, 14, 16)):
            ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(invoices: list[dict]) -> bytes:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(safe_row(["Customer", "From", "To", "Currency", "Item", "Metric", "Quantity", "Unit", "Free", "Billable", "Unit price", "Amount", "Net", "VAT", "Total", "Status"]))
    for i in invoices:
        d = i["data"]
        name = d.get("bill_to") or i["tenant_name"]
        for l in d["lines"]:
            if l.get("enabled", True):
                w.writerow(safe_row([name, i["period_from"], i["period_to"], i["currency"], l["label"], l.get("metric"), l.get("qty"), l.get("unit"), l.get("free_units"),
                                     l.get("billable"), l.get("unit_price"), l["amount"], i["net"], i["vat"], i["total"], i["status"]]))
        for f in d["fixed"]:
            if f.get("enabled", True):
                w.writerow(safe_row([name, i["period_from"], i["period_to"], i["currency"], f["label"], "", "", "", "", "", "", f["amount"], i["net"], i["vat"], i["total"], i["status"]]))
    return ("﻿" + buf.getvalue()).encode("utf-8")
