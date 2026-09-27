"""
Domain monitoring API (docs/PROJECT_STATE.md §5.7). Reading needs domains:read; adding, editing,
checks, scans and notifications need domains:write. Network work never runs synchronously in the
event loop: the quick check is async, the full scan goes to Celery (task scan_domain).
"""
from datetime import datetime, timedelta
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission
from app.models.domain import Domain
from app.models.domain_notification_log import DomainNotificationLog
from app.models.domain_scan import DomainChange, DomainScan
from app.schemas.domain import (
    ChangeResponse, DomainCreate, DomainCreateResult, DomainResponse, DomainUpdate, NotificationLogResponse,
    ScanDetail, ScanSummary, SkippedDomain,
)
from app.services import domain_service as svc
from app.services.domain_export import build_workbook
from app.services.domain_email_service import SmtpNotConfigured, render_template, resolve_smtp, send_html
from app.services.domain_intel.common import InvalidDomain, normalize_domain
from app.utils.excel_utils import parse_domain_excel

router = APIRouter(prefix="/domains", tags=["domains"])

MAX_IMPORT_BYTES = 5 * 1024 * 1024
STALE_SCAN = timedelta(minutes=20)   # a queued/running scan older than this is shown as idle (worker died)


def _fresh_status(d: Domain) -> Domain:
    if d.scan_status in ("queued", "running") and d.updated_at and datetime.utcnow() - d.updated_at > STALE_SCAN:
        d.scan_status = "idle"
    return d


async def _get(db: AsyncSession, domain_id: UUID) -> Domain:
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    return domain


async def _add_urls(db: AsyncSession, raw_urls: list[str]) -> tuple[list[Domain], list[SkippedDomain]]:
    existing = set((await db.execute(select(Domain.url))).scalars().all())
    created, skipped, seen = [], [], set()
    for raw in raw_urls:
        raw = (raw or "").strip()
        if not raw:
            continue
        try:
            url = normalize_domain(raw)
        except InvalidDomain:
            skipped.append(SkippedDomain(url=raw, reason="כתובת לא תקינה"))
            continue
        if url in existing or url in seen:
            skipped.append(SkippedDomain(url=raw, reason="כבר קיים"))
            continue
        seen.add(url)
        domain = Domain(url=url, last_check_status="pending")
        db.add(domain)
        created.append(domain)
    await db.commit()
    for d in created:
        await db.refresh(d)
    return created, skipped


@router.get("", response_model=List[DomainResponse])
async def list_domains(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    result = await db.execute(select(Domain).order_by(Domain.url))
    return [_fresh_status(d) for d in result.scalars().all()]


@router.post("", response_model=DomainCreateResult)
async def create_domains(domain_data: DomainCreate, db: AsyncSession = Depends(get_db),
                         _user=Depends(check_permission("domains", "write"))):
    """Bulk add; addresses are normalized (scheme, path, case, IDN), duplicates and invalid ones are reported."""
    created, skipped = await _add_urls(db, domain_data.urls)
    return DomainCreateResult(created=created, skipped=skipped)


@router.post("/import")
async def import_domains(file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                         _user=Depends(check_permission("domains", "write"))):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="יש להעלות קובץ Excel בפורמט ‎.xlsx")
    content = await file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=400, detail="הקובץ גדול מ-5MB")
    try:
        urls = parse_domain_excel(content)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel file: {e}")
    if not urls:
        raise HTTPException(status_code=400, detail="No domain URLs found in the file")
    created, skipped = await _add_urls(db, urls)
    return {"message": f"Successfully imported {len(created)} domains", "count": len(created),
            "skipped": [s.model_dump() for s in skipped]}


