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
"""
from datetime import date
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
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


@router.get("/available")
async def available(start: date = Query(..., alias="from"), end: date = Query(..., alias="to"), level: str = "partner",
                    db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await billing.available(db, start, end, level, ["api", "csv"])


@router.post("/report")
async def report(body: ReportIn, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await billing.report(db, _cfg(body.config))


@router.post("/report/export")
async def export(body: ReportIn, fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"), db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    rep = await billing.report(db, _cfg(body.config))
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
    from datetime import date as _date
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis.store import connections
    conns = [c for c in await connections(db) if c.enabled and c.tenant_id and (not body.connections or c.id in body.connections)]
    if not conns:
        raise HTTPException(status_code=409, detail="אין חיבור פעיל ובדוק ל-Acronis")
    today = _date.today()
    jobs = []
    for m in sorted(set(body.months)):
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m):
            raise HTTPException(status_code=422, detail=f"חודש לא תקין: {m}")
        start, end = billing.month_bounds(m)
        if start > today:
            raise HTTPException(status_code=422, detail=f"{m} עוד לא התחיל")
        if end >= today:                       # the current month: up to yesterday
            from datetime import timedelta
            end = today - timedelta(days=1)
            if end < start:
                continue
        for c in conns:
            job = (await db.execute(select(AcrRemoteReport).where(AcrRemoteReport.connection_id == c.id, AcrRemoteReport.kind == "usage_summary",
                                                                 AcrRemoteReport.period_start == start, AcrRemoteReport.period_end == end))).scalars().first()
            if job and job.status == "imported" and not body.refresh:
                continue
            if job and job.status in ("queued", "creating", "waiting"):
                continue
            if not job:
                job = AcrRemoteReport(connection_id=c.id, kind="usage_summary", period_start=start, period_end=end)
                db.add(job)
            job.status, job.error, job.requested_by = "queued", None, user.username
            await db.flush()
            jobs.append(job.id)
    await db.commit()
    if jobs:
        from app.tasks.acronis_tasks import acronis_fetch_reports
        acronis_fetch_reports.delay(jobs)
        await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_USAGE_REPORT_REQUEST", module="acronis",
                              ip_address=client_ip(request), details={"months": body.months, "jobs": len(jobs)})
    return {"queued": len(jobs)}


@router.get("/fetches")
async def fetches(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis.store import connections
    names = {c.id: c.name for c in await connections(db)}
    rows = (await db.execute(select(AcrRemoteReport).order_by(desc(AcrRemoteReport.period_start), AcrRemoteReport.connection_id))).scalars().all()
    return [{"id": r.id, "connection": names.get(r.connection_id), "period_start": r.period_start.isoformat(), "period_end": r.period_end.isoformat(),
             "status": r.status, "error": r.error, "rows": r.rows, "report_id": r.report_id, "requested_by": r.requested_by,
             "updated_at": r.updated_at.isoformat() if r.updated_at else None} for r in rows]
