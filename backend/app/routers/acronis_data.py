"""
Acronis monitoring and reports over the local read-only copy (acr_* tables, services/acronis/sync.py).
The only calls to Acronis here: the device's recovery points (GET /api/vault_manager/v1/backups, customer-scoped token).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, func, or_, select
from sqlalchemy.orm import defer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, user_can
from app.models.acronis import (AcrAlert, AcrArchive, AcrCompanyLink, AcrDaily, AcrDevice, AcrReportTemplate, AcrSyncRun, AcrTenant,
                                AcrUsage, AcrVault)
from app.models.user import User
from app.services.acronis import reports
from app.services.acronis.client import AcronisError
from app.services.acronis.reports import STATUS_HE, STORAGE_HE, device_kind
from app.services.acronis.store import build_client, get_or_create

router = APIRouter(prefix="/acronis", tags=["acronis"])
view = check_permission("acronis.view", "read")
settings_write = check_permission("acronis.settings", "write")
reports_read = check_permission("acronis.reports", "read")
reports_write = check_permission("acronis.reports", "write")
# «תיק לקוח» → Acronis: `portfolio.acronis` opens only customers linked to a portal company (`_scope`)
view_any = check_any_permission(["acronis.view", "portfolio.acronis"], "read")
link_write = check_any_permission(["acronis.settings", "portfolio.acronis"], "write")
OK = ("idle", "ok", "running", "scheduled")


def iso(v):
    return v.isoformat() if v else None


async def _scope(db: AsyncSession, user: User, customer: Optional[str]) -> None:
    """Without acronis.view (only portfolio.acronis) the data of one customer linked to a portal company only."""
    if user_can(user, "acronis.view", "read"):
        return
    if not customer or not (await db.execute(select(AcrCompanyLink.company_id).where(AcrCompanyLink.tenant_uuid == customer).limit(1))).first():
        raise HTTPException(status_code=403, detail="אין הרשאה ללקוח הזה ב-Acronis")


# ---------- sync ----------

@router.get("/sync/status")
async def sync_status(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    from app.tasks.acronis_tasks import is_running
    from app.services.acronis.store import connections
    names = {c.id: c.name for c in await connections(db)}
    runs = (await db.execute(select(AcrSyncRun).order_by(desc(AcrSyncRun.id)).limit(15))).scalars().all()
    return {"running": is_running(), "runs": [{"id": r.id, "connection": names.get(r.connection_id), "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
                                               "status": r.status, "trigger": r.trigger, "counts": r.counts, "errors": r.errors,
                                               "log": r.log} for r in runs]}


@router.post("/sync")
async def sync_now(connection: Optional[int] = None, _u: User = Depends(settings_write)):
    from app.tasks.acronis_tasks import acronis_sync_now, is_running
    if is_running():
        raise HTTPException(status_code=409, detail="סנכרון כבר רץ")
    acronis_sync_now.delay(connection)
    return {"ok": True}


class SyncOptionsIn(BaseModel):
    sync_minutes: int = Field(60, ge=15, le=1440)
    alerts_minutes: int = Field(10, ge=5, le=240)
    stale_days: int = Field(2, ge=1, le=60)


@router.put("/sync/options")
async def sync_options(body: SyncOptionsIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    row.options = {**(row.options or {}), **body.model_dump()}
    await db.commit()
    return row.options


# ---------- overview ----------

@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    row = await get_or_create(db)
    stale_days = int((row.options or {}).get("stale_days") or 2)
    now = datetime.now(timezone.utc)
    devices = (await db.execute(select(AcrDevice))).scalars().all()
    tenants = {t.uuid: t for t in (await db.execute(select(AcrTenant))).scalars()}
    main = [d for d in devices if device_kind(d.type) in ("machine", "vm")]
    by_status: dict = {}
    for d in main:
        by_status[d.status or "unknown"] = by_status.get(d.status or "unknown", 0) + 1
    stale = [d for d in main if d.plan_names and (not d.last_success or (now - d.last_success).days >= stale_days)]
    offline = [d for d in main if d.online is False]
    storage = dict((await db.execute(select(AcrVault.storage_type, func.sum(AcrVault.occupied_size)).group_by(AcrVault.storage_type))).all())
    archives = (await db.execute(select(func.count(), func.sum(AcrArchive.backup_count), func.sum(AcrArchive.size)).select_from(AcrArchive))).one()
    since = now - timedelta(hours=24)
    sev = dict((await db.execute(select(AcrAlert.severity, func.count()).where(AcrAlert.updated_at >= since).group_by(AcrAlert.severity))).all())
    top_storage = (await db.execute(select(AcrArchive.customer_uuid, func.sum(AcrArchive.size)).group_by(AcrArchive.customer_uuid)
                                    .order_by(desc(func.sum(AcrArchive.size))).limit(10))).all()
    prob: dict = {}
    for d in main:
        if d.status in ("critical", "error", "warning") and d.customer_uuid:
            p = prob.setdefault(d.customer_uuid, {"critical": 0, "error": 0, "warning": 0})
            p[d.status] += 1
    problems = sorted(prob.items(), key=lambda kv: (-kv[1]["critical"], -kv[1]["error"], -kv[1]["warning"]))[:12]
    worst = sorted([d for d in main if d.status in ("critical", "error")], key=lambda d: d.last_success or datetime.min.replace(tzinfo=timezone.utc))[:15]
    last_run = (await db.execute(select(AcrSyncRun).order_by(desc(AcrSyncRun.id)).limit(1))).scalars().first()

    def name(uid):
        return tenants[uid].name if uid in tenants else "—"
    return {
        "customers": sum(1 for t in tenants.values() if t.kind == "customer"), "partners": sum(1 for t in tenants.values() if t.kind == "partner"),
        "devices": len(main), "workloads": len(devices), "by_status": by_status, "stale_days": stale_days,
        "stale": len(stale), "offline": len(offline), "unprotected": sum(1 for d in main if not d.plan_names),
        "storage_by_type": {STORAGE_HE.get(k, k or "?"): v for k, v in storage.items()},
        "archives": archives[0], "backups": archives[1], "archive_size": archives[2], "alerts_24h": sev,
        "top_storage": [{"customer_uuid": u, "customer": name(u), "size": s} for u, s in top_storage if u],
        "problem_customers": [{"customer_uuid": u, "customer": name(u), **c} for u, c in problems],
        "worst_devices": [_dev_short(d, name(d.customer_uuid)) for d in worst],
        "last_sync": {"at": iso(last_run.finished_at or last_run.started_at), "status": last_run.status} if last_run else None,
        "status_labels": STATUS_HE,
    }


def _dev_short(d: AcrDevice, customer: str) -> dict:
    return {"resource_id": d.resource_id, "name": d.name, "customer": customer, "customer_uuid": d.customer_uuid, "unit": d.tenant_name,
            "type": d.type, "kind": device_kind(d.type), "status": d.status, "plans": d.plan_names, "last_backup": iso(d.last_backup),
            "last_success": iso(d.last_success), "next_backup": iso(d.next_backup), "online": d.online, "os": d.os_name,
            "cyberfit": d.cyberfit, "agent_version": d.agent_version, "ip": d.ip}


# ---------- customers (switcher + page) ----------

@router.get("/customers")
async def customers(db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    """Partners / folders / customers with their aggregates (the tenant switcher and the customers grid).
    Only portfolio.acronis: the linked customers — and every customer for one who may link a company (write)."""
    tq = select(AcrTenant).where(AcrTenant.kind != "unit")
    if not user_can(user, "acronis.view", "read") and not user_can(user, "portfolio.acronis", "write"):
        tq = tq.where(AcrTenant.uuid.in_(select(AcrCompanyLink.tenant_uuid)))
    tenants = (await db.execute(tq)).scalars().all()
    devs = (await db.execute(select(AcrDevice.customer_uuid, AcrDevice.type, AcrDevice.status, AcrDevice.last_success))).all()
    agg: dict = {}
    for cust, typ, status, last in devs:
        if not cust or device_kind(typ) not in ("machine", "vm"):
            continue
        a = agg.setdefault(cust, {"devices": 0, "ok": 0, "warning": 0, "error": 0, "critical": 0, "last_success": None})
        a["devices"] += 1
        k = "ok" if status in OK else status
        if k in a:
            a[k] += 1
        if last and (a["last_success"] is None or last > a["last_success"]):
            a["last_success"] = last
    size = dict((await db.execute(select(AcrArchive.customer_uuid, func.sum(AcrArchive.size)).group_by(AcrArchive.customer_uuid))).all())
    since = datetime.now(timezone.utc) - timedelta(days=7)
    alerts = dict((await db.execute(select(AcrAlert.customer_uuid, func.count()).where(AcrAlert.updated_at >= since).group_by(AcrAlert.customer_uuid))).all())
    out = []
    for t in tenants:
        a = agg.get(t.uuid, {})
        out.append({"uuid": t.uuid, "name": t.name, "kind": t.kind, "parent_uuid": t.parent_uuid, "path": t.path, "enabled": t.enabled,
                    "no_access": (t.raw or {}).get("ancestral_access") is False, **{k: v for k, v in a.items() if k != "last_success"},
                    "last_success": iso(a.get("last_success")), "storage": size.get(t.uuid), "alerts_7d": alerts.get(t.uuid, 0)})
    out.sort(key=lambda x: (x["kind"] != "customer", x["name"].lower()))
    return out


async def _tenant(db: AsyncSession, uid: str) -> AcrTenant:
    t = await db.get(AcrTenant, uid)
    if not t:
        raise HTTPException(status_code=404, detail="הלקוח לא נמצא (סנכרנו קודם)")
    return t


async def _consoles(db: AsyncSession, t: AcrTenant, units: list) -> list[dict]:
    """The Acronis management portals this customer's data comes from (its connection, and those of its units and devices) —
    the customer's name opens the portal at this customer (2026-10-10); several → the user picks one."""
    from app.models.acronis import AcronisSettings
    ids = {t.connection_id} | {u.connection_id for u in units}
    ids |= set((await db.execute(select(AcrDevice.connection_id).where(AcrDevice.customer_uuid == t.uuid).distinct())).scalars().all())
    ids.discard(None)
    if not ids:
        return []
    rows = (await db.execute(select(AcronisSettings).where(AcronisSettings.id.in_(ids)).order_by(AcronisSettings.id))).scalars().all()
    return [{"connection_id": c.id, "name": c.name or c.datacenter_url, "url": f"{c.datacenter_url.rstrip('/')}/mc/app;group={t.uuid}",
             "datacenter": c.datacenter_url} for c in rows if c.datacenter_url]