@router.get("/changes/recent", response_model=List[ChangeResponse])
async def recent_changes(days: int = Query(7, ge=1, le=90), limit: int = Query(200, ge=1, le=1000),
                         db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """Changes of all domains in the last `days` days (feed on the list page)."""
    since = datetime.utcnow() - timedelta(days=days)
    rows = (await db.execute(
        select(DomainChange, Domain.url).join(Domain, Domain.id == DomainChange.domain_id)
        .where(DomainChange.detected_at >= since).order_by(DomainChange.detected_at.desc()).limit(limit))).all()
    out = []
    for change, url in rows:
        item = ChangeResponse.model_validate(change)
        item.domain_url = url
        out.append(item)
    return out


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _latest_reports(db: AsyncSession, domain_ids: list) -> dict:
    """domain_id -> latest DomainScan (one query, DISTINCT ON)."""
    if not domain_ids:
        return {}
    rows = (await db.execute(
        select(DomainScan).where(DomainScan.domain_id.in_(domain_ids))
        .distinct(DomainScan.domain_id).order_by(DomainScan.domain_id, DomainScan.started_at.desc()))).scalars().all()
    return {s.domain_id: s for s in rows}


def _xlsx(content: bytes, filename: str) -> Response:
    return Response(content=content, media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export.xlsx")
async def export_all(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """Everything in one workbook: list, findings, registration, DNS, mail, SSL, name servers, IPs, changes (90 days)."""
    domains = (await db.execute(select(Domain).order_by(Domain.url))).scalars().all()
    scans = await _latest_reports(db, [d.id for d in domains])
    since = datetime.utcnow() - timedelta(days=90)
    changes = (await db.execute(
        select(DomainChange, Domain.url).join(Domain, Domain.id == DomainChange.domain_id)
        .where(DomainChange.detected_at >= since).order_by(Domain.url, DomainChange.detected_at.desc()))).all()
    items = [(d, scans[d.id].result if d.id in scans else None, scans[d.id].started_at if d.id in scans else None) for d in domains]
    return _xlsx(build_workbook(items, list(changes)), f"domains_{datetime.utcnow():%Y-%m-%d}.xlsx")


@router.post("/scan-all")
async def scan_all(_user=Depends(check_permission("domains", "write"))):
    """Queue a full scan of every domain (the same job as the nightly schedule)."""
    from app.tasks import domain_tasks
    try:
        domain_tasks.queue_scan_all()
    except Exception:
        raise HTTPException(status_code=503, detail="שירות הבדיקות (Celery) אינו זמין")
    return {"status": "queued"}


@router.get("/{domain_id}", response_model=DomainResponse)
async def get_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    return _fresh_status(await _get(db, domain_id))


@router.delete("/{domain_id}")
async def delete_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """Scans, changes and notification logs are removed by ON DELETE CASCADE."""
    # Core DELETE instead of db.delete(): ORM cascade would lazy-load `logs`, which fails under AsyncSession
    result = await db.execute(delete(Domain).where(Domain.id == domain_id))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Domain not found")
    await db.commit()
    return {"message": "Domain deleted successfully"}


RESET_ON_URL_CHANGE = ("ssl_expiry_date", "domain_expiry_date", "registrar_name", "last_check_at", "error_message",
                       "ssl_host", "ssl_status", "ssl_issuer", "ssl_checked_at", "registration_checked_at",
                       "registrant_name", "dns_provider", "mail_provider", "health", "health_counts", "last_scan_at",
                       "scan_error")


@router.put("/{domain_id}", response_model=DomainResponse)
async def update_domain(domain_id: UUID, domain_update: DomainUpdate, db: AsyncSession = Depends(get_db),
                        _user=Depends(check_permission("domains", "write"))):
    domain = await _get(db, domain_id)
    if domain_update.url is not None:
        try:
            url = normalize_domain(domain_update.url)
        except InvalidDomain as e:
            raise HTTPException(status_code=400, detail=str(e))
        if url != domain.url:
            if (await db.execute(select(Domain.id).where(Domain.url == url, Domain.id != domain.id))).first():
                raise HTTPException(status_code=400, detail="הדומיין כבר קיים ברשימה")
            domain.url = url
            # results belonged to the old address (M8); scans and changes of the old address are dropped too
            for field in RESET_ON_URL_CHANGE:
                setattr(domain, field, None)
            domain.last_check_status = "pending"
            await db.execute(delete(DomainScan).where(DomainScan.domain_id == domain.id))
            await db.execute(delete(DomainChange).where(DomainChange.domain_id == domain.id))
    await db.commit()
    await db.refresh(domain)
    return domain


@router.post("/{domain_id}/check", response_model=DomainResponse)
async def check_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """Quick check: certificate (host or www) and registration. Async — does not block other requests."""
    domain = await _get(db, domain_id)
    await svc.quick_check_domain(domain, force_registration=True)
    await db.commit()
    await db.refresh(domain)
    return domain


@router.post("/{domain_id}/scan", response_model=DomainResponse)
async def scan_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """Queue a full scan (Celery); the client polls GET /domains/{id} until scan_status is idle."""
    domain = _fresh_status(await _get(db, domain_id))
    if domain.scan_status in ("queued", "running"):
        return domain
    from app.tasks import domain_tasks
    domain.scan_status = "queued"
    domain.updated_at = datetime.utcnow()
    await db.commit()
    try:
        domain_tasks.queue_scan(str(domain.id))
    except Exception:
        domain.scan_status = "idle"
        await db.commit()
        raise HTTPException(status_code=503, detail="שירות הבדיקות (Celery) אינו זמין")
    await db.refresh(domain)
    return domain


@router.get("/{domain_id}/report", response_model=ScanDetail | None)
async def latest_report(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """The latest full scan with its report, or null when the domain was never scanned."""
    await _get(db, domain_id)
    return (await db.execute(select(DomainScan).where(DomainScan.domain_id == domain_id)
                             .order_by(DomainScan.started_at.desc()).limit(1))).scalars().first()


@router.get("/{domain_id}/export.xlsx")
async def export_one(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """The latest full report of one domain and its whole change history as a workbook."""
    domain = await _get(db, domain_id)
    scan = (await _latest_reports(db, [domain.id])).get(domain.id)
    changes = (await db.execute(select(DomainChange).where(DomainChange.domain_id == domain.id)
                                .order_by(DomainChange.detected_at.desc()))).scalars().all()
    content = build_workbook([(domain, scan.result if scan else None, scan.started_at if scan else None)],
                             [(c, domain.url) for c in changes])
    return _xlsx(content, f"{domain.url}_{datetime.utcnow():%Y-%m-%d}.xlsx")


@router.get("/{domain_id}/scans", response_model=List[ScanSummary])
async def list_scans(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    await _get(db, domain_id)
    cols = (DomainScan.id, DomainScan.started_at, DomainScan.finished_at, DomainScan.duration_ms, DomainScan.trigger,
            DomainScan.health, DomainScan.counts, DomainScan.error)
    rows = (await db.execute(select(*cols).where(DomainScan.domain_id == domain_id)
                             .order_by(DomainScan.started_at.desc()))).all()
    return [ScanSummary.model_validate(dict(zip(r._fields, r))) for r in rows]


@router.get("/{domain_id}/scans/{scan_id}", response_model=ScanDetail)
async def get_scan(domain_id: UUID, scan_id: UUID, db: AsyncSession = Depends(get_db),
                   _user=Depends(check_permission("domains", "read"))):
    scan = await db.get(DomainScan, scan_id)
    if not scan or scan.domain_id != domain_id:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


@router.get("/{domain_id}/changes", response_model=List[ChangeResponse])
async def domain_changes(domain_id: UUID, limit: int = Query(300, ge=1, le=2000), db: AsyncSession = Depends(get_db),
                         _user=Depends(check_permission("domains", "read"))):
    await _get(db, domain_id)
    rows = (await db.execute(select(DomainChange).where(DomainChange.domain_id == domain_id)
                             .order_by(DomainChange.detected_at.desc()).limit(limit))).scalars().all()
    return rows


@router.get("/{domain_id}/notifications", response_model=List[NotificationLogResponse])
async def domain_notifications(domain_id: UUID, db: AsyncSession = Depends(get_db),
                               _user=Depends(check_permission("domains", "read"))):
    await _get(db, domain_id)
    rows = (await db.execute(select(DomainNotificationLog).where(DomainNotificationLog.domain_id == domain_id)
                             .order_by(DomainNotificationLog.sent_at.desc()).limit(300))).scalars().all()
    return rows


@router.post("/{domain_id}/notify")
async def notify_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """Manually send the notification e-mail for a domain to all active recipients."""
    domain = await _get(db, domain_id)
    settings = await svc.get_settings(db)
    try:
        smtp = await resolve_smtp(db, settings)
    except SmtpNotConfigured as e:
        raise HTTPException(status_code=400, detail=str(e))
    emails = await svc.active_recipients(db)
    if not emails:
        raise HTTPException(status_code=400, detail="No active recipients")
    body = render_template(settings.email_template if settings else None, domain=domain.url, expiry_type="Manual Notification",
                           ssl_expiry=domain.ssl_expiry_date.strftime("%Y-%m-%d") if domain.ssl_expiry_date else None,
                           domain_expiry=domain.domain_expiry_date.strftime("%Y-%m-%d") if domain.domain_expiry_date else None)
    ok, err = await send_html(smtp, emails, f"Manual Domain Notification: {domain.url}", body)
    for email in emails:
        db.add(DomainNotificationLog(domain_id=domain.id, recipient_email=email, notification_type="manual",
                                     status="sent" if ok else "failed"))
    await db.commit()
    if not ok:
        raise HTTPException(status_code=502, detail=f"שליחת המייל נכשלה: {err}")
    return {"message": "Notification sent", "success": True}
