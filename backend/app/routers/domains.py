"""
Domain monitoring API (docs/PROJECT_STATE.md §5.7). Reading needs domains:read; adding, editing,
checks, scans and notifications need domains:write. Network work never runs synchronously in the
event loop: the quick check is async, the full scan goes to Celery (task scan_domain).
"""
from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip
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


async def _with_company(db: AsyncSession, rows: list[Domain]) -> list[DomainResponse]:
    from app.models.company import Company
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    out = []
    for d in rows:
        item = DomainResponse.model_validate(_fresh_status(d))
        item.company = names.get(d.company_id) if d.company_id else None
        out.append(item)
    return out


@router.get("", response_model=List[DomainResponse])
async def list_domains(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    result = await db.execute(select(Domain).order_by(Domain.url))
    return await _with_company(db, result.scalars().all())


ISSUE_HE = {   # the portfolio summary: the common improvements, by finding id
    "mail.dmarc_missing": "בלי DMARC", "mail.dmarc_none": "DMARC במצב ניטור בלבד", "tls.old_versions": "מאפשרים TLS 1.0/1.1",
    "web.no_redirect": "HTTP לא מפנה ל-HTTPS", "mail.spf_missing": "בלי SPF", "mail.spf_neutral": "SPF לא חוסם", "sec.vulns": "CVE לפי Shodan",
    "reg.unlocked": "לא נעולים להעברה", "dnssec.no_ds": "DNSSEC בלי DS", "tls.hostname_mismatch": "תעודה לא מתאימה לשם",
    "reg.expiring_soon": "רישום מסתיים בעוד 31–45 ימים", "dns.dangling_cname": "CNAME ליעד שלא קיים", "web.error": "האתר מחזיר שגיאה",
    "mail.smtp_backup_unreachable": "שרת דואר משני לא עונה", "mail.smtp_unreachable": "שרת הדואר לא עונה", "dns.no_caa": "בלי CAA",
    "web.no_hsts": "בלי HSTS", "tls.unreachable": "האתר לא זמין ב-443", "mail.no_starttls": "דואר בלי הצפנה",
}


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """The top of the list: how many need action / improvement / are fine, what expires within 30 days, the most common
    issues (each one filters the list), the open company suggestions."""
    rows = (await db.execute(select(Domain))).scalars().all()
    today = datetime.utcnow().date()
    days = lambda d: (d.date() - today).days if d else None  # noqa: E731
    issues: dict = {}
    for d in rows:
        for i in (d.summary or {}).get("issues") or []:
            issues[i] = issues.get(i, 0) + 1
    common = sorted(({"id": k, "label": ISSUE_HE.get(k, k), "count": v} for k, v in issues.items() if v >= 2), key=lambda x: -x["count"])[:8]
    return {
        "total": len(rows),
        "action": sum(1 for d in rows if d.health == "fail"), "improve": sum(1 for d in rows if d.health == "warn"),
        "ok": sum(1 for d in rows if d.health == "ok"), "unscanned": sum(1 for d in rows if not d.last_scan_at),
        "ssl_30": sum(1 for d in rows if (n := days(d.ssl_expiry_date)) is not None and n <= 30),
        "reg_30": sum(1 for d in rows if (n := days(d.domain_expiry_date)) is not None and n <= 30),
        "avg_score": round(sum(d.score for d in rows if d.score is not None) / max(1, sum(1 for d in rows if d.score is not None))),
        "no_company": sum(1 for d in rows if not d.company_id),
        "suggestions": sum(1 for d in rows if not d.company_id and (d.company_suggestion or {}).get("company_id")),
        "common": common,
    }


class CompanyIn(BaseModel):
    company_id: Optional[UUID] = None
    dismiss: bool = False          # «not this one»: the suggestion is hidden until someone links it


@router.put("/{domain_id}/company", response_model=DomainResponse)
async def set_company(domain_id: UUID, body: CompanyIn, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    from app.models.company import Company
    d = await _get(db, domain_id)
    if body.company_id and not await db.get(Company, body.company_id):
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    if body.dismiss:
        d.company_suggestion = {**(d.company_suggestion or {}), "dismissed": True}
    else:
        # a domain belongs to one company; another one only after cancelling this link (owner 2026-10-21)
        if body.company_id and d.company_id and d.company_id != body.company_id:
            cur = await db.get(Company, d.company_id)
            raise HTTPException(status_code=409, detail=f"הדומיין כבר משויך לחברה «{cur.name if cur else d.company_id}» — בטלו את השיוך קודם")
        d.company_id = body.company_id
        if body.company_id:
            d.company_suggestion = None
    await db.commit()
    await db.refresh(d)
    return (await _with_company(db, [d]))[0]


class AcceptIn(BaseModel):
    ids: List[UUID] = []
    confidence: Optional[str] = Field(None, pattern="^(high|medium|low)$")   # accept every open suggestion of at least this


@router.post("/company-suggestions/accept")
async def accept_suggestions(body: AcceptIn, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    order = {"high": 0, "medium": 1, "low": 2}
    rows = (await db.execute(select(Domain).where(Domain.company_id.is_(None)))).scalars().all()
    n = 0
    for d in rows:
        s = d.company_suggestion or {}
        if not s.get("company_id") or s.get("dismissed"):
            continue
        if d.id in body.ids or (body.confidence and order.get(s.get("confidence"), 9) <= order[body.confidence]):
            d.company_id, d.company_suggestion = UUID(s["company_id"]), None
            n += 1
    await db.commit()
    return {"linked": n}


@router.post("/company-suggestions/refresh")
async def refresh_suggestions(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    from app.services import domain_companies
    return {"suggested": await domain_companies.refresh(db)}


@router.get("/by-company/{company_id}", response_model=List[DomainResponse])
async def by_company(company_id: UUID, db: AsyncSession = Depends(get_db),
                     _user=Depends(check_any_permission(["domains", "portfolio.domains"], "read"))):
    """«תיק לקוח» → «דומיינים»: only that company's domains."""
    rows = (await db.execute(select(Domain).where(Domain.company_id == company_id).order_by(Domain.url))).scalars().all()
    return await _with_company(db, rows)


@router.post("", response_model=DomainCreateResult)
async def create_domains(domain_data: DomainCreate, db: AsyncSession = Depends(get_db),
                         _user=Depends(check_permission("domains", "write"))):
    """Bulk add; addresses are normalized (scheme, path, case, IDN), duplicates and invalid ones are reported."""
    created, skipped = await _add_urls(db, domain_data.urls)
    if created:
        from app.services import domain_companies
        await domain_companies.refresh(db)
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
    return (await _with_company(db, [await _get(db, domain_id)]))[0]


class OverrideIn(BaseModel):
    mode: str = Field(..., pattern="^(accepted|level|mute|none)$")    # none = back to the scanner's own judgement
    level: Optional[str] = Field(None, pattern="^(action|improve|info)$")
    note: Optional[str] = Field(None, max_length=500)
    until: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.put("/{domain_id}/findings/{fp}", response_model=DomainResponse)
async def set_finding_override(domain_id: UUID, fp: str, body: OverrideIn, request: Request, db: AsyncSession = Depends(get_db),
                               user=Depends(check_permission("domains", "write"))):
    """«מקובל» / «שינוי רמה» / «לא לשלוח במייל» for one finding of the latest scan (owner 2026-10-17); the level and the
    score are recomputed from the stored scan at once."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.services import domain_overrides as ov
    from app.utils.audit_logger import log_audit_event
    domain = await _get(db, domain_id)
    scan = (await db.execute(select(DomainScan).where(DomainScan.domain_id == domain.id, DomainScan.result.isnot(None))
                             .order_by(DomainScan.started_at.desc()).limit(1))).scalars().first()
    finding = next((f for f in ((scan.result or {}).get("findings") or []) if f.get("fp") == fp), None) if scan else None
    items = dict(domain.finding_overrides or {})
    if body.mode == "none":
        old = items.pop(fp, None)
        title = (old or {}).get("title")
    else:
        if finding is None:
            raise HTTPException(status_code=404, detail="הממצא לא נמצא בסריקה האחרונה — רעננו את הדף")
        if body.mode == "level" and not body.level:
            raise HTTPException(status_code=422, detail="יש לבחור רמה")
        title = finding.get("title")
        items[fp] = {"mode": body.mode, "level": body.level if body.mode == "level" else None, "note": (body.note or "").strip() or None,
                     "until": body.until, "id": finding.get("id"), "title": (title or "")[:300], **ov.stamp(user)}
    domain.finding_overrides = items
    flag_modified(domain, "finding_overrides")
    await svc.rescore_one(db, domain)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="DOMAIN_FINDING_OVERRIDE", module="domains", target_id=str(domain.id),
                          ip_address=client_ip(request), details={"domain": domain.url, "finding": title, "mode": body.mode, "level": body.level, "until": body.until})
    return (await _with_company(db, [domain]))[0]


class MuteIn(BaseModel):
    key: str = Field(..., max_length=80)      # ssl_expiry | domain_expiry | chg:<category>:<hash>
    on: bool = True
    note: Optional[str] = Field(None, max_length=500)


@router.put("/{domain_id}/mail-mutes", response_model=DomainResponse)
async def set_mail_mute(domain_id: UUID, body: MuteIn, request: Request, db: AsyncSession = Depends(get_db),
                        user=Depends(check_permission("domains", "write"))):
    """«ביטול התראה»: an expiry is not e-mailed until it changes (a renewal brings the mails back); a record's changes are
    not e-mailed any more."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.services import domain_overrides as ov
    from app.utils.audit_logger import log_audit_event
    domain = await _get(db, domain_id)
    mutes = dict(domain.mail_mutes or {})
    entry = None
    if not body.on:
        mutes.pop(body.key, None)
    elif body.key in ov.EXPIRY_KINDS:
        d = domain.ssl_expiry_date if body.key == "ssl_expiry" else domain.domain_expiry_date
        if not d:
            raise HTTPException(status_code=422, detail="אין תאריך תפוגה לדומיין הזה")
        entry = {"date": d.date().isoformat()}
    elif body.key.startswith("chg:"):
        rows = (await db.execute(select(DomainChange).where(DomainChange.domain_id == domain.id)
                                 .order_by(DomainChange.detected_at.desc()).limit(1000))).scalars().all()
        c = next((r for r in rows if ov.change_key(r.category, r.subject or "") == body.key), None)
        if c is None:
            raise HTTPException(status_code=404, detail="השינוי לא נמצא")
        entry = {"category": c.category, "subject": (c.subject or "")[:300]}
    else:
        raise HTTPException(status_code=422, detail="סוג התראה לא מוכר")
    if entry is not None:
        mutes[body.key] = {**entry, "note": (body.note or "").strip() or None, **ov.stamp(user)}
    domain.mail_mutes = mutes
    flag_modified(domain, "mail_mutes")
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="DOMAIN_MAIL_MUTE", module="domains", target_id=str(domain.id),
                          ip_address=client_ip(request), details={"domain": domain.url, "key": body.key, "on": body.on})
    return (await _with_company(db, [domain]))[0]


@router.delete("/{domain_id}")
async def delete_domain(domain_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """Scans, changes and notification logs are removed by ON DELETE CASCADE."""
    from app.services import home_domains
    d = await db.get(Domain, domain_id)
    if d is not None:
        await home_domains.remember_deleted(db, d)     # added from a «בית» page → not again by itself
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
