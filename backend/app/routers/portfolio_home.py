"""
«דף הבית» of a company in «תיק לקוח» (services/portfolio_home.py, docs/PORTFOLIO_HOME.md).

GET  /portfolio-home/template            the template of pages not set up yet (portfolio.home read)
PUT  /portfolio-home/template            save it / null = back to the built-in one (companies write — it applies to every company)
GET  /portfolio-home/{company_id}        the page: the company, its normalized data and a summary of the other modules —
                                         each part only with its permission and module switch
PUT  /portfolio-home/{company_id}        save the page (portfolio.home write)
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, get_module_settings, user_can
from app.core.permissions import module_enabled
from app.models.company import Company
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services import portfolio_home as ph
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/portfolio-home", tags=["Portfolio home"])

PAGE_READERS = ["portfolio.home", "portfolio.notes"]


class TemplateIn(BaseModel):
    template: Optional[dict[str, Any]] = None


class PageIn(BaseModel):
    data: dict[str, Any]


async def _settings(db: AsyncSession) -> Optional[SystemSettings]:
    return (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()


async def _template(db: AsyncSession) -> tuple[dict, bool]:
    s = await _settings(db)
    if s and s.portfolio_home_template:
        return ph.as_template(s.portfolio_home_template), True
    return ph.as_template(ph.DEFAULT_TEMPLATE), False


@router.get("/template")
async def get_template(db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("portfolio.home", "read"))):
    template, custom = await _template(db)
    return {"template": template, "custom": custom}


@router.put("/template")
async def put_template(body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(check_permission("companies", "write"))):
    s = await _settings(db)
    if not s:
        raise HTTPException(status_code=409, detail="הגדרות המערכת לא אותחלו")
    s.portfolio_home_template = ph.as_template(body.template) if body.template else None
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="portfolio_home_template", module="companies",
                          ip_address=client_ip(request), details={"reset": body.template is None})
    return await get_template(db, user)


async def _acronis(db: AsyncSession, company_id: UUID) -> dict:
    from app.models.acronis import AcrAlert, AcrArchive, AcrCompanyLink, AcrDevice, AcrTenant
    from app.services.acronis.reports import device_kind
    link = await db.get(AcrCompanyLink, str(company_id))
    if not link:
        return {"linked": False}
    t = await db.get(AcrTenant, link.tenant_uuid)
    out = {"linked": True, "tenant_uuid": link.tenant_uuid, "name": t.name if t else None,
           "no_access": bool(t and (t.raw or {}).get("ancestral_access") is False),
           "devices": 0, "ok": 0, "warning": 0, "problems": 0, "no_plan": 0, "last_success": None}
    rows = (await db.execute(select(AcrDevice.type, AcrDevice.status, AcrDevice.last_success, AcrDevice.plan_names)
                             .where(AcrDevice.customer_uuid == link.tenant_uuid))).all()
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
    out["storage"] = (await db.execute(select(func.sum(AcrArchive.size)).where(AcrArchive.customer_uuid == link.tenant_uuid))).scalar() or 0
    since = datetime.now(timezone.utc) - timedelta(days=7)
    out["alerts_7d"] = (await db.execute(select(func.count()).select_from(AcrAlert)
                                         .where(AcrAlert.customer_uuid == link.tenant_uuid, AcrAlert.updated_at >= since))).scalar() or 0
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
    out: dict[str, Any] = {
        "company": {"id": str(company.id), "name": company.name, "is_active": company.is_active,
                    "created_at": company.created_at.isoformat() if company.created_at else None,
                    "parent": {"id": str(parent.id), "name": parent.name} if parent else None,
                    "children": [{"id": str(i), "name": n} for i, n in children]},
        "data": None, "from_template": False, "stats": {}, "kb": None, "acronis": None,
    }
    if user_can(user, "portfolio.home", "read"):
        if ph.is_empty(company.portfolio_data):
            out["data"], out["from_template"] = ph.from_template((await _template(db))[0]), True
        else:
            out["data"] = ph.normalize(company.portfolio_data)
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
    if allowed("acronis.view", "acronis"):
        out["acronis"] = await _acronis(db, company_id)
    return out


@router.put("/{company_id}")
async def put_page(company_id: UUID, body: PageIn, db: AsyncSession = Depends(get_db),
                   _u: User = Depends(check_permission("portfolio.home", "write"))):
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    company.portfolio_data = ph.normalize(body.data)
    await db.commit()
    return {"data": company.portfolio_data}
