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
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import (AcrBillingImport, AcrInfra, AcrInvoiceLine, AcrSku, AcrTenant, AcrUsage, AcrUsageHistory)
from app.utils.spreadsheet import safe_row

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


def storage_type(infra_name: Optional[str]) -> Optional[str]:
    """Acronis's «Location» column: where the cloud storage is (an infra on Azure or Acronis's own); None = local."""
    if not infra_name:
        return None
    return "Microsoft Azure" if "azure" in infra_name.lower() else "Acronis Cloud"


def location_of(metric: str) -> Optional[str]:
    m = LOCATION_RE.match(metric or "")
    return m.group(1) if m else None


def combined(metric: str) -> str:
    """«Cloud Storage (<location>) used - Total» → «Cloud Storage used - Total» (all locations together)."""
    m = LOCATION_RE.match(metric or "")
    return f"Cloud Storage used - {m.group(2)}" if m else metric


# ---------- API → history ----------

async def snapshot_api(db: AsyncSession, day: date, conn_id: Optional[int] = None) -> int:
    """Today's usage of one connection's tenants (from the synced acr_usages) into the history; replaces that
    connection's rows of the same day (source_key «api:<connection>» — two accounts may have the same paths, e.g. roots
    with the same name)."""
    tq, uq = select(AcrTenant), select(AcrUsage)
    if conn_id is not None:
        tq, uq = tq.where(AcrTenant.connection_id == conn_id), uq.where(AcrUsage.connection_id == conn_id)
    src = f"api:{conn_id}" if conn_id is not None else "api"
    tenants = {t.uuid: t for t in (await db.execute(tq)).scalars().all()}
    infra = dict((await db.execute(select(AcrInfra.id, AcrInfra.name))).all())

    def partner_of(t: AcrTenant) -> Optional[str]:
        cur, seen = t, set()
        while cur is not None and cur.uuid not in seen:
            seen.add(cur.uuid)
            if cur.kind == "partner":
                return cur.name
            cur = tenants.get(cur.parent_uuid or "")
        return None

    await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.day == day, AcrUsageHistory.source_key.in_((src, "api"))))
    rows, seen = [], set()
    month_start = day.replace(day=1)
    for u in (await db.execute(uq)).scalars().all():
        t = tenants.get(u.tenant_uuid)
        if not t or not u.value:
            continue
        label = metric_label(u.usage_name or u.name, u.edition, infra.get(u.infra_id or ""), u.unit)
        edition = EDITION.get(u.edition or "", u.edition or "")
        key = (t.uuid, label, edition)
        if key in seen:                 # the same metric twice (another offering item of it): add up
            r = next(r for r in rows if (r["tenant_uuid"], r["metric"], r["edition"]) == key)
            r["value"] += float(u.value)
            r["production"] += float(u.value)
            continue
        seen.add(key)
        rows.append({"day": day, "source": "api", "source_key": src, "tenant_uuid": t.uuid, "tenant_path": t.path or t.name,
                     "tenant_name": t.name, "tenant_kind": "root" if not t.parent_uuid or t.parent_uuid not in tenants else t.kind,
                     "partner": partner_of(t), "service": "Cyber Protection",
                     "edition": edition, "metric": label, "location": location_of(label), "unit": u.unit, "value": float(u.value),
                     "storage_type": storage_type(infra.get(u.infra_id or "")), "period_begin": u.range_start.date() if u.range_start else month_start,
                     "quota": float(u.quota) if u.quota else None, "production": float(u.value), "trial": 0.0})
    # derived Class 1 / Class 2 per tenant, location and edition (the API has no such usage names)
    totals: dict = defaultdict(float)
    class1: dict = defaultdict(float)
    for u in (await db.execute(uq)).scalars().all():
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
        base = {"day": day, "source": "api", "source_key": src, "tenant_uuid": uid, "tenant_path": t.path or t.name, "tenant_name": t.name,
                "tenant_kind": "root" if not t.parent_uuid or t.parent_uuid not in tenants else t.kind, "partner": partner_of(t),
                "service": "Cyber Protection", "edition": EDITION.get(ed or "", ed or ""), "location": loc, "unit": "bytes",
                "storage_type": storage_type(loc), "period_begin": month_start, "quota": None, "trial": 0.0}
        c1 = class1.get((uid, infra_id, ed), 0.0)
        for label, v in ((f"Cloud Storage ({loc}) used - Class 1", c1), (f"Cloud Storage ({loc}) used - Class 2", max(0.0, total - c1))):
            if v and (uid, label, base["edition"]) not in seen:
                seen.add((uid, label, base["edition"]))
                rows.append({**base, "metric": label, "value": v, "production": v})
    for i in range(0, len(rows), 1000):
        await db.execute(AcrUsageHistory.__table__.insert(), rows[i:i + 1000])
    await relink_csv(db)
    return len(rows)


