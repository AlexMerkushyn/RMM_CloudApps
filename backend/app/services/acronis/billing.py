"""
Acronis billing data (docs/acronis/BILLING.md) — read-only towards Acronis.

Sources of usage, one table (acr_usage_history), labelled like Acronis's own «Current usage» report:
  api   after every full sync, today's values of /api/2/tenants/usages (partners, customers, units) — one row a day
  csv   an uploaded «Current usage» CSV (e.g. a past month, or an account on another data center the API client
        does not see) — the day is the report's «Valid for»
The usage report takes a period and a rule (last day / maximum / average over the days in it), a level (partners —
the resellers that pay us — customers or both), the metrics and the layout; storage is shown in GB (1024³ bytes,
as Acronis reports).
Acronis distributor invoices (xlsx) are imported into acr_invoice_lines + acr_skus: the SKU catalog with our cost.
"""
import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import (AcrBillingImport, AcrInfra, AcrInvoiceLine, AcrSku, AcrTenant, AcrUsage, AcrUsageHistory)

GB = 1024 ** 3
EDITION = {"pck_per_workload": "Per workload", "pck_per_gigabyte": "Per gigabyte", "bundled": "Solution-based",
           "fss_per_user": "File Sync & Share (per user)", "fss_per_gigabyte": "File Sync & Share (per gigabyte)"}
COUNT_LABEL = {
    "local_storage": "Local Storage used total", "total_storage": "Total storage used",
    "workstations": "Workstations protected", "servers": "Servers protected", "vms": "VMs protected",
    "mailboxes": "Microsoft 365 Seats protected", "m365_seats_shared": "Microsoft 365 Shared seats protected",
    "pack_adv_email_security_mailboxes": "Email and Collaboration Security mailboxes protected", "fc_seats": "File Sync & Share users",
    "total_protected_workloads": "Total protected workloads", "bdr_vms_g1": "Backup and Disaster Recovery - VMs protected (Acronis Storage G1)",
    "bdr_workstations_g1": "Backup and Disaster Recovery - Workstations protected (Acronis Storage G1)",
    "pack_adv_security": "Advanced Security workloads protected", "adv_security_edr_workloads": "Endpoints protected with EDR",
    "adv_security_without_edr": "Advanced Security workloads without EDR", "o365_teams": "Microsoft 365 Teams protected",
    "cti.a.p.lic.usage.v1.0~a.security.m365.v1.0": "Advanced Security Microsoft 365 Seats protected",
    "cti.a.p.lic.usage.v1.0~wizer.sat.seats.v1.0": "Security Awareness Training seats enrolled",
    "dr_cloud_servers": "Disaster Recovery cloud servers", "assigned_compute_points": "Disaster Recovery compute points",
    "dr_storage": "Disaster Recovery storage used",
}
STORAGE_SUFFIX = {
    "storage_total": "Total", "storage": "Total (Controlled through quotas)", "immutable_storage": "Immutable",
    "workstation_storage": "Workstations", "server_storage": "Servers", "vm_storage": "VMs", "mailbox_storage": "Microsoft 365 mailboxes",
    "protected_mailbox_storage": "Microsoft 365 mailboxes - Protected", "unprotected_mailbox_storage": "Microsoft 365 mailboxes - Unprotected",
    "onedrive_storage": "Microsoft 365 OneDrive", "protected_one_drive_storage": "Microsoft 365 OneDrive - Protected",
    "c2c_storage": "Microsoft 365 and Google Workspace", "google_team_drive_storage": "Google Workspace Shared drives",
    "o365_teams_storage": "Microsoft 365 Teams", "protected_o365_teams_storage": "Microsoft 365 Teams - Protected",
}
# Acronis bills cloud storage by class: Class 1 = protected Microsoft 365 / Google Workspace data (part of the seats),
# Class 2 = Total − Class 1 (checked against the usage CSVs of DEBUG and FreakControl, 2026-10-06)
CLASS1_USAGES = {"protected_mailbox_storage", "protected_one_drive_storage", "protected_o365_teams_storage", "protected_sharepoint_storage",
                 "google_team_drive_storage", "protected_gmail_storage", "protected_google_drive_storage", "protected_google_team_drive_storage"}
LOCATION_RE = re.compile(r"^Cloud Storage \((.+)\) used - (.+)$")
DEFAULT_METRIC_RE = re.compile(r"^(Local Storage used total|Cloud Storage \(.+\) used - Total)$")


