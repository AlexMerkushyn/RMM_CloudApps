"""
Acronis billing (docs/acronis/BILLING.md; services/acronis/billing.py). Reads only the local copy and uploaded files.

GET  /acronis/billing/available           metrics / tenants / days with data in a period            acronis.billing read
POST /acronis/billing/report               the usage report of a period                                read
POST /acronis/billing/report/export        Excel / CSV                                                 read
GET/POST/PUT/DELETE /acronis/billing/views saved report setups                                         write (list: read)
POST /acronis/billing/import               an Acronis «Current usage» CSV or a distributor invoice     write
GET  /acronis/billing/imports, DELETE …/{id}                                                           read / write
GET  /acronis/billing/skus, PUT …/{sku}    the SKU catalog (from invoices) + a note                    read / write
GET  /acronis/billing/invoice/{import_id}  an imported invoice per customer                            read
GET/POST/PUT/DELETE /acronis/billing/tariffs   price lists                                            write (list: read)
GET  /acronis/billing/plans, PUT /plans, DELETE /plans/{id}   how each partner is billed               read / write
POST /acronis/billing/invoices/preview     calculate (nothing saved)                                   read
POST /acronis/billing/invoices             create / recalculate drafts of a period                     write
GET  /acronis/billing/invoices, GET/PUT/DELETE …/{id}, GET /invoices/export                            read / write
"""
import copy
from datetime import date
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.acronis import AcrBillingImport, AcrInvoiceLine, AcrSku, AcrUsageHistory, AcrUsageView
from app.models.user import User
from app.services.acronis import billing
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/acronis/billing", tags=["acronis-billing"])
read = check_permission("acronis.billing", "read")
write = check_permission("acronis.billing", "write")
MAX_FILE = 20 * 1024 * 1024


class ReportIn(BaseModel):
    config: dict
    title: Optional[str] = Field(None, max_length=200)


class ViewIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    config: dict