async def relink_csv(db: AsyncSession) -> int:
    """Rows of uploaded CSVs → the tenant the API sync knows (same partner / customer name), so one partner is one row
    in the report whatever the source. CSV paths are «/Partner» or «/Partner/Customer»; unknown ones stay as they are."""
    tenants = (await db.execute(select(AcrTenant).where(AcrTenant.kind.in_(("partner", "customer", "folder", "unit"))))).scalars().all()
    by_name: dict = defaultdict(list)
    by_uuid = {t.uuid: t for t in (await db.execute(select(AcrTenant))).scalars().all()}
    for t in tenants:
        by_name[(t.name or "").strip().lower()].append(t)

    def partner_name(t):
        cur, seen = t, set()
        while cur is not None and cur.uuid not in seen:
            seen.add(cur.uuid)
            if cur.kind == "partner":
                return cur.name
            cur = by_uuid.get(cur.parent_uuid or "")
        return None
    pairs = (await db.execute(select(AcrUsageHistory.tenant_path, AcrUsageHistory.tenant_kind).where(AcrUsageHistory.source == "csv",
                                                                                                     AcrUsageHistory.tenant_path.like("/%")).distinct())).all()
    by_path: dict = defaultdict(list)
    for t in tenants:
        by_path[(t.path or "").strip().lower()].append(t)
    changed = 0
    for path, kind in pairs:
        parts = [p for p in path.split("/") if p]
        if not parts or kind == "root":
            continue
        exact = by_path.get(" / ".join(parts).lower(), [])
        cands = exact if len(exact) == 1 else [t for t in by_name.get(parts[-1].strip().lower(), []) if t.kind == kind or kind not in ("partner", "customer")]
        if len(parts) > 1:      # a customer: under the partner of the same name
            cands = [t for t in cands if f"/ {parts[0]} /".lower() in f"/ {t.path} /".lower()] or cands
        if len(cands) != 1:
            continue
        t = cands[0]
        res = await db.execute(AcrUsageHistory.__table__.update().where(AcrUsageHistory.source == "csv", AcrUsageHistory.tenant_path == path)
                               .values(tenant_uuid=t.uuid, tenant_path=t.path or t.name, tenant_name=t.name,
                                       tenant_kind="root" if not t.parent_uuid or t.parent_uuid not in by_uuid else t.kind,
                                       partner=partner_name(t)))
        changed += res.rowcount or 0
    return changed


# ---------- Acronis «Current usage» CSV → history ----------

def _num(v) -> Optional[float]:
    """A number of the report, None for «Unlimited» / «N/A» / empty."""
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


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
    # «Current usage»: Valid for; «Summary for period»: the end of «Reporting period» (its values are the end-of-period ones)
    period = meta.get("Reporting period") or ""
    day_text = meta.get("Valid for") or (period.split(" - ")[-1].strip() if " - " in period else "") or meta.get("Date of report generation") or ""
    try:
        day = date.fromisoformat(day_text[:10])
    except ValueError:
        raise BillingFileError("לא נמצא תאריך הדוח («Valid for» / «Reporting period») בראש הקובץ")
    period_start = _d(period.split(" - ")[0].strip()) if " - " in period else None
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
        k = GB if unit == "GB" else 1
        metric = (r.get("Metric name") or "").strip()
        kind = (r.get("Type") or "").strip().lower() or None
        out.append({"tenant_path": path, "tenant_name": parts[-1] if parts else path, "tenant_kind": kind,
                    "partner": (parts[-1] if kind == "partner" else parts[-2] if len(parts) > 1 else None) if parts else None,
                    "service": (r.get("Service name") or "").strip() or None,
                    "edition": (r.get("Edition") or "").strip(), "metric": metric, "location": location_of(metric),
                    "unit": "bytes" if unit == "GB" else (unit.lower() or "quantity"), "value": value * k,
                    "sku": (r.get("SKU") or "").strip()[:40] or None,
                    "storage_type": (r.get("Location") or "").strip()[:60] or None,
                    "period_begin": _d((r.get("Beginning of the billing period") or "").strip()) or period_start,
                    "quota": (q * k if (q := _num(r.get("Quota"))) is not None else None),
                    "production": (p * k if (p := _num(r.get("Production usage"))) is not None else value * k),
                    "trial": (t * k if (t := _num(r.get("Trial usage"))) is not None else 0.0)})
    return {"account": meta.get("Tenant name"), "day": day, "rows": out}