class BillingFileError(ValueError):
    """The uploaded file is not an Acronis usage report / invoice (Hebrew text)."""


def metric_label(usage_name: str, edition: Optional[str], infra_name: Optional[str], unit: Optional[str]) -> str:
    if usage_name in STORAGE_SUFFIX and infra_name:
        return f"Cloud Storage ({infra_name}) used - {STORAGE_SUFFIX[usage_name]}"
    if usage_name in COUNT_LABEL:
        return COUNT_LABEL[usage_name]
    return usage_name.replace("_", " ").capitalize() if usage_name else "?"


def location_of(metric: str) -> Optional[str]:
    m = LOCATION_RE.match(metric or "")
    return m.group(1) if m else None


def combined(metric: str) -> str:
    """«Cloud Storage (<location>) used - Total» → «Cloud Storage used - Total» (all locations together)."""
    m = LOCATION_RE.match(metric or "")
    return f"Cloud Storage used - {m.group(2)}" if m else metric


# ---------- API → history ----------

async def snapshot_api(db: AsyncSession, day: date) -> int:
    """Today's usage of every tenant (from the synced acr_usages) into the history; replaces the same day."""
    tenants = {t.uuid: t for t in (await db.execute(select(AcrTenant))).scalars().all()}
    infra = dict((await db.execute(select(AcrInfra.id, AcrInfra.name))).all())

    def partner_of(t: AcrTenant) -> Optional[str]:
        cur, seen = t, set()
        while cur is not None and cur.uuid not in seen:
            seen.add(cur.uuid)
            if cur.kind == "partner":
                return cur.name
            cur = tenants.get(cur.parent_uuid or "")
        return None

    await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.day == day, AcrUsageHistory.source_key == "api"))
    rows, seen = [], set()
    for u in (await db.execute(select(AcrUsage))).scalars().all():
        t = tenants.get(u.tenant_uuid)
        if not t or not u.value:
            continue
        label = metric_label(u.usage_name or u.name, u.edition, infra.get(u.infra_id or ""), u.unit)
        edition = EDITION.get(u.edition or "", u.edition or "")
        key = (t.uuid, label, edition)
        if key in seen:                 # the same metric twice (another offering item of it): add up
            next(r for r in rows if (r["tenant_uuid"], r["metric"], r["edition"]) == key)["value"] += float(u.value)
            continue
        seen.add(key)
        rows.append({"day": day, "source": "api", "source_key": "api", "tenant_uuid": t.uuid, "tenant_path": t.path or t.name,
                     "tenant_name": t.name, "tenant_kind": "root" if not t.parent_uuid or t.parent_uuid not in tenants else t.kind,
                     "partner": partner_of(t), "service": "Cyber Protection",
                     "edition": edition, "metric": label, "location": location_of(label), "unit": u.unit, "value": float(u.value)})
    # derived Class 1 / Class 2 per tenant, location and edition (the API has no such usage names)
    totals: dict = defaultdict(float)
    class1: dict = defaultdict(float)
    for u in (await db.execute(select(AcrUsage))).scalars().all():
        if not u.value or not u.infra_id or u.tenant_uuid not in tenants:
            continue
        key = (u.tenant_uuid, u.infra_id, u.edition)
        if (u.usage_name or u.name) == "storage_total":
            totals[key] += float(u.value)
        elif (u.usage_name or u.name) in CLASS1_USAGES:
            class1[key] += float(u.value)
    for (uid, infra_id, ed), total in totals.items():
        t, loc = tenants[uid], infra.get(infra_id)
        if not loc:
            continue
        base = {"day": day, "source": "api", "source_key": "api", "tenant_uuid": uid, "tenant_path": t.path or t.name, "tenant_name": t.name,
                "tenant_kind": "root" if not t.parent_uuid or t.parent_uuid not in tenants else t.kind, "partner": partner_of(t),
                "service": "Cyber Protection", "edition": EDITION.get(ed or "", ed or ""), "location": loc, "unit": "bytes"}
        c1 = class1.get((uid, infra_id, ed), 0.0)
        for label, v in ((f"Cloud Storage ({loc}) used - Class 1", c1), (f"Cloud Storage ({loc}) used - Class 2", max(0.0, total - c1))):
            if v and (uid, label, base["edition"]) not in seen:
                seen.add((uid, label, base["edition"]))
                rows.append({**base, "metric": label, "value": v})
    for i in range(0, len(rows), 1000):
        await db.execute(AcrUsageHistory.__table__.insert(), rows[i:i + 1000])
    await relink_csv(db)
    return len(rows)


