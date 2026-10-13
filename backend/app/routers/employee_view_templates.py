"""
«עובדים» column-view templates for all companies (services/employee_view_templates.py).

GET the list: portfolio.employees read. Save / delete a template and apply it to every company: Creator only
(it changes every company's page). Apply to one company: portfolio.employees write.
"""
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, require_superuser
from app.models.company import Company
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services import employee_fields as ef
from app.services import employee_view_templates as vt
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/employee-view-templates", tags=["employees"])
read_perm = check_permission("portfolio.employees", "read")
write_perm = check_permission("portfolio.employees", "write")


async def _row(db: AsyncSession) -> SystemSettings:
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings()
        db.add(row)
        await db.flush()
    return row


@router.get("")
async def list_templates(db: AsyncSession = Depends(get_db), _u: User = Depends(read_perm)):
    return vt.normalize((await _row(db)).employee_view_templates)


class TemplateIn(BaseModel):
    name: str
    company_id: UUID
    columns: list[str]                 # field keys of that company, in order
    apply_all: bool = False
    main: bool = False


async def _apply_all(db: AsyncSession, t: dict, main: bool) -> dict:
    done = skipped = 0
    for c in (await db.execute(select(Company))).scalars().all():
        new, n = vt.apply(c.employee_settings, t, main)
        if new is None:
            skipped += 1
            continue
        c.employee_settings = new
        done += 1
    return {"companies": done, "skipped": skipped}


@router.post("")
async def save_template(body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    company = await db.get(Company, body.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    name = body.name.strip()[:ef.MAX_LABEL]
    cols = vt.from_columns(ef.normalize_settings(company.employee_settings), body.columns)
    if not name or not cols:
        raise HTTPException(status_code=422, detail="לתבנית חייבים שם ועמודות")
    row = await _row(db)
    items = vt.normalize(row.employee_view_templates)
    old = next((t for t in items if t["name"] == name), None)
    t = {"id": old["id"] if old else vt.new_id(), "name": name, "columns": cols, "by": user.username,
         "at": datetime.now(timezone.utc).isoformat()}
    items = [x for x in items if x["id"] != t["id"]] + [t]
    if len(items) > vt.MAX_TEMPLATES:
        raise HTTPException(status_code=422, detail=f"עד {vt.MAX_TEMPLATES} תבניות")
    row.employee_view_templates = items
    out = {"template": t}
    if body.apply_all:
        out.update(await _apply_all(db, t, body.main))
    else:
        new, _n = vt.apply(company.employee_settings, t, body.main)
        if new:
            company.employee_settings = new
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_VIEW_TEMPLATE", module="employees",
                          target_id=t["id"], details={"name": name, "apply_all": body.apply_all, "main": body.main, **{k: v for k, v in out.items() if k != "template"}})
    return out


class ApplyIn(BaseModel):
    company_id: Optional[UUID] = None   # None = every company (Creator)
    main: bool = False


@router.post("/{tid}/apply")
async def apply_template(tid: str, body: ApplyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    from app.dependencies import is_superuser
    t = next((x for x in vt.normalize((await _row(db)).employee_view_templates) if x["id"] == tid), None)
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    if body.company_id is None:
        if not is_superuser(user):
            raise HTTPException(status_code=403, detail="רק Creator מחיל תבנית על כל החברות")
        out = await _apply_all(db, t, body.main)
    else:
        company = await db.get(Company, body.company_id)
        if not company:
            raise HTTPException(status_code=404, detail="Company not found")
        new, n = vt.apply(company.employee_settings, t, body.main)
        if new is None:
            raise HTTPException(status_code=422, detail="אף עמודה של התבנית לא קיימת בחברה הזו")
        company.employee_settings = new
        out = {"companies": 1, "skipped": 0, "settings": new}
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_VIEW_TEMPLATE_APPLY", module="employees",
                          target_id=tid, details={"name": t["name"], "company": str(body.company_id or "all"), "main": body.main,
                                                  "companies": out["companies"], "skipped": out["skipped"]})
    return out


@router.delete("/{tid}")
async def delete_template(tid: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Removes the template only — the views already applied to companies stay (each company can delete its own)."""
    row = await _row(db)
    items = vt.normalize(row.employee_view_templates)
    if not any(t["id"] == tid for t in items):
        raise HTTPException(status_code=404, detail="Template not found")
    row.employee_view_templates = [t for t in items if t["id"] != tid]
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_VIEW_TEMPLATE_DELETE", module="employees", target_id=tid)
    return {"ok": True}