async def import_usage_csv(db: AsyncSession, filename: str, data: bytes, user: str, account: Optional[str] = None,
                           replaces: Optional[str] = None) -> AcrBillingImport:
    """`account` (the connection's name for reports fetched from Acronis) is what a later file of the same day replaces —
    two accounts may have the same name; `replaces` — a LIKE pattern of earlier accounts it replaces too (the connection
    id, so renaming a connection does not leave its old file beside the new one)."""
    parsed = parse_usage_csv(data)
    if account:
        parsed["account"] = account
    # our own account(s) — the root of a connection — are not a partner we bill
    from app.models.acronis import AcronisSettings
    own = {(n or "").strip().lower() for n in (await db.execute(select(AcronisSettings.tenant_name))).scalars().all() if n}
    for r in parsed["rows"]:
        parts = [p for p in r["tenant_path"].split("/") if p]
        if len(parts) == 1 and parts[0].strip().lower() in own:
            r["tenant_kind"] = "root"
    for r in parsed["rows"]:
        for f in ("sku", "storage_type", "period_begin", "quota", "production", "trial"):
            r.setdefault(f, None)
    if not parsed["rows"]:
        raise BillingFileError("לא נמצאו שורות שימוש בקובץ")
    # the same account and day again → the new file replaces the old one
    from sqlalchemy import or_
    same = AcrBillingImport.account == parsed["account"]
    if replaces:
        same = or_(same, AcrBillingImport.account.like(replaces))
    for old in (await db.execute(select(AcrBillingImport).where(AcrBillingImport.kind == "usage", same,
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
            for f in ("value", "production", "trial"):
                merged[key][f] = (merged[key].get(f) or 0.0) + (r.get(f) or 0.0)
        else:
            merged[key] = {**r, "day": parsed["day"], "source": "csv", "source_key": f"csv:{imp.id}"}
    vals = list(merged.values())
    for i in range(0, len(vals), 1000):
        await db.execute(AcrUsageHistory.__table__.insert(), vals[i:i + 1000])
    await relink_csv(db)
    if any(r.get("sku") for r in vals):
        await db.flush()
        await rebuild_skus(db)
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
    # SKUs that Acronis reports show for a metric (usage reports with SKUs) but no invoice line has yet
    for sku, metric, edition in (await db.execute(select(AcrUsageHistory.sku, AcrUsageHistory.metric, AcrUsageHistory.edition)
                                                  .where(AcrUsageHistory.sku.isnot(None)).distinct())).all():
        if sku not in latest:
            latest[sku] = None
            db.add(AcrSku(sku=sku, description=metric[:300], unit_type=edition or None, lines=0, note=notes.get(sku)))


# ---------- the usage report ----------

DEFAULT_CONFIG = {"level": "partner", "calc": "last", "layout": "pivot", "combine_locations": False, "hide_zero": True,
                  "metrics": [], "tenants": [], "total_column": True}


def value_out(v: float, unit: Optional[str]) -> float:
    return round(v / GB, 2) if unit == "bytes" else round(v, 2)


async def synced_cond(db: AsyncSession):
    """The usage report is built ONLY from reports fetched from Acronis («טעינה מ-Acronis», by hand or automatic) — owner 2026-11-02:
    no API snapshots, no hand-uploaded files. The history rows of those imports are `csv:<import id>`."""
    from app.models.acronis import AcrRemoteReport
    ids = (await db.execute(select(AcrRemoteReport.import_id).where(AcrRemoteReport.status == "imported", AcrRemoteReport.import_id.isnot(None)))).scalars().all()
    return AcrUsageHistory.source_key.in_([f"csv:{i}" for i in ids] or ["csv:none"])


async def available(db: AsyncSession, start: date, end: date, level: str, sources: Optional[list] = None) -> dict:
    """What the period has: metrics (with how many tenants), tenants, days with data (only reports fetched from Acronis)."""
    cond = await synced_cond(db)
    q = select(AcrUsageHistory.metric, AcrUsageHistory.unit, func.count(func.distinct(AcrUsageHistory.tenant_path))) \
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond)
    if level != "all":
        q = q.where(AcrUsageHistory.tenant_kind == level)
    # the SKUs Acronis's report gives a metric in this period, per edition, with our cost. «billed» = one of them has a price —
    # that is what Acronis charges for (Class 2, servers, VMs …); a SKU without a price in the price list and the invoices
    # (Acronis's «C…» items) is not charged; a metric without a SKU (Total, Local, the breakdowns) is information only
    from app.services.acronis import finance
    pricing = await finance.pricing_for(db, end.replace(day=1))
    sku_rows = (await db.execute(select(AcrUsageHistory.metric, AcrUsageHistory.edition, AcrUsageHistory.sku).where(
        AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond, AcrUsageHistory.sku.isnot(None)).distinct())).all()
    skus: dict = defaultdict(list)
    for m, e, s in sorted(sku_rows, key=lambda x: (x[0], x[1] or "", x[2])):
        skus[m].append({"sku": s, "edition": e or "", "name": pricing["names"].get(s), "price": pricing["cost"].get(s)})
    metrics = [{"metric": m, "unit": u, "tenants": n, "default": bool(DEFAULT_METRIC_RE.match(m)), "skus": skus.get(m, []),
                "billed": any(x["price"] is not None for x in skus.get(m, []))}
               for m, u, n in (await db.execute(q.group_by(AcrUsageHistory.metric, AcrUsageHistory.unit))).all()]
    metrics.sort(key=lambda m: (not m["default"], m["unit"] != "bytes", not m["metric"].startswith("Local"), m["metric"]))
    tq = select(AcrUsageHistory.tenant_path, AcrUsageHistory.tenant_name, AcrUsageHistory.tenant_kind, AcrUsageHistory.partner) \
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond).distinct()
    tenants = [{"path": p, "name": n, "kind": k, "partner": pa} for p, n, k, pa in (await db.execute(tq)).all()]
    days = [{"source": s, "days": c, "first": f.isoformat(), "last": l.isoformat()} for s, c, f, l in (await db.execute(
        select(AcrUsageHistory.source, func.count(func.distinct(AcrUsageHistory.day)), func.min(AcrUsageHistory.day), func.max(AcrUsageHistory.day))
        .where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond).group_by(AcrUsageHistory.source))).all()]
    return {"metrics": metrics, "tenants": sorted(tenants, key=lambda t: (t["kind"] != "partner", t["path"])), "coverage": days,
            "price_tier": pricing["tier"]}