async def relink_csv(db: AsyncSession) -> int:
    """Rows of uploaded CSVs → the tenant the API sync knows (same partner / customer name), so one partner is one row
    in the report whatever the source. CSV paths are «/Partner» or «/Partner/Customer»; unknown ones stay as they are."""
    tenants = (await db.execute(select(AcrTenant).where(AcrTenant.kind.in_(("partner", "customer", "folder", "unit"))))).scalars().all()
    by_name: dict = defaultdict(list)
    for t in tenants:
        by_name[(t.name or "").strip().lower()].append(t)
    pairs = (await db.execute(select(AcrUsageHistory.tenant_path, AcrUsageHistory.tenant_kind).where(AcrUsageHistory.source == "csv",
                                                                                                     AcrUsageHistory.tenant_path.like("/%")).distinct())).all()
    changed = 0
    for path, kind in pairs:
        parts = [p for p in path.split("/") if p]
        if not parts:
            continue
        cands = [t for t in by_name.get(parts[-1].strip().lower(), []) if t.kind == kind or kind not in ("partner", "customer")]
        if len(parts) > 1:      # a customer: under the partner of the same name
            cands = [t for t in cands if f"/ {parts[0]} /".lower() in f"/ {t.path} /".lower()] or cands
        if len(cands) != 1:
            continue
        t = cands[0]
        res = await db.execute(AcrUsageHistory.__table__.update().where(AcrUsageHistory.source == "csv", AcrUsageHistory.tenant_path == path)
                               .values(tenant_uuid=t.uuid, tenant_path=t.path or t.name, tenant_name=t.name))
        changed += res.rowcount or 0
    return changed


# ---------- Acronis «Current usage» CSV → history ----------

def parse_usage_csv(data: bytes) -> dict:
    text = data.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    meta, start = {}, None
    for i, line in enumerate(lines[:40]):
        if line.startswith("Tenant name,Identifier"):
            start = i
            break
        parts = next(csv.reader([line])) if line.strip() else []
        if len(parts) >= 2:
            meta[parts[0].strip()] = parts[1].strip()
    if start is None:
        raise BillingFileError("זה לא דוח שימוש של Acronis (חסרה שורת הכותרות «Tenant name, Identifier, Type…»)")
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    day_text = meta.get("Valid for") or meta.get("Date of report generation") or ""
    try:
        day = date.fromisoformat(day_text[:10])
    except ValueError:
        raise BillingFileError("לא נמצא תאריך הדוח («Valid for») בראש הקובץ")
    out = []
    for r in reader:
        path = (r.get("Tenant name") or "").strip()
        total = (r.get("Total usage") or "").strip()
        try:
            value = float(total.replace(",", ""))
        except ValueError:
            continue                     # «Enabled», «N/A» — features, not quantities
        parts = [p for p in path.split("/") if p]
        unit = (r.get("Metric unit") or "").strip()
        metric = (r.get("Metric name") or "").strip()
        out.append({"tenant_path": path, "tenant_name": parts[-1] if parts else path, "tenant_kind": (r.get("Type") or "").strip().lower() or None,
                    "partner": parts[0] if parts else None, "service": (r.get("Service name") or "").strip() or None,
                    "edition": (r.get("Edition") or "").strip(), "metric": metric, "location": location_of(metric),
                    "unit": "bytes" if unit == "GB" else (unit.lower() or "quantity"), "value": value * GB if unit == "GB" else value})
    return {"account": meta.get("Tenant name"), "day": day, "rows": out}


async def import_usage_csv(db: AsyncSession, filename: str, data: bytes, user: str) -> AcrBillingImport:
    parsed = parse_usage_csv(data)
    if not parsed["rows"]:
        raise BillingFileError("לא נמצאו שורות שימוש בקובץ")
    # the same account and day again → the new file replaces the old one
    for old in (await db.execute(select(AcrBillingImport).where(AcrBillingImport.kind == "usage", AcrBillingImport.account == parsed["account"],
                                                               AcrBillingImport.period_day == parsed["day"]))).scalars().all():
        await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.source_key == f"csv:{old.id}"))
        await db.delete(old)
    imp = AcrBillingImport(kind="usage", filename=filename[:255], account=parsed["account"], period_day=parsed["day"],
                           rows=len(parsed["rows"]), uploaded_by=user)
    db.add(imp)
    await db.flush()
    merged: dict = {}
    for r in parsed["rows"]:
        key = (r["tenant_path"], r["metric"], r["edition"])
        if key in merged:
            merged[key]["value"] += r["value"]
        else:
            merged[key] = {**r, "day": parsed["day"], "source": "csv", "source_key": f"csv:{imp.id}"}
    vals = list(merged.values())
    for i in range(0, len(vals), 1000):
        await db.execute(AcrUsageHistory.__table__.insert(), vals[i:i + 1000])
    await relink_csv(db)
    await db.commit()
    return imp