def _cfg(c: dict) -> dict:
    try:
        date.fromisoformat(c.get("from", "")), date.fromisoformat(c.get("to", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="צריך תקופה (מתאריך ועד תאריך)")
    if c.get("calc", "last") not in ("last", "max", "avg") or c.get("level", "partner") not in ("partner", "customer", "all"):
        raise HTTPException(status_code=422, detail="הגדרות דוח לא תקינות")
    return c


@router.get("/status")
async def status(db: AsyncSession = Depends(get_db), user: User = Depends(check_any_permission(["acronis.billing", "acronis.finance"], "read"))):
    """The data «חיוב ושימוש» stands on: last usage reports, the last invoice, the price lists (ours — only with acronis.finance)."""
    return await billing.module_status(db, sale=user_can(user, "acronis.finance", "read"))


@router.get("/available")
async def available(start: date = Query(..., alias="from"), end: date = Query(..., alias="to"), level: str = "partner",
                    db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await billing.available(db, start, end, level)


@router.post("/report")
async def report(body: ReportIn, db: AsyncSession = Depends(get_db), user: User = Depends(read)):
    return await billing.report(db, _cfg(body.config), sale=user_can(user, "acronis.finance", "read"))


@router.post("/report/export")
async def export(body: ReportIn, fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"), db: AsyncSession = Depends(get_db), user: User = Depends(read)):
    rep = await billing.report(db, _cfg(body.config), sale=user_can(user, "acronis.finance", "read"))
    title = (body.title or "דוח שימוש Acronis").strip()
    name = f"{title} {rep['config']['from']}_{rep['config']['to']}"
    if fmt == "csv":
        return Response(billing.to_csv(rep), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.csv"})
    return Response(billing.to_xlsx(rep, title), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.xlsx"})


@router.get("/views")
async def views(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    rows = (await db.execute(select(AcrUsageView).order_by(AcrUsageView.name))).scalars().all()
    return [{"id": v.id, "name": v.name, "config": v.config, "created_by": v.created_by} for v in rows]


@router.post("/views")
async def view_create(body: ViewIn, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    if (await db.execute(select(AcrUsageView.id).where(AcrUsageView.name == body.name.strip()))).first():
        raise HTTPException(status_code=409, detail="כבר יש תצוגה בשם הזה")
    v = AcrUsageView(name=body.name.strip(), config=body.config, created_by=user.username)
    db.add(v)
    await db.commit()
    return {"id": v.id, "name": v.name, "config": v.config}


@router.put("/views/{vid}")
async def view_update(vid: int, body: ViewIn, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    v = await db.get(AcrUsageView, vid)
    if not v:
        raise HTTPException(status_code=404, detail="לא נמצא")
    v.name, v.config = body.name.strip(), body.config
    await db.commit()
    return {"id": v.id, "name": v.name, "config": v.config}


@router.delete("/views/{vid}")
async def view_delete(vid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    await db.execute(delete(AcrUsageView).where(AcrUsageView.id == vid))
    await db.commit()
    return {"ok": True}


@router.post("/import")
async def import_file(request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(status_code=413, detail="קובץ גדול מ-20MB")
    name = file.filename or "file"
    try:
        if name.lower().endswith((".xlsx", ".xlsm")):
            imp = await billing.import_invoice(db, name, data, user.username)
        elif name.lower().endswith((".csv", ".txt")):
            imp = await billing.import_usage_csv(db, name, data, user.username)
        else:
            raise billing.BillingFileError("צריך קובץ CSV (דוח שימוש) או Excel (חשבונית Acronis)")
    except billing.BillingFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_BILLING_IMPORT", module="acronis",
                          ip_address=client_ip(request), details={"file": name, "kind": imp.kind, "rows": imp.rows})
    return {"id": imp.id, "kind": imp.kind, "account": imp.account, "period_day": imp.period_day.isoformat() if imp.period_day else None, "rows": imp.rows}


@router.get("/imports")
async def imports(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    rows = (await db.execute(select(AcrBillingImport).order_by(desc(AcrBillingImport.uploaded_at)))).scalars().all()
    api_days = (await db.execute(select(func.min(AcrUsageHistory.day), func.max(AcrUsageHistory.day), func.count(func.distinct(AcrUsageHistory.day)))
                                 .where(AcrUsageHistory.source == "api"))).first()
    return {"api": {"first": api_days[0].isoformat() if api_days[0] else None, "last": api_days[1].isoformat() if api_days[1] else None, "days": api_days[2]},
            "imports": [{"id": i.id, "kind": i.kind, "filename": i.filename, "account": i.account,
                         "period_day": i.period_day.isoformat() if i.period_day else None, "rows": i.rows, "uploaded_by": i.uploaded_by,
                         "uploaded_at": i.uploaded_at.isoformat() if i.uploaded_at else None} for i in rows]}


@router.delete("/imports/{iid}")
async def import_delete(iid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    imp = await db.get(AcrBillingImport, iid)
    if not imp:
        raise HTTPException(status_code=404, detail="לא נמצא")
    await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.source_key == f"csv:{iid}"))
    await db.delete(imp)
    await db.flush()
    if imp.kind == "invoice":
        await billing.rebuild_skus(db)
    await db.commit()
    return {"ok": True}


@router.get("/skus")
async def skus(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    rows = (await db.execute(select(AcrSku).order_by(AcrSku.sku))).scalars().all()
    return [{"sku": s.sku, "description": s.description, "unit_type": s.unit_type, "price": s.price, "dc": s.dc,
             "last_invoice": s.last_invoice.isoformat() if s.last_invoice else None, "lines": s.lines, "note": s.note} for s in rows]


class SkuNote(BaseModel):
    note: str = Field("", max_length=2000)


@router.put("/skus/{sku}")
async def sku_note(sku: str, body: SkuNote, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    s = await db.get(AcrSku, sku)
    if not s:
        raise HTTPException(status_code=404, detail="לא נמצא")
    s.note = body.note.strip() or None
    await db.commit()
    return {"ok": True}


@router.get("/invoice/{iid}")
async def invoice(iid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    imp = await db.get(AcrBillingImport, iid)
    if not imp or imp.kind != "invoice":
        raise HTTPException(status_code=404, detail="לא נמצא")
    lines = (await db.execute(select(AcrInvoiceLine).where(AcrInvoiceLine.import_id == iid).order_by(AcrInvoiceLine.customer, AcrInvoiceLine.sku))).scalars().all()
    by: dict = {}
    for l in lines:
        c = by.setdefault(l.customer, {"customer": l.customer, "total": 0.0, "lines": []})
        c["total"] += l.total
        c["lines"].append({"sku": l.sku, "description": l.description, "quantity": l.quantity, "unit_type": l.unit_type, "price": l.price,
                           "total": l.total, "dc": l.dc})
    customers = sorted(by.values(), key=lambda c: -c["total"])
    for c in customers:
        c["total"] = round(c["total"], 2)
    return {"id": imp.id, "filename": imp.filename, "invoice_date": imp.period_day.isoformat() if imp.period_day else None,
            "total": round(sum(c["total"] for c in customers), 2), "customers": customers}


class FetchIn(BaseModel):
    months: list[str] = Field(..., min_length=1, max_length=36)      # "YYYY-MM"
    connections: list[int] = []                                       # empty = every enabled, checked connection
    refresh: bool = False                                             # a month imported before: ask Acronis again


@router.post("/fetch")
async def fetch(body: FetchIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """Usage of past months from Acronis: a one-time «Summary for period» report per month and connection is CREATED in
    Acronis (owner's permission 2026-10-07; saved there only, no e-mail), downloaded and imported — in the background."""
    import re
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis.store import connections
    conns = [c for c in await connections(db) if c.enabled and c.tenant_id and (not body.connections or c.id in body.connections)]
    if not conns:
        raise HTTPException(status_code=409, detail="אין חיבור פעיל ובדוק ל-Acronis")
    closed = billing.last_closed_day()      # a report never asks Acronis for a day it has not closed (it is made once per period)
    items = []
    for m in sorted(set(body.months)):
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m):
            raise HTTPException(status_code=422, detail=f"חודש לא תקין: {m}")
        start, end = billing.month_bounds(m)
        if start > closed:
            raise HTTPException(status_code=422, detail=f"{m}: אין עדיין יום סגור ב-Acronis")
        end = min(end, closed)                 # the current month: up to the last closed day
        items += [(c.id, start, end) for c in conns]
    jobs = await billing.queue_report_jobs(db, items, user.username, body.refresh)
    if jobs:
        from app.tasks.acronis_tasks import acronis_fetch_reports
        acronis_fetch_reports.delay(jobs)
        await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_USAGE_REPORT_REQUEST", module="acronis",
                              ip_address=client_ip(request), details={"months": body.months, "jobs": len(jobs)})
    return {"queued": len(jobs)}


class AutoIn(BaseModel):
    enabled: bool
    shift_saturday: bool = False
    mode: Literal["prev_month", "month_end"] = "prev_month"          # = billing.AUTO_MODES


@router.get("/auto")
async def auto_list(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """The automatic monthly «טעינה מ-Acronis» per connection (05:00 Israel, `acronis_auto_fetch`)."""
    from app.services.acronis.store import connections
    return [{"connection_id": c.id, "connection": c.name, "enabled": bool((c.options or {}).get("auto_fetch")),
             "shift_saturday": bool((c.options or {}).get("auto_shift_saturday")),
             "mode": (c.options or {}).get("auto_mode") or "prev_month", "usable": bool(c.enabled and c.tenant_id)}
            for c in await connections(db)]


@router.put("/auto/{conn_id}")
async def auto_set(conn_id: int, body: AutoIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    from app.models.acronis import AcronisSettings
    c = await db.get(AcronisSettings, conn_id)
    if not c:
        raise HTTPException(status_code=404, detail="החיבור לא נמצא")
    c.options = {**(c.options or {}), "auto_fetch": body.enabled, "auto_shift_saturday": body.shift_saturday, "auto_mode": body.mode}
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_AUTO_FETCH_SET", module="acronis",
                          ip_address=client_ip(request), details={"connection": c.name, "enabled": body.enabled, "shift_saturday": body.shift_saturday, "mode": body.mode})
    return {"ok": True}


@router.get("/fetches")
async def fetches(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis.store import connections
    names = {c.id: c.name for c in await connections(db)}
    rows = (await db.execute(select(AcrRemoteReport).order_by(desc(AcrRemoteReport.period_start), AcrRemoteReport.connection_id))).scalars().all()
    return [{"id": r.id, "connection": names.get(r.connection_id), "period_start": r.period_start.isoformat(), "period_end": r.period_end.isoformat(),
             "status": r.status, "error": r.error, "rows": r.rows, "report_id": r.report_id, "requested_by": r.requested_by,
             "updated_at": r.updated_at.isoformat() if r.updated_at else None} for r in rows]


# ---------- tariffs, plans and invoices (services/acronis/invoicing.py) ----------

from app.models.acronis import AcrBillingPlan, AcrInvoice, AcrTariff  # noqa: E402
from app.services.acronis import invoicing  # noqa: E402


class TariffIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    settings: dict
    is_default: bool = False


def _tariff_out(t: AcrTariff) -> dict:
    return {"id": t.id, "name": t.name, "settings": invoicing.normalize(t.settings), "is_default": t.is_default,
            "updated_by": t.updated_by, "updated_at": t.updated_at.isoformat() if t.updated_at else None}


@router.get("/tariffs")
async def tariffs(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    rows = (await db.execute(select(AcrTariff).order_by(AcrTariff.name))).scalars().all()
    return {"tariffs": [_tariff_out(t) for t in rows], "defaults": invoicing.normalize({}),
            "options": {"currencies": invoicing.CURRENCIES, "vat_modes": invoicing.VAT_MODES, "calcs": invoicing.CALCS,
                        "qty_rounding": invoicing.QTY_ROUNDING, "money_rounding": invoicing.MONEY_ROUNDING}}


async def _save_tariff(db: AsyncSession, t: AcrTariff, body: TariffIn, user: User) -> dict:
    other = (await db.execute(select(AcrTariff.id).where(AcrTariff.name == body.name.strip(), AcrTariff.id != (t.id or 0)))).first()
    if other:
        raise HTTPException(status_code=409, detail="כבר יש תעריף בשם הזה")
    t.name, t.settings, t.updated_by = body.name.strip(), invoicing.normalize(body.settings), user.username
    if body.is_default or not (await db.execute(select(func.count()).select_from(AcrTariff).where(AcrTariff.id != (t.id or 0)))).scalar():
        await db.execute(AcrTariff.__table__.update().values(is_default=False))
        t.is_default = True
    else:
        t.is_default = False
    if not t.id:
        db.add(t)
    await db.commit()
    await db.refresh(t)
    return _tariff_out(t)


@router.post("/tariffs")
async def tariff_create(body: TariffIn, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    return await _save_tariff(db, AcrTariff(), body, user)


@router.put("/tariffs/{tid}")
async def tariff_update(tid: int, body: TariffIn, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    t = await db.get(AcrTariff, tid)
    if not t:
        raise HTTPException(status_code=404, detail="לא נמצא")
    return await _save_tariff(db, t, body, user)


@router.delete("/tariffs/{tid}")
async def tariff_delete(tid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    """Plans that used it fall back to the default tariff (or keep their own settings)."""
    t = await db.get(AcrTariff, tid)
    if t:
        await db.delete(t)
        await db.commit()
    return {"ok": True}


def _period(start: str, end: str) -> tuple[date, date]:
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="צריך תקופה (מתאריך ועד תאריך)")
    return (a, b) if a <= b else (b, a)


@router.get("/plans")
async def plans(start: str = Query(..., alias="from"), end: str = Query(..., alias="to"), db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """Every billable partner of the period (or with a plan): its plan, the settings it bills with."""
    a, b = _period(start, end)
    by_path = {p.tenant_path: p for p in (await db.execute(select(AcrBillingPlan))).scalars().all()}
    out = []
    for t in await invoicing.billable_tenants(db, a, b):
        p = by_path.get(t["path"])
        s, source = await invoicing.effective(db, p)
        out.append({**t, "plan": {"id": p.id, "tariff_id": p.tariff_id, "custom": p.custom, "enabled": p.enabled, "bill_to": p.bill_to,
                                  "notes": p.notes} if p else None, "source": source, "currency": s["currency"]})
    return out


class PlanIn(BaseModel):
    tenant_path: str = Field(..., min_length=1, max_length=500)
    tenant_name: str = Field(..., min_length=1, max_length=255)
    tariff_id: Optional[int] = None
    custom: Optional[dict] = None
    enabled: bool = True
    bill_to: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = Field(None, max_length=2000)


@router.put("/plans")
async def plan_save(body: PlanIn, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    if body.tariff_id and not await db.get(AcrTariff, body.tariff_id):
        raise HTTPException(status_code=422, detail="התעריף לא נמצא")
    p = (await db.execute(select(AcrBillingPlan).where(AcrBillingPlan.tenant_path == body.tenant_path))).scalars().first()
    if not p:
        p = AcrBillingPlan(tenant_path=body.tenant_path)
        db.add(p)
    p.tenant_name, p.tariff_id, p.enabled = body.tenant_name, body.tariff_id, body.enabled
    p.custom = invoicing.normalize(body.custom) if body.custom else None
    p.bill_to, p.notes, p.updated_by = (body.bill_to or "").strip() or None, (body.notes or "").strip() or None, user.username
    await db.commit()
    return {"id": p.id}


@router.delete("/plans/{pid}")
async def plan_delete(pid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    await db.execute(delete(AcrBillingPlan).where(AcrBillingPlan.id == pid))
    await db.commit()
    return {"ok": True}


class InvoicesIn(BaseModel):
    period_from: str = Field(..., alias="from")
    period_to: str = Field(..., alias="to")
    tenants: list[str] = []                 # empty = every billable partner with an enabled plan (or none)
    settings: Optional[dict] = None         # preview only: try these settings
    replace: bool = False                   # recalculate drafts that exist (approved / sent ones are kept)

    model_config = {"populate_by_name": True}


async def _calc_for(db: AsyncSession, body: InvoicesIn) -> list[dict]:
    a, b = _period(body.period_from, body.period_to)
    by_path = {p.tenant_path: p for p in (await db.execute(select(AcrBillingPlan))).scalars().all()}
    out = []
    for t in await invoicing.billable_tenants(db, a, b):
        if body.tenants and t["path"] not in body.tenants:
            continue
        p = by_path.get(t["path"])
        if not body.tenants and p and not p.enabled:
            continue
        s, source = (invoicing.normalize(body.settings), "preview") if body.settings else await invoicing.effective(db, p)
        data = await invoicing.calculate(db, s, t["path"], t["name"], a, b)
        data["source"], data["bill_to"] = source, (p.bill_to if p and p.bill_to else t["name"])
        if p and p.notes:
            data["plan_notes"] = p.notes
        out.append({"tenant_path": t["path"], "tenant_name": t["name"], "period_from": a.isoformat(), "period_to": b.isoformat(),
                    "currency": data["settings"]["currency"], "net": data["net"], "vat": data["vat"], "total": data["total"], "data": data})
    return out


@router.post("/invoices/preview")
async def invoices_preview(body: InvoicesIn, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await _calc_for(db, body)


@router.post("/invoices")
async def invoices_create(body: InvoicesIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """Drafts of the period from the plans; an existing draft is recalculated only with `replace`, never an approved / sent one."""
    body.settings = None
    made = kept = 0
    for r in await _calc_for(db, body):
        inv = (await db.execute(select(AcrInvoice).where(AcrInvoice.tenant_path == r["tenant_path"], AcrInvoice.period_from == date.fromisoformat(r["period_from"]),
                                                         AcrInvoice.period_to == date.fromisoformat(r["period_to"])))).scalars().first()
        if inv and (inv.status != "draft" or not body.replace):
            kept += 1
            continue
        if not inv:
            inv = AcrInvoice(tenant_path=r["tenant_path"], period_from=date.fromisoformat(r["period_from"]), period_to=date.fromisoformat(r["period_to"]),
                             created_by=user.username, status="draft")
            db.add(inv)
        inv.tenant_name, inv.currency, inv.data, inv.net, inv.vat, inv.total = r["tenant_name"], r["currency"], r["data"], r["net"], r["vat"], r["total"]
        made += 1
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_INVOICES_CREATE", module="acronis",
                          ip_address=client_ip(request), details={"from": body.period_from, "to": body.period_to, "made": made, "kept": kept})
    return {"made": made, "kept": kept}


@router.get("/invoices")
async def invoices(start: Optional[str] = Query(None, alias="from"), end: Optional[str] = Query(None, alias="to"),
                   db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    q = select(AcrInvoice).order_by(desc(AcrInvoice.period_from), AcrInvoice.tenant_name)
    if start and end:
        a, b = _period(start, end)
        q = q.where(AcrInvoice.period_from >= a, AcrInvoice.period_to <= b)
    return [invoicing.invoice_out(i) for i in (await db.execute(q.limit(500))).scalars().all()]


@router.get("/invoices/export")
async def invoices_export(ids: str = Query(..., max_length=4000), fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"),
                          db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    try:
        wanted = [int(x) for x in ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="מזהים לא תקינים")
    rows = [invoicing.invoice_out(i) for i in (await db.execute(select(AcrInvoice).where(AcrInvoice.id.in_(wanted))
                                                                .order_by(AcrInvoice.tenant_name))).scalars().all()]
    if not rows:
        raise HTTPException(status_code=404, detail="לא נמצא")
    name = f"Acronis invoices {rows[0]['period_from']}" if len(rows) > 1 else f"Acronis {rows[0]['tenant_name']} {rows[0]['period_from']}"
    if fmt == "csv":
        return Response(invoicing.to_csv(rows), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.csv"})
    return Response(invoicing.to_xlsx(rows), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.xlsx"})


@router.get("/invoices/{iid}")
async def invoice_get(iid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    inv = await db.get(AcrInvoice, iid)
    if not inv:
        raise HTTPException(status_code=404, detail="לא נמצא")
    return invoicing.invoice_out(inv)


class InvoiceEdit(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=4000)
    bill_to: Optional[str] = Field(None, max_length=255)
    lines: Optional[list[dict]] = Field(None, max_length=80)
    fixed: Optional[list[dict]] = Field(None, max_length=40)
    settings: Optional[dict] = None          # VAT / discount / minimum / rounding of this invoice only


@router.put("/invoices/{iid}")
async def invoice_edit(iid: int, body: InvoiceEdit, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """Edit a draft by hand (lines, charges, settings) — totals are recalculated; an approved / sent one only changes status / notes."""
    inv = await db.get(AcrInvoice, iid)
    if not inv:
        raise HTTPException(status_code=404, detail="לא נמצא")
    if body.status is not None and body.status not in invoicing.STATUSES:
        raise HTTPException(status_code=422, detail="מצב לא תקין")
    if inv.status != "draft" and (body.lines is not None or body.fixed is not None or body.settings is not None):
        raise HTTPException(status_code=409, detail="אפשר לערוך רק טיוטה — החזירו אותה ל«טיוטה» קודם")
    data = copy.deepcopy(inv.data or {})
    if body.settings is not None:
        data["settings"] = invoicing.normalize({**data.get("settings", {}), **body.settings, "lines": data.get("settings", {}).get("lines", [])})
    if body.lines is not None:
        data["lines"] = [{"id": str(l.get("id") or "")[:12], "metric": str(l.get("metric") or "")[:300], "label": str(l.get("label") or "")[:200],
                          "qty": invoicing._num(l.get("qty")), "unit": str(l.get("unit") or "")[:20], "free_units": invoicing._num(l.get("free_units")),
                          "unit_price": invoicing._num(l.get("unit_price"), 0, 0, 1e7), "min_charge": invoicing._num(l.get("min_charge")),
                          "manual_amount": None if l.get("manual_amount") in (None, "") else invoicing._num(l.get("manual_amount"), 0, -1e9, 1e9),
                          "enabled": l.get("enabled", True) is not False} for l in body.lines]
    if body.fixed is not None:
        data["fixed"] = [{"id": str(f.get("id") or "")[:12], "label": str(f.get("label") or "")[:200], "amount": invoicing._num(f.get("amount"), 0, -1e9, 1e9),
                          "enabled": f.get("enabled", True) is not False} for f in body.fixed if f.get("label")]
    if body.bill_to is not None:
        data["bill_to"] = body.bill_to.strip() or inv.tenant_name
    if inv.status == "draft":
        data = invoicing.totals(data)
        inv.net, inv.vat, inv.total, inv.currency = data["net"], data["vat"], data["total"], data["settings"]["currency"]
    inv.data = data
    if body.notes is not None:
        inv.notes = body.notes.strip() or None
    if body.status is not None:
        inv.status = body.status
    await db.commit()
    await db.refresh(inv)
    return invoicing.invoice_out(inv)


@router.delete("/invoices/{iid}")
async def invoice_delete(iid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    inv = await db.get(AcrInvoice, iid)
    if inv and inv.status in ("approved", "sent"):
        raise HTTPException(status_code=409, detail="חשבון מאושר / שנשלח לא נמחק — אפשר לבטל אותו")
    if inv:
        await db.delete(inv)
        await db.commit()
    return {"ok": True}