async def report(db: AsyncSession, cfg: dict, sale: bool = False) -> dict:
    """`sale` — the reader may see our price to customers (`acronis.finance`); otherwise those columns are dropped."""
    c = {**DEFAULT_CONFIG, **{k: v for k, v in cfg.items() if v is not None}}
    start, end = date.fromisoformat(c["from"]), date.fromisoformat(c["to"])
    if end < start:
        start, end = end, start
    cond = await synced_cond(db)
    avail = await available(db, start, end, c["level"])
    metrics = c["metrics"] or [m["metric"] for m in avail["metrics"] if m["default"]]
    q = select(AcrUsageHistory).where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond,
                                      AcrUsageHistory.metric.in_(metrics))
    if c["level"] != "all":
        q = q.where(AcrUsageHistory.tenant_kind == c["level"])
    if c["tenants"]:
        q = q.where(AcrUsageHistory.tenant_path.in_(c["tenants"]))
    rows = (await db.execute(q.order_by(AcrUsageHistory.id))).scalars().all()
    # the same tenant / metric / day from two sources: one value. A file or report from Acronis (csv) beats our API snapshot — the
    # snapshot is a live counter, Acronis's report is the closed day (owner 2026-11-02: 7034.56 vs 7041.09); among the same kind the latest loaded
    rows.sort(key=lambda r: (r.source == "csv", r.id))
    rows = list({(r.tenant_path, r.metric, r.edition, r.day): r for r in rows}.values())

    # per tenant / metric: the value of each day (locations added up per day when combined), and the other report columns
    series: dict = defaultdict(lambda: defaultdict(float))
    prod: dict = defaultdict(lambda: defaultdict(float))
    trial: dict = defaultdict(lambda: defaultdict(float))
    quota: dict = defaultdict(dict)                    # key → day → quota (None = unlimited somewhere)
    stype: dict = defaultdict(lambda: defaultdict(set))
    begin: dict = defaultdict(dict)
    skus: dict = defaultdict(lambda: defaultdict(set))
    info: dict = {}
    units: dict = {}
    for r in rows:
        col = combined(r.metric) if c["combine_locations"] else r.metric
        key = (r.tenant_path, col, r.edition)
        series[key][r.day] += r.value
        prod[key][r.day] += r.production if r.production is not None else r.value
        trial[key][r.day] += r.trial or 0.0
        q = quota[key]
        q[r.day] = None if (r.quota is None or (r.day in q and q[r.day] is None)) else (q.get(r.day) or 0.0) + r.quota
        if r.storage_type:
            stype[key][r.day].add(r.storage_type)
        if r.period_begin:
            begin[key][r.day] = r.period_begin
        if r.sku:
            skus[key][r.day].add(r.sku)
        info[r.tenant_path] = {"tenant": r.tenant_name, "path": r.tenant_path, "kind": r.tenant_kind, "partner": r.partner}
        units[col] = r.unit

    # Acronis invoices a partner's END customers apart, each line rounded (docs/acronis/FINANCE.md) — so a partner's amount is the sum
    # of its customers' lines, not its own quantity × price: the customers' production usage per partner row
    from app.services.acronis import finance
    kids: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))      # partner key → customer path → day → production
    # (our own account — kind «root» — is above everybody, whatever form its path has)
    parents = {p: ([] if i["kind"] == "root" else [x.lower() for x in finance.path_parts(p)[0]]) for p, i in info.items() if i["kind"] in ("partner", "root")}
    if parents:
        kq = select(AcrUsageHistory).where(AcrUsageHistory.day >= start, AcrUsageHistory.day <= end, cond, AcrUsageHistory.metric.in_(metrics),
                                           AcrUsageHistory.tenant_kind == "customer", AcrUsageHistory.sku.isnot(None))
        krows = sorted((await db.execute(kq)).scalars().all(), key=lambda r: (r.source == "csv", r.id))
        for r in {(r.tenant_path, r.metric, r.edition, r.day): r for r in krows}.values():
            mine = [x.lower() for x in finance.path_parts(r.tenant_path)[0]]
            col = combined(r.metric) if c["combine_locations"] else r.metric
            for p, pp in parents.items():
                if len(mine) > len(pp) and mine[:len(pp)] == pp:
                    kids[(p, col, r.edition)][r.tenant_path][r.day] += r.production if r.production is not None else r.value

    def calc(days: dict) -> tuple[float, int]:
        if not days:
            return 0.0, 0
        if c["calc"] == "max":
            return max(days.values()), len(days)
        if c["calc"] == "avg":
            return sum(days.values()) / len(days), len(days)
        return days[max(days)], len(days)

    # SKU and price (owner 2026-11-14): the SKU Acronis's report gives the metric, our cost at the tier of the period's month
    # (docs/acronis/FINANCE.md — the price list, else the last invoice) and, for who may see it, our price to customers
    pricing = await finance.pricing_for(db, end.replace(day=1))

    def priced(sku: Optional[str], qty: float, prices: dict) -> tuple:
        p = prices.get(sku) if sku else None
        return p, finance.money(qty, p)

    def at_parent(parent: dict, days: dict) -> float:
        """A customer's value by the period rule, on the day(s) its partner's value is taken from."""
        if c["calc"] == "avg":
            return sum(days.get(d, 0.0) for d in parent) / len(parent)
        return days.get(max(parent, key=parent.get) if c["calc"] == "max" else max(parent), 0.0)

    def extras(key, unit) -> dict:
        """Acronis's report columns of one tenant / metric: production / trial by the period rule, the rest of the last day."""
        last = max(series[key])
        q = quota[key].get(last)
        sk = sorted(skus[key].get(last) or [])
        one = sk[0] if len(sk) == 1 else None
        qty = value_out(calc(prod[key])[0], unit)            # Acronis charges the production usage (not the trial)
        price, amount = priced(one, qty, pricing["cost"])
        parts = None
        if price is not None and kids.get(key):               # a partner: a line per end customer, as on Acronis's invoice
            parts = [{"name": finance.path_parts(p)[0][-1], "edition": key[2], "sku": one, "qty": q, "amount": finance.money(q, price)}
                     for p, days in sorted(kids[key].items()) if (q := value_out(at_parent(prod[key], days), unit))]
            amount = round(sum(x["amount"] for x in parts), 2)
        out = {"parts": parts, "storage_type": ", ".join(sorted(stype[key].get(last) or [])) or None,
               "period_begin": begin[key][last].isoformat() if last in begin[key] else None,
               "quota": value_out(q, unit) if q is not None else None,
               "production": value_out(calc(prod[key])[0], unit), "trial": value_out(calc(trial[key])[0], unit),
               "sku": ", ".join(sk) or None, "price": price, "amount": amount}
        if sale:
            out["sale_price"], out["sale_amount"] = priced(one, qty, pricing["sale"])
        return out

    values: dict = defaultdict(lambda: defaultdict(float))
    extra: dict = defaultdict(dict)
    detail = []
    for key, days in series.items():
        path, col, edition = key
        v, n = calc(days)
        values[path][col] += v            # editions of the same metric add up in the pivot
        x = extras(key, units[col])
        if col in extra[path]:            # another edition of it
            e = extra[path][col]
            for f in ("production", "trial"):
                e[f] = round(e[f] + x[f], 2)
            e["quota"] = None if e["quota"] is None or x["quota"] is None else round(e["quota"] + x["quota"], 2)
            e["sku"] = ", ".join(sorted({*(e["sku"] or "").split(", "), *(x["sku"] or "").split(", ")} - {""})) or None
            e["parts"] = ((e["parts"] or []) + (x["parts"] or [])) or None
            for p, a in (("price", "amount"), ("sale_price", "sale_amount")):
                if a in e:
                    e[p] = e[p] if e[p] == x.get(p) else None          # two editions at different prices: no one price
                    e[a] = round((e[a] or 0) + (x.get(a) or 0), 2) if e[a] is not None or x.get(a) is not None else None
            e["storage_type"] = ", ".join(sorted({*(e["storage_type"] or "").split(", "), *(x["storage_type"] or "").split(", ")} - {""})) or None
        else:
            extra[path][col] = dict(x)
        detail.append({**info[path], "metric": col, "edition": edition, "location": location_of(col), "unit": "GB" if units[col] == "bytes" else units[col],
                       "value": value_out(v, units[col]), "days": n, "first_day": min(days).isoformat(), "last_day": max(days).isoformat(), **x})
    present = {col for (_, col, _) in series}
    wanted = [combined(m) if c["combine_locations"] else m for m in metrics]     # the order the user chose
    columns = [col for col in dict.fromkeys(wanted) if col in present]
    out_rows = []
    for path, vals in values.items():
        row = {**info[path], "values": {col: value_out(vals.get(col, 0.0), units.get(col)) for col in columns},
               "extra": {col: extra[path][col] for col in columns if col in extra[path]}}
        gb_cols = [col for col in columns if units.get(col) == "bytes"]
        row["total_gb"] = round(sum(row["values"][col] for col in gb_cols), 2) if gb_cols else None
        if c["hide_zero"] and not any(row["values"].values()):
            continue
        out_rows.append(row)
    out_rows.sort(key=lambda r: ({"partner": 0, "customer": 1}.get(r["kind"], 2), r["path"]))
    if c["hide_zero"]:
        detail = [d for d in detail if d["value"]]
    detail.sort(key=lambda d: (d["kind"] != "partner", d["path"], d["metric"]))
    # «הכול» shows a partner and its customers (and our own account): the totals count everything once, the way we are charged and
    # charge — our direct customers and partners. A customer below a partner of the report, and our own account beside other
    # rows, are `nested` and left out of the totals
    shown = {r["path"]: [x.lower() for x in finance.path_parts(r["path"])[0]] for r in out_rows}
    tops = [(p, parents[p]) for p in shown if p in parents and info[p]["kind"] == "partner"]
    nested = {p for p, mine in shown.items() if (info[p]["kind"] == "root" and len(shown) > 1) or any(
        q != p and len(mine) > len(pp) and mine[:len(pp)] == pp for q, pp in tops)}
    for r in out_rows:
        r["nested"] = r["path"] in nested
    for d in detail:
        d["nested"] = d["path"] in nested
    once = [r for r in out_rows if not r["nested"]]
    totals = {col: round(sum(r["values"][col] for r in once), 2) for col in columns}
    c["extra_columns"] = [k for k in EXTRA_COLUMNS if k in (c.get("extra_columns") or []) and (sale or k not in SALE_COLUMNS)]
    # the whole report in money: every tenant / metric / edition line priced (the rows of the table, before merging editions)
    keys_money = [a for a in ("amount", "sale_amount") if sale or a == "amount"]
    lines_once = [d for d in detail if not d["nested"]]
    money = {a: (round(sum(d.get(a) or 0 for d in lines_once), 2) if any(d.get(a) is not None for d in lines_once) else None)
             for a in keys_money}                                            # None = no line of the report has a price
    money_totals = {col: {a: (round(sum(v), 2) if (v := [d[a] for d in lines_once if d["metric"] == col and d.get(a) is not None]) else None)
                          for a in keys_money} for col in columns}
    return {"config": {**c, "from": start.isoformat(), "to": end.isoformat(), "metrics": metrics},
            "columns": [{"metric": col, "unit": "GB" if units.get(col) == "bytes" else (units.get(col) or ""), "location": location_of(col)} for col in columns],
            "rows": out_rows, "detail": detail, "totals": totals,
            "grand_total_gb": round(sum(r["total_gb"] or 0 for r in once), 2), "available": avail,
            "money": money, "money_totals": money_totals, "price_tier": pricing["tier"], "price_list": pricing["cost_list"],
            "sale_list": pricing["sale_list"] if sale else None,
            "no_data": not out_rows, "missing": await missing_months(db, start, end)}