# ---------- Acronis invoice (xlsx) → SKUs + cost lines ----------

INVOICE_COLUMNS = {"account": ("aaccount", "account"), "customer": ("customername", "customer"), "invoice_date": ("invoice date",),
                   "sku": ("sku",), "description": ("description",), "quantity": ("quantity",), "total": ("total price",),
                   "unit_type": ("unit type",), "start": ("start date",), "end": ("end date",), "price": ("price",), "dc": ("dc",)}


def _d(v) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _f(v) -> float:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0


def parse_invoice(data: bytes) -> list[dict]:
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise BillingFileError("לא ניתן לקרוא את הקובץ כ-Excel")
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip().lower() for h in next(rows, [])]
    idx = {k: next((header.index(n) for n in names if n in header), None) for k, names in INVOICE_COLUMNS.items()}
    if idx["sku"] is None or idx["customer"] is None or idx["quantity"] is None:
        raise BillingFileError("זה לא דוח חשבונית של Acronis (חסרות העמודות CustomerName / SKU / Quantity)")
    out = []
    for r in rows:
        get = lambda k: r[idx[k]] if idx[k] is not None and idx[k] < len(r) else None  # noqa: E731
        if not get("customer") and not get("sku"):
            continue
        out.append({"account": str(get("account") or "")[:40], "customer": str(get("customer") or "")[:255], "invoice_date": _d(get("invoice_date")),
                    "sku": str(get("sku") or "").strip()[:40], "description": str(get("description") or "")[:300], "quantity": _f(get("quantity")),
                    "total": _f(get("total")), "unit_type": str(get("unit_type") or "")[:80] or None, "price": _f(get("price")) or None,
                    "start": _d(get("start")), "end": _d(get("end")), "dc": str(get("dc") or "")[:40] or None})
    if not out:
        raise BillingFileError("לא נמצאו שורות בחשבונית")
    return out


async def import_invoice(db: AsyncSession, filename: str, data: bytes, user: str) -> AcrBillingImport:
    lines = parse_invoice(data)
    inv_date = max((l["invoice_date"] for l in lines if l["invoice_date"]), default=None)
    account = next((l["account"] for l in lines if l["account"]), None)
    for old in (await db.execute(select(AcrBillingImport).where(AcrBillingImport.kind == "invoice", AcrBillingImport.account == account,
                                                               AcrBillingImport.period_day == inv_date))).scalars().all():
        await db.delete(old)          # its lines cascade
    imp = AcrBillingImport(kind="invoice", filename=filename[:255], account=account, period_day=inv_date, rows=len(lines), uploaded_by=user)
    db.add(imp)
    await db.flush()
    for i in range(0, len(lines), 1000):
        await db.execute(AcrInvoiceLine.__table__.insert(), [{**l, "import_id": imp.id} for l in lines[i:i + 1000]])
    await db.flush()
    await rebuild_skus(db)
    await db.commit()
    return imp


async def rebuild_skus(db: AsyncSession) -> None:
    """The SKU catalog from every imported invoice line: the latest description / unit / price / DC of each SKU."""
    notes = dict((await db.execute(select(AcrSku.sku, AcrSku.note))).all())
    await db.execute(delete(AcrSku))
    latest: dict = {}
    counts: dict = defaultdict(int)
    for l in (await db.execute(select(AcrInvoiceLine).order_by(AcrInvoiceLine.invoice_date))).scalars().all():
        if not l.sku:
            continue
        counts[l.sku] += 1
        latest[l.sku] = l
    for sku, l in latest.items():
        db.add(AcrSku(sku=sku, description=l.description or sku, unit_type=l.unit_type, price=l.price, dc=l.dc,
                      last_invoice=l.invoice_date, lines=counts[sku], note=notes.get(sku)))


