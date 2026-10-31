"""
«דף הבית» of a company in «תיק לקוח» (services/portfolio_home.py, docs/PORTFOLIO_HOME.md).

GET    /portfolio-home/templates                   named templates (portfolio.home read)
POST   /portfolio-home/templates                   create {name, data?, is_default?}      (companies write)
PUT    /portfolio-home/templates/{id}              rename / change structure / make default (companies write)
DELETE /portfolio-home/templates/{id}              not the default one                    (companies write)
GET    /portfolio-home/template                    the default template (pages not filled yet, the Excel import)
GET    /portfolio-home/{company_id}                the page: company, normalized data, summary of the other modules —
                                                   each part only with its permission and module switch
PUT    /portfolio-home/{company_id}                save the page (portfolio.home write)
POST   /portfolio-home/{company_id}/apply-template merge a template into the page, optionally of all sub-companies
                                                   too — filled values never change (portfolio.home write)
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, get_module_settings, user_can
from app.core.permissions import module_enabled
from app.models.company import Company
from app.models.portfolio_home import PortfolioHomeTemplate
from app.models.user import User
from app.services import portfolio_home as ph
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/portfolio-home", tags=["Portfolio home"])

PAGE_READERS = ["portfolio.home", "portfolio.notes"]
MAX_TEMPLATES = 50


class TemplateIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    data: Optional[dict[str, Any]] = None
    is_default: Optional[bool] = None


class PageIn(BaseModel):
    data: dict[str, Any]


class ApplyIn(BaseModel):
    template_id: int
    include_children: bool = False


def _tpl_out(t: PortfolioHomeTemplate) -> dict:
    data = ph.as_template(t.data)
    return {"id": t.id, "name": t.name, "is_default": t.is_default, "data": data,
            "sections": len(data["sections"]), "fields": sum(len(s.get("fields", [])) for s in data["sections"]),
            "updated_at": (t.updated_at or t.created_at).isoformat() if (t.updated_at or t.created_at) else None,
            "updated_by": t.updated_by or t.created_by}


async def default_template(db: AsyncSession) -> tuple[Optional[PortfolioHomeTemplate], dict]:
    """The default named template (the built-in one when the table is empty)."""
    t = (await db.execute(select(PortfolioHomeTemplate).order_by(PortfolioHomeTemplate.is_default.desc(), PortfolioHomeTemplate.id).limit(1))).scalars().first()
    return t, ph.as_template(t.data if t else ph.DEFAULT_TEMPLATE)


async def _get_tpl(db: AsyncSession, tid: int) -> PortfolioHomeTemplate:
    t = await db.get(PortfolioHomeTemplate, tid)
    if not t:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    return t


async def _name_free(db: AsyncSession, name: str, exclude: Optional[int] = None) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise HTTPException(status_code=422, detail="שם התבנית חובה")
    q = select(PortfolioHomeTemplate.id).where(func.lower(PortfolioHomeTemplate.name) == name.lower())
    if exclude:
        q = q.where(PortfolioHomeTemplate.id != exclude)
    if (await db.execute(q)).first():
        raise HTTPException(status_code=409, detail=f"כבר יש תבנית בשם «{name}»")
    return name


async def _make_default(db: AsyncSession, t: PortfolioHomeTemplate) -> None:
    await db.execute(PortfolioHomeTemplate.__table__.update().where(PortfolioHomeTemplate.id != t.id).values(is_default=False))
    t.is_default = True


async def _audit(request: Request, user: User, action: str, details: dict) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="companies",
                          ip_address=client_ip(request), details=details)


@router.get("/templates")
async def list_templates(db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("portfolio.home", "read"))):
    rows = (await db.execute(select(PortfolioHomeTemplate).order_by(PortfolioHomeTemplate.is_default.desc(), PortfolioHomeTemplate.name))).scalars().all()
    if not rows:     # never empty: the built-in one is seeded on first use
        t = PortfolioHomeTemplate(name="תבנית בסיסית", data=ph.as_template(ph.DEFAULT_TEMPLATE), is_default=True, created_by="system")
        db.add(t)
        await db.commit()
        rows = [t]
    return [_tpl_out(t) for t in rows]


@router.post("/templates")
async def create_template(body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(check_permission("companies", "write"))):
    name = await _name_free(db, body.name or "")
    if (await db.execute(select(func.count()).select_from(PortfolioHomeTemplate))).scalar() >= MAX_TEMPLATES:
        raise HTTPException(status_code=422, detail=f"עד {MAX_TEMPLATES} תבניות")
    _, base = await default_template(db)
    t = PortfolioHomeTemplate(name=name, data=ph.as_template(body.data if body.data is not None else base), is_default=False,
                              created_by=user.username, updated_by=user.username)
    db.add(t)
    await db.flush()
    has_default = (await db.execute(select(PortfolioHomeTemplate.id).where(PortfolioHomeTemplate.is_default.is_(True), PortfolioHomeTemplate.id != t.id))).first()
    if body.is_default or not has_default:
        await _make_default(db, t)
    await db.commit()
    await db.refresh(t)
    await _audit(request, user, "portfolio_home_template_create", {"name": name})
    return _tpl_out(t)


@router.put("/templates/{tid}")
async def update_template(tid: int, body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(check_permission("companies", "write"))):
    t = await _get_tpl(db, tid)
    if body.name is not None:
        t.name = await _name_free(db, body.name, exclude=t.id)
    if body.data is not None:
        t.data = ph.as_template(body.data)
    if body.is_default:
        await _make_default(db, t)
    t.updated_by = user.username
    await db.commit()
    await db.refresh(t)
    await _audit(request, user, "portfolio_home_template_update", {"name": t.name, "default": t.is_default, "structure": body.data is not None})
    return _tpl_out(t)


@router.delete("/templates/{tid}")
async def delete_template(tid: int, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(check_permission("companies", "write"))):
    t = await _get_tpl(db, tid)
    if t.is_default:
        raise HTTPException(status_code=409, detail="אי אפשר למחוק את תבנית ברירת המחדל — קבעו קודם תבנית אחרת כברירת מחדל")
    await db.delete(t)
    await db.commit()
    await _audit(request, user, "portfolio_home_template_delete", {"name": t.name})
    return {"ok": True}


@router.get("/template")
async def get_default_template(db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("portfolio.home", "read"))):
    t, data = await default_template(db)
    return {"id": t.id if t else None, "name": t.name if t else "תבנית בסיסית", "template": data}


async def _acronis(db: AsyncSession, company_id: UUID) -> dict:
    """The Acronis tile: all the customers linked to the company (owner 2026-10-30) — counts summed, the latest success."""
    from app.models.acronis import AcrAlert, AcrArchive, AcrCompanyLink, AcrDevice, AcrTenant
    from app.services.acronis.reports import device_kind
    links = (await db.execute(select(AcrCompanyLink).where(AcrCompanyLink.company_id == str(company_id))
                              .order_by(AcrCompanyLink.linked_at, AcrCompanyLink.tenant_uuid))).scalars().all()
    if not links:
        return {"linked": False}
    uuids = [l.tenant_uuid for l in links]
    tenants = {t.uuid: t for t in (await db.execute(select(AcrTenant).where(AcrTenant.uuid.in_(uuids)))).scalars()}
    first = tenants.get(uuids[0])
    out = {"linked": True, "tenant_uuid": uuids[0], "accounts": len(uuids),
           "name": (first.name if first else None) if len(uuids) == 1 else f"{len(uuids)} חשבונות",
           "no_access": any((t.raw or {}).get("ancestral_access") is False for t in tenants.values()) and len(uuids) == 1,
           "devices": 0, "ok": 0, "warning": 0, "problems": 0, "no_plan": 0, "last_success": None}
    rows = (await db.execute(select(AcrDevice.type, AcrDevice.status, AcrDevice.last_success, AcrDevice.plan_names)
                             .where(AcrDevice.customer_uuid.in_(uuids)))).all()
    last = None
    for typ, status, success, plans in rows:
        if device_kind(typ) not in ("machine", "vm"):
            continue
        out["devices"] += 1
        if status in ("idle", "ok", "running", "scheduled"):
            out["ok"] += 1
        elif status == "warning":
            out["warning"] += 1
        elif status in ("error", "critical"):
            out["problems"] += 1
        if not plans:
            out["no_plan"] += 1
        if success and (last is None or success > last):
            last = success
    out["last_success"] = last.isoformat() if last else None
    out["storage"] = (await db.execute(select(func.sum(AcrArchive.size)).where(AcrArchive.customer_uuid.in_(uuids)))).scalar() or 0
    since = datetime.now(timezone.utc) - timedelta(days=7)
    out["alerts_7d"] = (await db.execute(select(func.count()).select_from(AcrAlert)
                                         .where(AcrAlert.customer_uuid.in_(uuids), AcrAlert.updated_at >= since))).scalar() or 0
    return out


@router.get("/{company_id}")
async def get_page(company_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(check_any_permission(PAGE_READERS, "read"))):
    from app.models.company_note import CompanyNote
    from app.models.employee import Employee
    from app.models.infrastructure_diagram import InfrastructureDiagram
    from app.models.knowledge_article import KnowledgeArticle
    from app.models.network_topology import NetworkTopology
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    modules = await get_module_settings(db)

    def allowed(key: str, module: Optional[str] = None) -> bool:
        return user_can(user, key, "read") and module_enabled(modules, module)

    async def count(model) -> int:
        return (await db.execute(select(func.count()).select_from(model).where(model.company_id == company_id))).scalar() or 0

    parent = await db.get(Company, company.parent_id) if company.parent_id else None
    children = (await db.execute(select(Company.id, Company.name).where(Company.parent_id == company_id).order_by(Company.name))).all()
    descendants = await _descendants(db, company_id)
    out: dict[str, Any] = {
        "company": {"id": str(company.id), "name": company.name, "is_active": company.is_active,
                    "created_at": company.created_at.isoformat() if company.created_at else None,
                    "parent": {"id": str(parent.id), "name": parent.name} if parent else None,
                    "children": [{"id": str(i), "name": n} for i, n in children], "descendants": len(descendants)},
        "data": None, "from_template": False, "stats": {}, "kb": None, "acronis": None, "m365": None,
    }
    if user_can(user, "portfolio.home", "read"):
        if ph.is_empty(company.portfolio_data):
            out["data"], out["from_template"] = ph.from_template((await default_template(db))[1]), True
        else:
            out["data"] = ph.normalize(company.portfolio_data)
        if user_can(user, "portfolio.home", "write"):
            from app.services import home_autofill
            out["autofill"] = await home_autofill.sources(db, company_id)
    stats = out["stats"]
    if allowed("portfolio.employees", "employees"):
        stats["employees"] = await count(Employee)
    if allowed("portfolio.kb", "kb"):
        stats["articles"] = await count(KnowledgeArticle)
        changed = func.coalesce(KnowledgeArticle.updated_at, KnowledgeArticle.created_at)
        q = select(KnowledgeArticle.id, KnowledgeArticle.title, changed).where(KnowledgeArticle.company_id == company_id)
        pinned = (await db.execute(q.where(KnowledgeArticle.is_pinned.is_(True)).order_by(KnowledgeArticle.title).limit(8))).all()
        recent = (await db.execute(q.order_by(changed.desc().nulls_last()).limit(6))).all()
        item = lambda r: {"id": str(r[0]), "title": r[1], "changed_at": r[2].isoformat() if r[2] else None}
        out["kb"] = {"pinned": [item(r) for r in pinned], "recent": [item(r) for r in recent]}
    if allowed("portfolio.network_map", "network_map"):
        stats["topologies"] = await count(NetworkTopology)
    if allowed("portfolio.diagram", "diagram"):
        stats["diagrams"] = await count(InfrastructureDiagram)
    if allowed("portfolio.notes"):
        stats["notes"] = await count(CompanyNote)
    if (allowed("domains", "domain_tracking") or allowed("portfolio.domains", "domain_tracking")):
        # the «דומיין» field shows every domain of the company (owner 2026-10-17): link + expiry marks
        from app.models.domain import Domain
        rows = (await db.execute(select(Domain).where(Domain.company_id == company_id).order_by(Domain.url))).scalars().all()
        mutes = lambda d: (d.mail_mutes or {})  # noqa: E731
        out["domains"] = [{"id": str(d.id), "url": d.url, "ssl_expiry": d.ssl_expiry_date.date().isoformat() if d.ssl_expiry_date else None,
                           "domain_expiry": d.domain_expiry_date.date().isoformat() if d.domain_expiry_date else None,
                           "ssl_status": d.ssl_status, "health": d.health,
                           "muted": sorted(k for k in mutes(d) if k in ("ssl_expiry", "domain_expiry"))} for d in rows]
        out["domains_page"] = "full" if user_can(user, "domains", "read") else "portfolio"
    if allowed("portfolio.acronis", "acronis"):
        out["acronis"] = await _acronis(db, company_id)
    if allowed("portfolio.m365", "m365"):
        from app.models.m365 import M365Tenant
        ts = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id).order_by(M365Tenant.id))).scalars().all()
        # a company may have several accounts (owner 2026-10-30): the counts are summed, the nearest renewal, the worst status
        SUM = ("people", "enabled", "mfa_missing", "admins_no_mfa", "licenses_total", "licenses_used", "licenses_free", "expiring_30")
        rank = {"ok": 0, "pending": 1, "error": 2, "revoked": 3}
        t = ts[0] if ts else None
        if t:
            sums = {k: (sum((x.summary or {}).get(k) or 0 for x in ts) if any((x.summary or {}).get(k) is not None for x in ts) else None) for k in SUM}
            renewals = [str((x.summary or {}).get("next_renewal"))[:10] for x in ts if (x.summary or {}).get("next_renewal")]
            syncs = [x.last_sync_at for x in ts if x.last_sync_at]
            out["m365"] = {
                "connected": True, "accounts": len(ts), "status": max((x.status for x in ts), key=lambda v: rank.get(v, 2)),
                "name": t.display_name if len(ts) == 1 else f"{len(ts)} חשבונות", "domain": t.default_domain if len(ts) == 1 else None,
                "last_sync_at": min(syncs).isoformat() if syncs and len(syncs) == len(ts) else None, **sums, "next_renewal": min(renewals) if renewals else None}
        else:
            out["m365"] = {"connected": False}
    return out


@router.post("/{company_id}/autofill")
async def autofill(company_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                   user: User = Depends(check_permission("portfolio.home", "write"))):
    """«מילוי אוטומטי»: fills the page from Microsoft 365 and AD now (services/home_autofill.py — a person's values stay)."""
    from app.services import home_autofill
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    res = await home_autofill.run(db, company)
    await db.commit()
    await _audit(request, user, "portfolio_home_autofill", {"company": company.name, **res})
    return {**res, "data": ph.normalize(company.portfolio_data) if res["sources"] else None}


@router.put("/{company_id}")
async def put_page(company_id: UUID, body: PageIn, db: AsyncSession = Depends(get_db),
                   _u: User = Depends(check_permission("portfolio.home", "write"))):
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    new = ph.normalize(body.data)
    # a filled «מספר לקוח ב-Priority» is the company's link: changing / clearing it needs priority_sync.relink (owner 2026-10-17)
    old_cn, new_cn = (ph.custname_of(company.portfolio_data) or "").upper(), (ph.custname_of(new) or "").upper()
    if old_cn and new_cn and new_cn != old_cn:      # another customer only after cancelling the link (owner 2026-10-21)
        raise HTTPException(status_code=409, detail=f"החברה כבר משויכת ללקוח {old_cn} ב-Priority — מחקו את המספר ושמרו, ורק אחר כך הזינו מספר אחר")
    if old_cn and new_cn != old_cn and not user_can(_u, "priority_sync.relink", "write"):
        raise HTTPException(status_code=403, detail="שינוי או מחיקה של «מספר לקוח ב-Priority» שכבר מולא דורשים את ההרשאה «ביטול / החלפת שיוך ללקוח Priority»")
    if new_cn and new_cn != old_cn:
        from app.services.priority_sync import customers as cust
        other = await cust.company_of(db, new_cn, exclude=company.id)
        if other is not None:
            raise HTTPException(status_code=409, detail=f"הלקוח {new_cn} כבר משויך לחברה «{other.name}»")
    if old_cn and new_cn != old_cn:
        from app.services.priority_sync import customers as cust
        await cust.forget_employee_links(db, company.id)
    company.portfolio_data = new
    await db.commit()
    from app.services import home_domains
    home_domains.queue()                 # a domain typed on the page joins «מעקב דומיינים» (owner 2026-10-22)
    return {"data": company.portfolio_data}


async def _descendants(db: AsyncSession, company_id: UUID) -> list[UUID]:
    rows = (await db.execute(select(Company.id, Company.parent_id))).all()
    kids: dict = {}
    for cid, pid in rows:
        kids.setdefault(pid, []).append(cid)
    out, stack, seen = [], list(kids.get(company_id, [])), {company_id}
    while stack:
        c = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        out.append(c)
        stack.extend(kids.get(c, []))
    return out


@router.post("/{company_id}/apply-template")
async def apply_template(company_id: UUID, body: ApplyIn, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(check_permission("portfolio.home", "write"))):
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    t = await _get_tpl(db, body.template_id)
    ids = [company_id] + (await _descendants(db, company_id) if body.include_children else [])
    total = {"companies": 0, "kept": 0, "added": 0, "removed": 0}
    for cid in ids:
        c = company if cid == company_id else await db.get(Company, cid)
        base = ph.from_template(t.data) if ph.is_empty(c.portfolio_data) else c.portfolio_data
        c.portfolio_data, stats = ph.merge(base, t.data)
        total["companies"] += 1
        for k in ("kept", "added", "removed"):
            total[k] += stats[k]
    await db.commit()
    await _audit(request, user, "portfolio_home_apply_template",
                 {"template": t.name, "company": company.name, "companies": total["companies"]})
    return {**total, "template": t.name, "data": company.portfolio_data}