# the other columns of Acronis's «Current usage» report that can be added (in this order); «Total usage» is the value
EXTRA_COLUMNS = {"storage_type": "Location", "unit": "Metric unit", "period_begin": "Beginning of the billing period",
                 "quota": "Quota", "production": "Production usage", "trial": "Trial usage",
                 "sku": "SKU", "price": "מחיר Acronis ($)", "amount": "סכום Acronis ($)",
                 "sale_price": "מחיר ללקוח ($)", "sale_amount": "סכום ללקוח ($)", "total": "Total usage"}
PIVOT_EXTRAS = ("storage_type", "period_begin", "quota", "production", "trial", "sku", "price", "amount", "sale_price", "sale_amount")
SALE_COLUMNS = ("sale_price", "sale_amount")         # only for who has acronis.finance


def _cell(d: dict, k: str, unit: str = ""):
    if k == "unit":
        return unit
    v = d.get(k)
    return "Unlimited" if k == "quota" and v is None else v


def _detail_columns(c: dict) -> tuple[list, list]:
    """«Row per metric»: like Acronis's report when its columns are chosen (Location … Total usage), else the short form."""
    ex = c.get("extra_columns") or []
    keys = ["tenant", "kind", "partner", "metric", "edition", "location"] + [k for k in EXTRA_COLUMNS if k in ex and k != "total"]
    keys += ["value"] + (["unit"] if "unit" not in ex else []) + ["days", "first_day", "last_day"]
    names = {"tenant": "שם", "kind": "סוג", "partner": "שותף", "metric": "מדד", "edition": "Edition", "location": "מיקום אחסון",
             "value": "Total usage" if ex else "ערך", "unit": "יחידה" if "unit" not in ex else "Metric unit", "days": "ימים", "first_day": "מיום", "last_day": "עד יום",
             **{k: v for k, v in EXTRA_COLUMNS.items() if k not in ("total", "unit")}}
    return [names[k] for k in keys], keys