# ---------- the usage report ----------

DEFAULT_CONFIG = {"level": "partner", "calc": "last", "layout": "pivot", "combine_locations": False, "hide_zero": True,
                  "metrics": [], "tenants": [], "sources": ["api", "csv"], "total_column": True}


def value_out(v: float, unit: Optional[str]) -> float:
    return round(v / GB, 2) if unit == "bytes" else round(v, 2)


async def available(db: AsyncSession, start: date, end: date, level: str, sources: list) -> dict:
    """What the period has: metrics (with how many tenants), tenants, days with data per source."""
    q = select(AcrUsageHistory.metric, AcrUsageHistory.unit, func.count(func.distinct(AcrUsageHistory.tenant_path))) \
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, AcrUsageHistory.source.in_(sources))
    if level != "all":
        q = q.where(AcrUsageHistory.tenant_kind == level)
    metrics = [{"metric": m, "unit": u, "tenants": n, "default": bool(DEFAULT_METRIC_RE.match(m))}
               for m, u, n in (await db.execute(q.group_by(AcrUsageHistory.metric, AcrUsageHistory.unit))).all()]
    metrics.sort(key=lambda m: (not m["default"], m["unit"] != "bytes", not m["metric"].startswith("Local"), m["metric"]))
    tq = select(AcrUsageHistory.tenant_path, AcrUsageHistory.tenant_name, AcrUsageHistory.tenant_kind, AcrUsageHistory.partner) \
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, AcrUsageHistory.source.in_(sources)).distinct()
    tenants = [{"path": p, "name": n, "kind": k, "partner": pa} for p, n, k, pa in (await db.execute(tq)).all()]
    days = [{"source": s, "days": c, "first": f.isoformat(), "last": l.isoformat()} for s, c, f, l in (await db.execute(
        select(AcrUsageHistory.source, func.count(func.distinct(AcrUsageHistory.day)), func.min(AcrUsageHistory.day), func.max(AcrUsageHistory.day))
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, AcrUsageHistory.source.in_(sources)).group_by(AcrUsageHistory.source))).all()]
    return {"metrics": metrics, "tenants": sorted(tenants, key=lambda t: (t["kind"] != "partner", t["path"])), "coverage": days}


async def report(db: AsyncSession, cfg: dict) -> dict:
    c = {**DEFAULT_CONFIG, **{k: v for k, v in cfg.items() if v is not None}}
    start, end = date.fromisoformat(c["from"]), date.fromisoformat(c["to"])
    if end < start:
        start, end = end, start
    sources = [s for s in c["sources"] if s in ("api", "csv")] or ["api", "csv"]
    avail = await available(db, start, end, c["level"], sources)
    metrics = c["metrics"] or [m["metric"] for m in avail["metrics"] if m["default"]]
    q = select(AcrUsageHistory).where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, AcrUsageHistory.source.in_(sources),
                                      AcrUsageHistory.metric.in_(metrics))
    if c["level"] != "all":
        q = q.where(AcrUsageHistory.tenant_kind == c["level"])
    if c["tenants"]:
        q = q.where(AcrUsageHistory.tenant_path.in_(c["tenants"]))
    rows = (await db.execute(q)).scalars().all()

    # per tenant / metric: the value of each day (locations added up per day when combined)
    series: dict = defaultdict(lambda: defaultdict(float))
    info: dict = {}
    units: dict = {}
    for r in rows:
        col = combined(r.metric) if c["combine_locations"] else r.metric
        key = (r.tenant_path, col, r.edition)
        series[key][r.day] += r.value
        info[r.tenant_path] = {"tenant": r.tenant_name, "path": r.tenant_path, "kind": r.tenant_kind, "partner": r.partner}
        units[col] = r.unit

    def calc(days: dict) -> tuple[float, int]:
        if not days:
            return 0.0, 0
        if c["calc"] == "max":
            return max(days.values()), len(days)
        if c["calc"] == "avg":
            return sum(days.values()) / len(days), len(days)
        return days[max(days)], len(days)

    values: dict = defaultdict(lambda: defaultdict(float))
    detail = []
    for (path, col, edition), days in series.items():
        v, n = calc(days)
        values[path][col] += v            # editions of the same metric add up in the pivot
        detail.append({**info[path], "metric": col, "edition": edition, "location": location_of(col), "unit": "GB" if units[col] == "bytes" else units[col],
                       "value": value_out(v, units[col]), "days": n, "first_day": min(days).isoformat(), "last_day": max(days).isoformat()})
    present = {col for (_, col, _) in series}
    wanted = [combined(m) if c["combine_locations"] else m for m in metrics]     # the order the user chose
    columns = [col for col in dict.fromkeys(wanted) if col in present]
    out_rows = []
    for path, vals in values.items():
        row = {**info[path], "values": {col: value_out(vals.get(col, 0.0), units.get(col)) for col in columns}}
        gb_cols = [col for col in columns if units.get(col) == "bytes"]
        row["total_gb"] = round(sum(row["values"][col] for col in gb_cols), 2) if gb_cols else None
        if c["hide_zero"] and not any(row["values"].values()):
            continue
        out_rows.append(row)
    out_rows.sort(key=lambda r: ({"partner": 0, "customer": 1}.get(r["kind"], 2), r["path"]))
    if c["hide_zero"]:
        detail = [d for d in detail if d["value"]]
    detail.sort(key=lambda d: (d["kind"] != "partner", d["path"], d["metric"]))
    totals = {col: round(sum(r["values"][col] for r in out_rows), 2) for col in columns}
    return {"config": {**c, "from": start.isoformat(), "to": end.isoformat(), "metrics": metrics},
            "columns": [{"metric": col, "unit": "GB" if units.get(col) == "bytes" else (units.get(col) or ""), "location": location_of(col)} for col in columns],
            "rows": out_rows, "detail": detail, "totals": totals,
            "grand_total_gb": round(sum(r["total_gb"] or 0 for r in out_rows), 2), "available": avail}