@router.get("/customers/{uid}")
async def customer(uid: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    await _scope(db, user, uid)
    t = await _tenant(db, uid)
    units = (await db.execute(select(AcrTenant).where(AcrTenant.customer_uuid == uid, AcrTenant.kind == "unit"))).scalars().all()
    tenant_ids = [uid] + [u.uuid for u in units]
    usages = (await db.execute(select(AcrUsage).where(AcrUsage.tenant_uuid.in_(tenant_ids)).order_by(AcrUsage.name))).scalars().all()
    vaults = (await db.execute(select(AcrVault).where(AcrVault.customer_uuid == uid))).scalars().all()
    return {"uuid": t.uuid, "name": t.name, "kind": t.kind, "path": t.path, "enabled": t.enabled, "info": t.raw,
            "consoles": await _consoles(db, t, units),
            "units": [{"uuid": u.uuid, "name": u.name, "enabled": u.enabled} for u in units],
            "usages": [{"tenant_uuid": u.tenant_uuid, "name": u.name, "usage_name": u.usage_name, "type": u.type, "edition": u.edition,
                        "value": u.value, "unit": u.unit, "quota": u.quota} for u in usages],
            "vaults": [{"id": v.id, "name": v.name, "storage_type": STORAGE_HE.get(v.storage_type, v.storage_type), "archives": v.archive_count,
                        "backups": v.backups_count, "occupied": v.occupied_size, "backed_up": v.backed_up_size, "original": v.original_size,
                        "last_backup": iso(v.last_backup), "status": v.status, "unit": v.tenant_name} for v in vaults]}


# ---------- devices ----------

@router.get("/devices")
async def devices(customer: Optional[str] = None, status: Optional[str] = None, kind: Optional[str] = None, q: Optional[str] = None,
                  db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    await _scope(db, user, customer)
    stmt = select(AcrDevice)
    if customer:
        stmt = stmt.where(AcrDevice.customer_uuid == customer)
    if status:
        stmt = stmt.where(AcrDevice.status.in_(status.split(",")))
    if q:
        stmt = stmt.where(or_(AcrDevice.name.ilike(f"%{q}%"), AcrDevice.ip.ilike(f"%{q}%"), AcrDevice.tenant_name.ilike(f"%{q}%")))
    devs = (await db.execute(stmt)).scalars().all()
    kinds = set((kind or "machine,vm").split(","))
    devs = [d for d in devs if "all" in kinds or device_kind(d.type) in kinds]
    names = dict((await db.execute(select(AcrTenant.uuid, AcrTenant.name))).all())
    sizes: dict = {}
    for res, size, count in (await db.execute(select(AcrArchive.resource_id, func.sum(AcrArchive.size), func.sum(AcrArchive.backup_count))
                                              .group_by(AcrArchive.resource_id))).all():
        sizes[res] = (size, count)
    return [{**_dev_short(d, names.get(d.customer_uuid, "—")), "storage": (sizes.get(d.resource_id) or (None, None))[0],
             "backups": (sizes.get(d.resource_id) or (None, None))[1]} for d in devs]


@router.get("/devices/{resource_id}")
async def device(resource_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    d = await db.get(AcrDevice, resource_id.lower())
    if not d:
        raise HTTPException(status_code=404, detail="המכשיר לא נמצא")
    await _scope(db, user, d.customer_uuid)
    names = dict((await db.execute(select(AcrTenant.uuid, AcrTenant.name))).all())
    archives = (await db.execute(select(AcrArchive).where(AcrArchive.resource_id == d.resource_id))).scalars().all()
    vaults = {v.id: v for v in (await db.execute(select(AcrVault).where(AcrVault.id.in_([a.vault_id for a in archives])))).scalars()}
    alerts = (await db.execute(select(AcrAlert).options(defer(AcrAlert.raw)).where(or_(AcrAlert.resource_id == d.resource_id, AcrAlert.resource_name == d.name))
                               .order_by(desc(AcrAlert.updated_at)).limit(50))).scalars().all()
    return {**_dev_short(d, names.get(d.customer_uuid, "—")), "license": d.license, "hardware": d.hardware, "policies": d.policies,
            "attributes": d.attributes, "acr_updated_at": iso(d.acr_updated_at), "synced_at": iso(d.synced_at),
            "archives": [_archive_out(a, vaults.get(a.vault_id)) for a in archives],
            "alerts": [_alert_out(a, names) for a in alerts]}


def _archive_out(a: AcrArchive, v: Optional[AcrVault]) -> dict:
    return {"id": a.id, "name": a.name, "device": a.resource_name or a.agent_name, "resource_id": a.resource_id, "plan": a.plan_name,
            "type": a.type, "vault": v.name if v else None, "vault_id": a.vault_id,
            "storage_type": STORAGE_HE.get(v.storage_type, v.storage_type) if v else None, "size": a.size, "original_size": a.original_size,
            "data_size": a.data_size, "backups": a.backup_count, "first_backup": iso(a.first_backup), "last_backup": iso(a.last_backup),
            "last_backup_size": a.last_backup_size, "encrypted": a.encrypted, "malware": a.malware_found, "deleted": a.deleted,
            "customer_uuid": a.customer_uuid}


@router.get("/devices/{resource_id}/recovery-points")
async def recovery_points(resource_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    """Live from Acronis (GET only): the recovery points of the device's archives, newest first."""
    d = await db.get(AcrDevice, resource_id.lower())
    archives = (await db.execute(select(AcrArchive).where(AcrArchive.resource_id == resource_id.lower()))).scalars().all()
    customer = (d.customer_uuid if d else None) or (archives[0].customer_uuid if archives else None)
    if not customer:
        raise HTTPException(status_code=404, detail="לא נמצא לקוח למכשיר")
    await _scope(db, user, customer)
    from app.services.acronis.store import get_connection
    row = await get_connection(db, (d.connection_id if d else None) or (archives[0].connection_id if archives else None))
    try:
        client = build_client(row, "recovery-points", user.username)
        points = []
        for a in archives[:20]:
            data = await client.get(f"/api/vault_manager/v1/archives/{a.id}/backups", params={"limit": 200, "order": "desc(created)"},
                                    tenant_id=customer)
            for b in (data or {}).get("items") or []:
                points.append({"archive_id": a.id, "archive": a.name, "plan": a.plan_name, "id": b.get("backup_id") or b.get("id"),
                               "created": b.get("created"), "type": b.get("type") or b.get("backup_type"), "size": b.get("size"),
                               "original_size": b.get("original_data_size"), "deduplicated_size": b.get("deduplicated_size"),
                               "notarized": b.get("notarized"), "malware": b.get("malware_assessment_status"),
                               "disks": [{"name": x.get("name"), "size": x.get("size"), "model": x.get("device_model")} for x in b.get("disks") or []]})
    except AcronisError as e:
        raise HTTPException(status_code=502, detail=f"Acronis: {e}")
    points.sort(key=lambda p: p.get("created") or "", reverse=True)
    return points


# ---------- archives / alerts ----------

@router.get("/archives")
async def archives(customer: Optional[str] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    await _scope(db, user, customer)
    stmt = select(AcrArchive)
    if customer:
        stmt = stmt.where(AcrArchive.customer_uuid == customer)
    rows = (await db.execute(stmt)).scalars().all()
    vaults = {v.id: v for v in (await db.execute(select(AcrVault))).scalars()}
    return [_archive_out(a, vaults.get(a.vault_id)) for a in rows]


def _alert_out(a: AcrAlert, names: dict) -> dict:
    return {"id": a.id, "severity": a.severity, "category": a.category, "type": a.type, "title": a.title, "description": a.description,
            "resource_id": a.resource_id, "resource_name": a.resource_name, "plan": a.plan_name, "created_at": iso(a.created_at),
            "updated_at": iso(a.updated_at), "customer_uuid": a.customer_uuid, "customer": names.get(a.customer_uuid, "—"),
            "unit": names.get(a.tenant_uuid) if a.tenant_uuid != a.customer_uuid else None}


@router.get("/alerts")
async def alerts(customer: Optional[str] = None, severity: Optional[str] = None, category: Optional[str] = None, q: Optional[str] = None,
                 days: int = Query(7, ge=1, le=90), limit: int = Query(500, ge=1, le=5000),
                 db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    await _scope(db, user, customer)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    where = [AcrAlert.updated_at >= since] + ([AcrAlert.customer_uuid == customer] if customer else [])
    # never load `raw` (large JSON) for lists and facets — only GET /alerts/{id} returns it
    facets_sev = dict((await db.execute(select(AcrAlert.severity, func.count()).where(*where).group_by(AcrAlert.severity))).all())
    facets_cat = dict((await db.execute(select(AcrAlert.category, func.count()).where(*where).group_by(AcrAlert.category))).all())
    stmt = select(AcrAlert).options(defer(AcrAlert.raw)).where(*where)
    if severity:
        stmt = stmt.where(AcrAlert.severity.in_(severity.split(",")))
    if category:
        stmt = stmt.where(AcrAlert.category.in_(category.split(",")))
    if q:
        stmt = stmt.where(or_(AcrAlert.title.ilike(f"%{q}%"), AcrAlert.description.ilike(f"%{q}%"), AcrAlert.resource_name.ilike(f"%{q}%"),
                              AcrAlert.plan_name.ilike(f"%{q}%")))
    rows = (await db.execute(stmt.order_by(desc(AcrAlert.updated_at)).limit(limit))).scalars().all()
    names = dict((await db.execute(select(AcrTenant.uuid, AcrTenant.name))).all())
    return {"items": [_alert_out(a, names) for a in rows], "severity": facets_sev, "category": facets_cat}


@router.get("/alerts/{alert_id}")
async def alert(alert_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    a = await db.get(AcrAlert, alert_id)
    if not a:
        raise HTTPException(status_code=404, detail="ההתראה לא נמצאה")
    await _scope(db, user, a.customer_uuid)
    names = dict((await db.execute(select(AcrTenant.uuid, AcrTenant.name))).all())
    return {**_alert_out(a, names), "raw": a.raw}


# ---------- reports ----------

class ReportIn(BaseModel):
    config: dict
    title: Optional[str] = Field(None, max_length=200)


@router.get("/reports/catalog")
async def report_catalog(_u: User = Depends(reports_read)):
    return {"columns": {lvl: [{"key": k, "label": v[0], "kind": v[1]} for k, v in cols.items()] for lvl, cols in reports.COLUMNS.items()},
            "defaults": reports.DEFAULT_COLUMNS, "statuses": {k: v for k, v in STATUS_HE.items() if k}, "storage_types": STORAGE_HE}


def _json_rows(rep: dict) -> dict:
    return {**rep, "rows": [{k: (iso(v) if isinstance(v, datetime) else v) for k, v in r.items()} for r in rep["rows"]]}


@router.post("/reports/run")
async def report_run(body: ReportIn, db: AsyncSession = Depends(get_db), _u: User = Depends(reports_read)):
    return _json_rows(reports.build(await reports.load(db, body.config), body.config))


@router.post("/reports/export")
async def report_export(body: ReportIn, fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"), db: AsyncSession = Depends(get_db),
                        _u: User = Depends(reports_read)):
    rep = reports.build(await reports.load(db, body.config), body.config)
    title = body.title or "דוח גיבויים — Acronis"
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    if fmt == "csv":
        data, mime, ext = reports.to_csv(rep), "text/csv; charset=utf-8", "csv"
    else:
        data, mime, ext = reports.to_xlsx(rep, title), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(title)}-{stamp}.{ext}"})


class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    config: dict


@router.get("/reports/templates")
async def templates(db: AsyncSession = Depends(get_db), _u: User = Depends(reports_read)):
    rows = (await db.execute(select(AcrReportTemplate).order_by(AcrReportTemplate.name))).scalars().all()
    from app.services.acronis.mailing import next_run
    now = datetime.now(timezone.utc)
    return [{"id": r.id, "name": r.name, "config": r.config, "created_by": r.created_by, "updated_at": iso(r.updated_at),
             "schedule": r.schedule, "next_run": iso(next_run(r.schedule or {}, now))} for r in rows]


@router.post("/reports/templates")
async def template_create(body: TemplateIn, db: AsyncSession = Depends(get_db), user: User = Depends(reports_write)):
    r = AcrReportTemplate(name=body.name.strip(), kind="backups", config=body.config, created_by=user.username)
    db.add(r)
    await db.commit()
    return {"id": r.id}


@router.put("/reports/templates/{tid}")
async def template_update(tid: int, body: TemplateIn, db: AsyncSession = Depends(get_db), _u: User = Depends(reports_write)):
    r = await db.get(AcrReportTemplate, tid)
    if not r:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    r.name, r.config = body.name.strip(), body.config
    await db.commit()
    return {"ok": True}


@router.delete("/reports/templates/{tid}")
async def template_delete(tid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(reports_write)):
    r = await db.get(AcrReportTemplate, tid)
    if r:
        await db.delete(r)
        await db.commit()
    return {"ok": True}



class ScheduleIn(BaseModel):
    enabled: bool = False
    frequency: str = Field("weekly", pattern="^(daily|weekly|monthly)$")
    weekday: int = Field(6, ge=0, le=6)          # Python weekday: 0 = Monday … 6 = Sunday
    monthday: int = Field(1, ge=1, le=28)
    hour: int = Field(7, ge=0, le=23)
    recipients: str = Field("", max_length=2000)
    format: str = Field("xlsx", pattern="^(xlsx|csv)$")
    title: Optional[str] = Field(None, max_length=200)


@router.put("/reports/templates/{tid}/schedule")
async def template_schedule(tid: int, body: ScheduleIn, db: AsyncSession = Depends(get_db), _u: User = Depends(reports_write)):
    import re
    from app.services.system_mail import split_recipients
    r = await db.get(AcrReportTemplate, tid)
    if not r:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    bad = [x for x in split_recipients(body.recipients) if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", x)]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת לא תקינה: {', '.join(bad)}")
    if body.enabled and not split_recipients(body.recipients):
        raise HTTPException(status_code=422, detail="לשליחה מתוזמנת צריך לפחות נמען אחד")
    keep = {k: v for k, v in (r.schedule or {}).items() if k.startswith("last_")}
    r.schedule = {**body.model_dump(), **keep}
    await db.commit()
    return {"ok": True}


class SendNowIn(BaseModel):
    to: Optional[str] = Field(None, max_length=2000)


@router.post("/reports/templates/{tid}/send")
async def template_send(tid: int, body: SendNowIn, db: AsyncSession = Depends(get_db), user: User = Depends(reports_write)):
    from app.services.acronis.mailing import send
    from app.services.system_mail import split_recipients
    r = await db.get(AcrReportTemplate, tid)
    if not r:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    to = split_recipients(body.to) or split_recipients((r.schedule or {}).get("recipients")) or ([user.email] if user.email else [])
    ok, err = await send(db, r, to)
    if not ok:
        raise HTTPException(status_code=400, detail=f"השליחה נכשלה: {err}")
    return {"ok": True, "to": to}


# ---------- trends ----------

@router.get("/trends")
async def trends(customer: Optional[str] = None, days: int = Query(30, ge=7, le=365), db: AsyncSession = Depends(get_db),
                 user: User = Depends(view_any)):
    await _scope(db, user, customer)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    snaps = (await db.execute(select(AcrDaily).where(AcrDaily.customer_uuid == (customer or ""), AcrDaily.day >= since.replace(tzinfo=None))
                              .order_by(AcrDaily.day))).scalars().all()
    from sqlalchemy import cast, Date
    alert_rows = (await db.execute(
        select(cast(AcrAlert.created_at, Date).label("d"), AcrAlert.severity, func.count())
        .where(AcrAlert.created_at >= since, *([AcrAlert.customer_uuid == customer] if customer else []))
        .group_by("d", AcrAlert.severity).order_by("d"))).all()
    alerts: dict = {}
    for d, sev, n in alert_rows:
        a = alerts.setdefault(d.isoformat(), {"day": d.isoformat(), "critical": 0, "warning": 0, "information": 0})
        key = "critical" if sev in ("critical", "error") else "warning" if sev == "warning" else "information"
        a[key] += n
    return {"status": [{"day": s.day.date().isoformat(), "devices": s.devices, "ok": s.ok, "warning": s.warning, "error": s.error,
                        "critical": s.critical, "no_plan": s.no_plan, "stale": s.stale, "offline": s.offline, "storage": s.storage,
                        "backups": s.backups} for s in snaps],
            "alerts": list(alerts.values())}


# ---------- portal company ↔ Acronis customer ----------

class LinkIn(BaseModel):
    company_id: str = Field(..., max_length=64)
    tenant_uuid: Optional[str] = Field(None, max_length=64)      # None = unlink


@router.get("/links")
async def links(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    from app.models.company import Company
    from sqlalchemy import cast
    from sqlalchemy.dialects.postgresql import UUID as PGUUID
    rows = (await db.execute(select(AcrCompanyLink, Company.name, AcrTenant.name).join(Company, Company.id == cast(AcrCompanyLink.company_id, PGUUID(as_uuid=True)))
                             .outerjoin(AcrTenant, AcrTenant.uuid == AcrCompanyLink.tenant_uuid))).all()
    return [{"company_id": l.company_id, "company": cname, "tenant_uuid": l.tenant_uuid, "tenant": tname, "linked_by": l.linked_by} for l, cname, tname in rows]


@router.put("/links")
async def set_link(body: LinkIn, db: AsyncSession = Depends(get_db), user: User = Depends(link_write)):
    import uuid as _uuid
    from app.models.company import Company
    try:
        company = await db.get(Company, _uuid.UUID(body.company_id))
    except ValueError:
        company = None
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    if not body.tenant_uuid:                                    # null = cancel every link of the company (one: DELETE /links/{company}/{customer})
        await db.execute(delete(AcrCompanyLink).where(AcrCompanyLink.company_id == body.company_id))
        await db.commit()
        return {"ok": True}
    t = await db.get(AcrTenant, body.tenant_uuid)
    if not t or t.kind != "customer":
        raise HTTPException(status_code=422, detail="יש לבחור לקוח של Acronis")
    # a company may have several Acronis customers (owner 2026-10-30); a customer belongs to one company — another only after cancelling (2026-10-21)
    other = (await db.execute(select(AcrCompanyLink).where(AcrCompanyLink.tenant_uuid == body.tenant_uuid,
                                                           AcrCompanyLink.company_id != body.company_id).limit(1))).scalars().first()
    if other:
        oc = await db.get(Company, _uuid.UUID(other.company_id))
        raise HTTPException(status_code=409, detail=f"הלקוח «{t.name}» ב-Acronis כבר משויך לחברה «{oc.name if oc else other.company_id}» — בטלו שם את השיוך קודם")
    if not await db.get(AcrCompanyLink, (body.company_id, body.tenant_uuid)):
        db.add(AcrCompanyLink(company_id=body.company_id, tenant_uuid=body.tenant_uuid, linked_by=user.username))
    await db.commit()
    return {"ok": True}


@router.delete("/links/{company_id}/{tenant_uuid}")
async def unlink(company_id: str, tenant_uuid: str, db: AsyncSession = Depends(get_db), _u: User = Depends(link_write)):
    """Cancels one customer's link to the company (the company's other customers stay)."""
    link = await db.get(AcrCompanyLink, (company_id, tenant_uuid))
    if link:
        await db.delete(link)
        await db.commit()
    return {"ok": True}


@router.get("/links/company/{company_id}")
async def link_of_company(company_id: str, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    rows = (await db.execute(select(AcrCompanyLink, AcrTenant.name).outerjoin(AcrTenant, AcrTenant.uuid == AcrCompanyLink.tenant_uuid)
                             .where(AcrCompanyLink.company_id == company_id).order_by(AcrCompanyLink.linked_at, AcrCompanyLink.tenant_uuid))).all()
    if not rows:
        return {"linked": False, "tenants": []}
    tenants = [{"tenant_uuid": l.tenant_uuid, "tenant": name} for l, name in rows]
    # `tenant_uuid` / `tenant` = the first customer (older clients); `tenants` = all of them
    return {"linked": True, "tenant_uuid": tenants[0]["tenant_uuid"], "tenant": tenants[0]["tenant"], "tenants": tenants}