def _detail_line(d: dict, keys: list) -> list:
    return [_cell(d, k, d["unit"]) if k in EXTRA_COLUMNS else d.get(k) for k in keys]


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
    ws.append(safe_row([title]))
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(safe_row([f"תקופה: {c['from']} – {c['to']} · חישוב: {calc} · נפחים ב-GB · הופק {datetime.now().strftime('%d/%m/%Y %H:%M')}"]))
    ws.append([])
    if c["layout"] == "pivot":
        px = [k for k in c.get("extra_columns") or [] if k in PIVOT_EXTRAS]
        head = ["שם", "סוג", "שותף"]
        for col in rep["columns"]:
            head.append(f"{col['metric']} ({col['unit']})" if col["unit"] else col["metric"])
            head += [f"{col['metric']} · {EXTRA_COLUMNS[k]}" for k in px]
        if c.get("total_column"):
            head.append('סה"כ GB')
        ws.append(safe_row(head))
        hdr = ws.max_row
        for r in rep["rows"]:
            line = [r["tenant"], r["kind"], r["partner"]]
            for col in rep["columns"]:
                line.append(r["values"][col["metric"]])
                line += [_cell(r["extra"].get(col["metric"]) or {}, k) for k in px]
            if c.get("total_column"):
                line.append(r["total_gb"])
            ws.append(safe_row(line))
        tot = ['סה"כ', "", ""]
        for col in rep["columns"]:
            tot += [rep["totals"][col["metric"]]] + [""] * len(px)
        tot += [rep["grand_total_gb"]] if c.get("total_column") else []
        ws.append(safe_row(tot))
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    else:
        head, keys = _detail_columns(c)
        ws.append(safe_row(head))
        hdr = ws.max_row
        for d in rep["detail"]:
            ws.append(safe_row(_detail_line(d, keys)))
    money = rep.get("money") or {}
    ex = c.get("extra_columns") or []
    lines = [(f"סכום Acronis ($){' · ' + rep['price_tier'] if rep.get('price_tier') else ''}", money.get("amount")) if "amount" in ex else None,
             ("סכום ללקוח ($)", money.get("sale_amount")) if "sale_amount" in ex else None]
    if any(lines):
        ws.append([])
        for line in filter(None, lines):
            ws.append(safe_row(list(line)))
            ws.cell(ws.max_row, 1).font = Font(bold=True)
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
        px = [k for k in c.get("extra_columns") or [] if k in PIVOT_EXTRAS]
        head = ["Name", "Type", "Partner"]
        for col in rep["columns"]:
            head += [f"{col['metric']} ({col['unit']})"] + [f"{col['metric']} · {EXTRA_COLUMNS[k]}" for k in px]
        w.writerow(safe_row(head + (["Total GB"] if c.get("total_column") else [])))
        for r in rep["rows"]:
            line = [r["tenant"], r["kind"], r["partner"]]
            for col in rep["columns"]:
                line += [r["values"][col["metric"]]] + [_cell(r["extra"].get(col["metric"]) or {}, k) for k in px]
            w.writerow(safe_row(line + ([r["total_gb"]] if c.get("total_column") else [])))
    else:
        head, keys = _detail_columns(c)
        w.writerow(safe_row(head))
        for d in rep["detail"]:
            w.writerow(safe_row(_detail_line(d, keys)))
    return ("﻿" + buf.getvalue()).encode("utf-8")



# ---------- usage reports of past periods, created in Acronis (owner's permission 2026-10-07) ----------

def month_bounds(month: str) -> tuple[date, date]:
    y, m = (int(x) for x in month.split("-"))
    start = date(y, m, 1)
    end = date(y + (m == 12), m % 12 + 1, 1)
    from datetime import timedelta
    return start, end - timedelta(days=1)