def to_xlsx(rep: dict, title: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    c = rep["config"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "שימוש"
    ws.sheet_view.rightToLeft = True
    calc = {"last": "יום אחרון בתקופה", "max": "מקסימום בתקופה", "avg": "ממוצע בתקופה"}[c["calc"]]
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"תקופה: {c['from']} – {c['to']} · חישוב: {calc} · נפחים ב-GB · הופק {datetime.now().strftime('%d/%m/%Y %H:%M')}"])
    ws.append([])
    if c["layout"] == "pivot":
        head = ["שם", "סוג", "שותף"] + [f"{col['metric']} ({col['unit']})" if col["unit"] else col["metric"] for col in rep["columns"]]
        if c.get("total_column"):
            head.append('סה"כ GB')
        ws.append(head)
        hdr = ws.max_row
        for r in rep["rows"]:
            line = [r["tenant"], r["kind"], r["partner"]] + [r["values"][col["metric"]] for col in rep["columns"]]
            if c.get("total_column"):
                line.append(r["total_gb"])
            ws.append(line)
        tot = ['סה"כ', "", ""] + [rep["totals"][col["metric"]] for col in rep["columns"]] + ([rep["grand_total_gb"]] if c.get("total_column") else [])
        ws.append(tot)
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    else:
        ws.append(["שם", "סוג", "שותף", "מדד", "Edition", "מיקום", "יחידה", "ערך", "ימים", "מיום", "עד יום"])
        hdr = ws.max_row
        for d in rep["detail"]:
            ws.append([d["tenant"], d["kind"], d["partner"], d["metric"], d["edition"], d["location"], d["unit"], d["value"], d["days"], d["first_day"], d["last_day"]])
    for cell in ws[hdr]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(i)].width = 18 if i > 3 else 28
    ws.freeze_panes = ws.cell(hdr + 1, 2)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(rep: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    c = rep["config"]
    if c["layout"] == "pivot":
        w.writerow(["Name", "Type", "Partner"] + [f"{col['metric']} ({col['unit']})" for col in rep["columns"]] + (["Total GB"] if c.get("total_column") else []))
        for r in rep["rows"]:
            w.writerow([r["tenant"], r["kind"], r["partner"]] + [r["values"][col["metric"]] for col in rep["columns"]] + ([r["total_gb"]] if c.get("total_column") else []))
    else:
        w.writerow(["Name", "Type", "Partner", "Metric", "Edition", "Location", "Unit", "Value", "Days", "From", "To"])
        for d in rep["detail"]:
            w.writerow([d["tenant"], d["kind"], d["partner"], d["metric"], d["edition"], d["location"], d["unit"], d["value"], d["days"], d["first_day"], d["last_day"]])
    return ("﻿" + buf.getvalue()).encode("utf-8")