def last_closed_day(now: Optional[datetime] = None) -> date:
    """The latest day a report may ask Acronis for: yesterday by the owner's (Israel) date. The owner's schedule (05:00) assumes
    Acronis has closed yesterday by then (2026-11-02); a report is made once per period, so never today."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    return (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Jerusalem")).date() - timedelta(days=1)


async def missing_months(db: AsyncSession, start: date, end: date) -> list:
    """Months of the period with no report fetched from Acronis, per enabled connection — the usage report offers «סנכרון עכשיו» for them
    (owner 2026-11-02). A month that has not got a closed day yet is not asked for."""
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis.store import connections
    closed = last_closed_day()
    have = {(j.connection_id, j.period_start) for j in (await db.execute(select(AcrRemoteReport).where(AcrRemoteReport.status == "imported"))).scalars().all()}
    out, m = [], start.replace(day=1)
    while m <= min(end, closed):
        for c in await connections(db):
            if c.enabled and c.tenant_id and (c.id, m) not in have:
                out.append({"month": f"{m:%Y-%m}", "connection_id": c.id, "connection": c.name})
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out


async def module_status(db: AsyncSession, sale: bool = False) -> dict:
    """What «חיוב ושימוש» stands on, for the strip above its tabs (our copy only): the last usage report fetched per connection
    and whether the last closed month is there, the last Acronis invoice, the price lists in force (ours to customers only for
    who may see finance)."""
    from datetime import timedelta
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis import finance
    from app.services.acronis.store import connections
    closed = last_closed_day()
    prev_end = closed.replace(day=1) - timedelta(days=1)
    month = prev_end.replace(day=1)                                  # the last month that is closed whole
    jobs = (await db.execute(select(AcrRemoteReport).where(AcrRemoteReport.status == "imported"))).scalars().all()
    reports = []
    for c in await connections(db):
        if not (c.enabled and c.tenant_id):
            continue
        mine = [j for j in jobs if j.connection_id == c.id]
        last = max(mine, key=lambda j: j.period_end, default=None)
        reports.append({"connection_id": c.id, "connection": c.name, "last": f"{last.period_start:%Y-%m}" if last else None,
                        "last_end": last.period_end.isoformat() if last else None,
                        "has_month": any(j.period_start == month and j.period_end >= prev_end for j in mine)})
    inv = (await db.execute(select(AcrBillingImport).where(AcrBillingImport.kind == "invoice").order_by(AcrBillingImport.period_day.desc()).limit(1))).scalars().first()
    pr = await finance.pricing_for(db, month)
    return {"month": f"{month:%Y-%m}", "reports": reports,
            "invoice": {"date": inv.period_day.isoformat() if inv.period_day else None, "filename": inv.filename, "rows": inv.rows,
                        "for_month": bool(inv.period_day and inv.period_day.replace(day=1) == month)} if inv else None,
            "tier": pr["tier"], "cost_list": pr["cost_list"], "sale_list": pr["sale_list"] if sale else None, "finance": sale}


async def queue_report_jobs(db: AsyncSession, items: list, user: str, refresh: bool = False) -> list:
    """AcrRemoteReport rows to run: items are (connection id, period start, period end). A period is created in Acronis once
    (unique per connection / kind / period); an imported one is skipped unless `refresh`, one in progress too."""
    from datetime import timedelta
    from app.models.acronis import AcrRemoteReport
    ids = []
    for conn_id, start, end in items:
        job = (await db.execute(select(AcrRemoteReport).where(AcrRemoteReport.connection_id == conn_id, AcrRemoteReport.kind == "usage_summary",
                                                             AcrRemoteReport.period_start == start, AcrRemoteReport.period_end == end))).scalars().first()
        if job and job.status == "imported" and not refresh:
            continue
        if job and job.status in ("queued", "creating", "waiting") and not (
                job.updated_at and (datetime.now(timezone.utc) - job.updated_at) > timedelta(hours=5)):      # not a job lost by a restart
            continue
        if not job:
            job = AcrRemoteReport(connection_id=conn_id, kind="usage_summary", period_start=start, period_end=end)
            db.add(job)
        job.status, job.error, job.requested_by = "queued", None, user
        await db.flush()
        ids.append(job.id)
    await db.commit()
    return ids


def auto_period(today: date, shift_saturday: bool = False, mode: str = "prev_month") -> Optional[tuple]:
    """What the automatic 05:00 run of a connection asks for on `today` (owner 2026-11-02), or None.
    `prev_month` (default): the 1st (and, as a retry, the 2nd and 3rd — an imported period is skipped) asks for the previous month.
    With `shift_saturday`: when the 1st is a Saturday, Friday — the last day of the month — asks for the month so far (to Thursday),
    and the 1st asks again for the whole month: a different period, so each is created once.
    `month_end` (the EU connection, owner 2026-11-02): the LAST day of the month asks for the month so far (to yesterday, the last
    closed day); when the last day is a Saturday, also on Friday (to Thursday) — then Saturday asks again (to Friday)."""
    from datetime import timedelta
    tomorrow = today + timedelta(days=1)
    if mode == "month_end":
        after = tomorrow + timedelta(days=1)
        if tomorrow.day == 1 or (after.day == 1 and tomorrow.weekday() == 5):     # the last day, or the Friday before a Saturday last day
            return today.replace(day=1), today - timedelta(days=1)
        return None
    if today.day <= 3:
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if shift_saturday and tomorrow.day == 1 and tomorrow.weekday() == 5:
        return today.replace(day=1), today - timedelta(days=1)
    return None


AUTO_MODES = ("prev_month", "month_end")


def auto_request(options: Optional[dict], today: date) -> Optional[tuple]:
    """What a connection's `options` (auto_mode / auto_shift_saturday) ask for on `today` — `auto_period` with the stored mode.
    An unknown stored mode is logged and treated as the default (the 1st), never silently."""
    import logging
    o = options or {}
    mode = o.get("auto_mode") or "prev_month"
    if mode not in AUTO_MODES:
        logging.getLogger(__name__).warning("Acronis auto-fetch: unknown auto_mode %r, using prev_month", mode)
        mode = "prev_month"
    return auto_period(today, bool(o.get("auto_shift_saturday")), mode)


GONE_AFTER = 3600       # seconds: a report made earlier than this that Acronis answers 404 for was removed there


def report_gone(job, made_now: bool, now: Optional[datetime] = None) -> bool:
    """Acronis's 404 for the stored files of a report made in an earlier run, an hour or more ago = Acronis removed the report
    (owner's bug 2026-11-14: «לטעון מחדש» of August reused the report of 7 October and waited 4 hours on «ממתין לדוח»).
    A report made in this run, or minutes ago, may still be on its way — that keeps waiting."""
    if made_now or not job.created_at:
        return False
    return ((now or datetime.now(timezone.utc)) - job.created_at).total_seconds() >= GONE_AFTER


REMAKE_EVERY = 24 * 3600     # seconds: at most one new report a day per connection / period, and only for a removed one


def may_remake(job, now: Optional[datetime] = None) -> bool:
    """A new report for the same period (owner 2026-11-14, «да сделай»): only when Acronis removed the previous one (the caller
    checked `report_gone`) and not more than once a day — a report that is removed again tomorrow is made again tomorrow,
    never in a loop."""
    return job.remade_at is None or ((now or datetime.now(timezone.utc)) - job.remade_at).total_seconds() >= REMAKE_EVERY


async def _create_report(db: AsyncSession, client, job, conn) -> None:
    """The one allowed write: a one-time «Summary for period» report saved in Acronis (no e-mail; the client refuses anything else)."""
    from app.services.acronis.client import AcronisError
    job.created_at = datetime.now(timezone.utc)      # = when the report was made in Acronis (`report_gone` counts from it)
    job.status = "creating"
    await db.commit()
    body = {"parameters": {"kind": job.kind, "tenant_id": conn.tenant_id, "level": "all_customers",
                           "period": {"start": job.period_start.isoformat(), "end": job.period_end.isoformat()},
                           "formats": ["csv"], "show_skus": True, "hide_zero_usage": True},
            "schedule": {"type": "once"}, "result_action": "save"}
    job.report_id = (await client.create_usage_report(body)).get("id")
    if not job.report_id:
        raise AcronisError("Acronis לא החזיר מזהה דוח")


async def _report_gone(db: AsyncSession, job_id: int) -> bool:
    """The report is no longer in Acronis and a new one was already made for this period today (`may_remake`): a month loaded
    before goes back to «נטען» with its data (the usage report reads only imported jobs), an unloaded one ends with an error."""
    from app.models.acronis import AcrRemoteReport
    await db.rollback()
    job = await db.get(AcrRemoteReport, job_id)
    imp = await db.get(AcrBillingImport, job.import_id) if job.import_id else None
    when = f"{job.remade_at:%d.%m.%Y %H:%M}" if job.remade_at else ""
    if imp is not None:
        job.status = "imported"
        job.error = (f"הדוח ב-Acronis נמחק, ודוח חדש לתקופה כבר נוצר היום ({when} UTC) — דוח חדש נוצר לכל היותר פעם ביום. "
                     f"הנתונים שנטענו ב-{imp.uploaded_at:%d.%m.%Y} נשארו; אפשר לנסות שוב מחר")
    else:
        job.status = "error"
        job.error = f"הדוח ב-Acronis נמחק, ודוח חדש לתקופה כבר נוצר היום ({when} UTC) — דוח חדש נוצר לכל היותר פעם ביום; נסו שוב מחר"
    await db.commit()
    return False


async def fetch_report(db: AsyncSession, job_id: int, poll_seconds: int = 20, attempts: int = 45, give_up: bool = True) -> bool:
    """One AcrRemoteReport job: create the one-time «Summary for period» report in Acronis (once — an existing report
    id is reused), wait for its stored CSV, download it (GET) and import it like an uploaded file.
    Returns True when the report is still being made in Acronis and `give_up` is False (the task asks again later —
    the EU data centre takes up to an hour, 2026-11-02); with `give_up` the job ends as an error instead."""
    import asyncio
    from app.models.acronis import AcronisSettings, AcrRemoteReport
    from app.services.acronis.client import AcronisError
    from app.services.acronis.store import build_client
    job = await db.get(AcrRemoteReport, job_id)
    conn = await db.get(AcronisSettings, job.connection_id) if job else None
    if not job or not conn:
        return False
    made_now = False
    try:
        if not conn.tenant_id:
            raise AcronisError("החיבור לא נבדק — אין חשבון ראשי")
        client = build_client(conn, "billing-report", job.requested_by)
        if not job.report_id:
            made_now = True
            await _create_report(db, client, job, conn)
        job.status, job.error = "waiting", None
        await db.commit()
        stored = None
        for _ in range(attempts):
            try:
                items = ((await client.get(f"/api/2/reports/{job.report_id}/stored")) or {}).get("items") or []
            except AcronisError as e:
                if e.status == 404 and report_gone(job, made_now):
                    if may_remake(job):          # Acronis removed it: one new report for the period (owner 2026-11-14)
                        job.remakes, job.remade_at = (job.remakes or 0) + 1, datetime.now(timezone.utc)
                        await _create_report(db, client, job, conn)
                        made_now = True
                        job.status, job.error = "waiting", None
                        await db.commit()
                        continue
                    return await _report_gone(db, job_id)
                if give_up:
                    raise
                items = []        # a network blip while the slow EU report is made is not the end of the job: the next check asks again
            csv_items = [x for x in items if x.get("report_format") == "csv"]
            if any(x.get("status") == "failed" for x in csv_items):
                raise AcronisError("Acronis לא הצליח להפיק את הדוח")
            stored = next((x for x in csv_items if x.get("status") == "saved" and x.get("id")), None)
            if stored:
                break
            await asyncio.sleep(poll_seconds)
        if not stored:
            if not give_up:
                return True               # status stays «waiting»; the task comes back
            raise AcronisError("הדוח עוד לא מוכן ב-Acronis — נסו שוב מאוחר יותר")
        data = await client.get_bytes(f"/api/2/reports/{job.report_id}/stored/{stored['id']}")
        imp = await import_usage_csv(db, f"Acronis · {conn.name} · {job.period_start:%Y-%m}.csv", data, job.requested_by or "system",
                                     account=f"{conn.name} (#{conn.id})", replaces=f"% (#{conn.id})")
        job = await db.get(AcrRemoteReport, job_id)
        job.status, job.import_id, job.rows, job.error = "imported", imp.id, imp.rows, None
    except (AcronisError, BillingFileError) as e:
        await db.rollback()
        job = await db.get(AcrRemoteReport, job_id)
        job.status, job.error = "error", str(e)[:500]
    await db.commit()
    return False
