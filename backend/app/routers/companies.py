"""
Companies («ניהול» → «חברות», docs/PROJECT_STATE.md §5.1).

slug: lowercase latin letters, digits and "-", unique; empty on create = generated from the name.
A parent may not be the company itself or one of its descendants. Delete removes the company's data
(see /usage) — sub-companies become top-level.
"""
import io
import logging
import re
import secrets
import unicodedata
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.user import User
from app.schemas.company import (CompanyCreate, CompanyImportResult, CompanyImportRow, CompanyRead, CompanyStats,
                                 CompanyUpdate, CompanyUsage)
from app.utils.audit_logger import log_audit_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companies", tags=["companies"])

# Everyone who works with a company's data needs its name and settings
COMPANY_READERS = ["companies", "portfolio.home", "portfolio.employees", "portfolio.kb", "portfolio.notes", "portfolio.network_map", "portfolio.diagram", "tickets.submit", "tickets.forms", "system.smtp"]

# Fields a portfolio editor may change without companies:write
PORTFOLIO_FIELDS = {"portfolio_data": "portfolio.home", "employee_settings": "portfolio.employees"}

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$")
SLUG_HELP = "מזהה (slug) — אותיות לטיניות קטנות, ספרות ומקף, עד 50 תווים"

# Excel import: exact header names (case / spaces ignored)
IMPORT_COLUMNS = {
    "name": {"name", "company", "company name", "company_name", "שם", "שם חברה", "שם החברה", "חברה", "ארגון", "שם ארגון", "לקוח", "שם לקוח"},
    "slug": {"slug", "identifier", "company slug", "מזהה", "סלאג", "מזהה (slug)", "קוד", "קוד חברה"},
    "parent": {"parent", "parent company", "חברת אם", "חברה ראשית", "שייכת ל", "שייך ל"},
    "is_active": {"active", "is active", "status", "פעילה", "פעיל", "סטטוס"},
}


def slugify(text: str) -> str:
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:50].strip("-")


async def _slug_taken(db: AsyncSession, slug: str, exclude: Optional[UUID] = None) -> bool:
    q = select(Company.id).where(Company.slug == slug)
    if exclude:
        q = q.where(Company.id != exclude)
    return (await db.execute(q.limit(1))).first() is not None


async def unique_slug(db: AsyncSession, name: str, taken: Optional[set] = None) -> str:
    """A free slug from the name (Hebrew names have no latin letters → company-xxxx)."""
    base = slugify(name)[:44] or "company"
    candidates = [base] if base != "company" else []
    candidates += [f"{base}-{i}" for i in range(2, 30)] + [f"{base}-{secrets.token_hex(3)}" for _ in range(5)]
    for c in candidates:
        if (taken is None or c not in taken) and not await _slug_taken(db, c):
            return c
    raise HTTPException(status_code=409, detail="לא ניתן ליצור מזהה פנוי — הזינו מזהה ידנית")


def _norm_slug(value: str) -> str:
    slug = (value or "").strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(status_code=422, detail=f"מזהה לא תקין: {SLUG_HELP}")
    return slug


def _norm_name(value: Optional[str]) -> str:
    name = re.sub(r"\s+", " ", value or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="שם החברה חובה")
    return name


async def _check_parent(db: AsyncSession, company_id: Optional[UUID], parent_id: Optional[UUID]) -> None:
    if parent_id is None:
        return
    if parent_id == company_id:
        raise HTTPException(status_code=422, detail="חברה לא יכולה להיות חברת האם של עצמה")
    parents = dict((await db.execute(select(Company.id, Company.parent_id))).all())
    if parent_id not in parents:
        raise HTTPException(status_code=422, detail="חברת האם לא נמצאה")
    seen, cur = set(), parent_id
    while cur is not None and cur not in seen:
        if cur == company_id:
            raise HTTPException(status_code=422, detail="חברת האם היא תת-חברה של החברה הזו — זה יוצר מעגל")
        seen.add(cur)
        cur = parents.get(cur)


async def _audit(request: Request, user: User, action: str, company_id, details: dict) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="companies",
                          target_id=str(company_id), ip_address=client_ip(request),
                          details=details)


# ---------- Excel import ----------

def _header_key(h: str) -> Optional[str]:
    h = re.sub(r"\s+", " ", (h or "").strip().lower())
    for key, names in IMPORT_COLUMNS.items():
        if h in names:
            return key
    return None


def _truthy(v) -> bool:
    s = str(v).strip().lower()
    return s not in ("0", "false", "no", "לא", "לא פעילה", "לא פעיל", "inactive", "מושבתת")


@router.get("/import-template")
async def import_template(_user: User = Depends(check_permission("companies", "write"))):
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "חברות"
    ws.sheet_view.rightToLeft = True
    ws.append(["שם חברה", "מזהה", "חברת אם", "פעילה"])
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.append(["חברה לדוגמה בע\"מ", "example", "", "כן"])
    for col, w in zip("ABCD", (32, 20, 28, 10)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename=companies-template.xlsx"})


@router.post("/import-excel", response_model=CompanyImportResult)
async def import_companies_excel(
    request: Request,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write")),
):
    """Columns by exact header (IMPORT_COLUMNS): name (required), slug (empty = generated), parent (name or slug), active."""
    from app.services.employee_import import SpreadsheetError, detect_header_row, read_sheets, table
    try:
        sheets = read_sheets(file.filename or "", await file.read())
        rows = next((r for r in sheets.values() if r), [])
        headers, data = table(rows, detect_header_row(rows))
    except SpreadsheetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    cols = {}
    for i, h in enumerate(headers):
        key = _header_key(h)
        if key and key not in cols:
            cols[key] = i
    if "name" not in cols:
        raise HTTPException(status_code=400, detail=f"לא נמצאה עמודת שם החברה (למשל «שם חברה»). כותרות בקובץ: {', '.join(h for h in headers if h) or '—'}")

    existing = (await db.execute(select(Company.id, Company.name, Company.slug))).all()
    by_name = {n.strip().lower(): i for i, n, _ in existing}
    by_slug = {s: i for i, _, s in existing}
    taken = set(by_slug)
    result, pending_parent = [], []

    def cell(r, key):
        i = cols.get(key)
        v = r[i] if i is not None and i < len(r) else None
        return "" if v is None else str(v).strip()

    for n, r in enumerate(data, start=2):
        name = re.sub(r"\s+", " ", cell(r, "name"))
        slug_in = cell(r, "slug").lower()
        if not name:
            result.append(CompanyImportRow(row=n, name="", slug=slug_in, status="error", message="שם חסר"))
            continue
        if name.lower() in by_name or (slug_in and slug_in in by_slug):
            result.append(CompanyImportRow(row=n, name=name, slug=slug_in, status="skipped", message="כבר קיימת"))
            continue
        if slug_in and not SLUG_RE.match(slug_in):
            result.append(CompanyImportRow(row=n, name=name, slug=slug_in, status="error", message=SLUG_HELP))
            continue
        slug = slug_in or await unique_slug(db, name, taken)
        company = Company(name=name[:255], slug=slug, is_active=_truthy(cell(r, "is_active")) if cell(r, "is_active") else True,
                          employee_settings={}, portfolio_data={})
        db.add(company)
        await db.flush()
        by_name[name.lower()] = company.id
        by_slug[slug] = company.id
        taken.add(slug)
        result.append(CompanyImportRow(row=n, name=name, slug=slug, status="created"))
        if cell(r, "parent"):
            pending_parent.append((company, cell(r, "parent"), result[-1]))

    for company, parent, row in pending_parent:
        pid = by_slug.get(parent.lower()) or by_name.get(parent.strip().lower())
        if pid and pid != company.id:
            company.parent_id = pid
        else:
            row.message = f"חברת האם «{parent}» לא נמצאה — נוצרה בלי חברת אם"
    await db.commit()
    imported = sum(1 for r in result if r.status == "created")
    skipped = sum(1 for r in result if r.status == "skipped")
    errors = sum(1 for r in result if r.status == "error")
    if imported:
        await _audit(request, current_user, "company_import", "-", {"imported": imported, "file": file.filename})
    return CompanyImportResult(imported=imported, skipped=skipped, errors=errors, rows=result,
                               message=f"נוספו {imported} חברות, דולגו {skipped}, שגיאות {errors}")


# ---------- CRUD ----------

@router.post("/", response_model=CompanyRead)
async def create_company(
    company: CompanyCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write")),
):
    data = company.model_dump()
    data["name"] = _norm_name(data["name"])
    if data.get("slug"):
        data["slug"] = _norm_slug(data["slug"])
        if await _slug_taken(db, data["slug"]):
            raise HTTPException(status_code=409, detail=f"המזהה «{data['slug']}» כבר בשימוש")
    else:
        data["slug"] = await unique_slug(db, data["name"])
    await _check_parent(db, None, data.get("parent_id"))
    data["employee_settings"] = data.get("employee_settings") or {}
    data["portfolio_data"] = data.get("portfolio_data") or {}
    db_company = Company(**data)
    db.add(db_company)
    await db.commit()
    await db.refresh(db_company)
    await _audit(request, current_user, "company_create", db_company.id, {"name": db_company.name, "slug": db_company.slug})
    return db_company


@router.get("/", response_model=list[CompanyRead])
async def get_companies(
    active_only: bool = False,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_any_permission(COMPANY_READERS, "read")),
):
    # There used to be limit=100: the 101st company disappeared from every list
    q = select(Company).order_by(func.lower(Company.name))
    if active_only:
        q = q.where(Company.is_active.isnot(False))
    return (await db.execute(q)).scalars().all()


@router.get("/stats", response_model=list[CompanyStats])
async def companies_stats(db: AsyncSession = Depends(get_db), _user: User = Depends(check_permission("companies", "read"))):
    from app.models.employee import Employee
    from app.models.knowledge_article import KnowledgeArticle
    from app.models.ticket import Ticket
    out: dict = {}
    for field, model in (("employees", Employee), ("articles", KnowledgeArticle), ("tickets", Ticket)):
        for cid, n in (await db.execute(select(model.company_id, func.count()).group_by(model.company_id))).all():
            if cid is not None:
                out.setdefault(cid, {})[field] = n
    return [CompanyStats(company_id=cid, **v) for cid, v in out.items()]


@router.get("/{company_id}", response_model=CompanyRead)
async def get_company(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_any_permission(COMPANY_READERS, "read")),
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return db_company


@router.put("/{company_id}", response_model=CompanyRead)
async def update_company(
    company_id: UUID,
    company_update: CompanyUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_any_permission(["companies", "portfolio.home", "portfolio.employees"], "write")),
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")

    update_data = company_update.model_dump(exclude_unset=True)
    if not user_can(current_user, "companies", "write"):
        # Portfolio editors change only their own section of the company record
        for field in update_data:
            key = PORTFOLIO_FIELDS.get(field)
            if not key or not user_can(current_user, key, "write"):
                raise HTTPException(status_code=403, detail=f"Write permission required for {field}")
    if "name" in update_data:
        update_data["name"] = _norm_name(update_data["name"])
    if "slug" in update_data:
        update_data["slug"] = _norm_slug(update_data["slug"] or "")
        if await _slug_taken(db, update_data["slug"], exclude=company_id):
            raise HTTPException(status_code=409, detail=f"המזהה «{update_data['slug']}» כבר בשימוש")
    if "parent_id" in update_data:
        await _check_parent(db, company_id, update_data["parent_id"])
    if update_data.get("is_active") is None:
        update_data.pop("is_active", None)
    if "portfolio_data" in update_data:
        from app.services.portfolio_home import normalize
        update_data["portfolio_data"] = normalize(update_data["portfolio_data"])
    for key, value in update_data.items():
        setattr(db_company, key, value)
    await db.commit()
    await db.refresh(db_company)
    changed = sorted(k for k in update_data if k not in ("portfolio_data", "employee_settings"))
    if changed:
        await _audit(request, current_user, "company_update", company_id, {k: str(update_data[k]) for k in changed})
    return db_company


@router.get("/{company_id}/usage", response_model=CompanyUsage)
async def company_usage(company_id: UUID, db: AsyncSession = Depends(get_db),
                        _user: User = Depends(check_permission("companies", "read"))):
    from app.models.company_note import CompanyNote
    from app.models.employee import Employee
    from app.models.form_schema import FormSchema
    from app.models.infrastructure_diagram import InfrastructureDiagram
    from app.models.knowledge_article import KnowledgeArticle
    from app.models.knowledge_folder import KnowledgeFolder
    from app.models.network_topology import NetworkTopology
    from app.models.smtp import SmtpConfig
    from app.models.ticket import Ticket
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")

    async def count(model, col="company_id"):
        return (await db.execute(select(func.count()).select_from(model).where(getattr(model, col) == company_id))).scalar() or 0

    return CompanyUsage(
        employees=await count(Employee), tickets=await count(Ticket), forms=await count(FormSchema),
        articles=await count(KnowledgeArticle), kb_folders=await count(KnowledgeFolder), notes=await count(CompanyNote),
        topologies=await count(NetworkTopology), diagrams=await count(InfrastructureDiagram), smtp=await count(SmtpConfig),
        children=await count(Company, "parent_id"))


@router.delete("/{company_id}")
async def delete_company(
    company_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write")),
):
    from app.models.employee import Employee
    from app.models.form_schema import FormSchema
    from app.models.smtp import SmtpConfig
    from app.models.ticket import Ticket
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    name = db_company.name
    # Tables without ON DELETE CASCADE; the rest (KB, notes, topologies, diagrams, VLAN colors) cascade in the DB
    for model in (SmtpConfig, Ticket, FormSchema, Employee):
        await db.execute(delete(model).where(model.company_id == company_id))
    await db.execute(Company.__table__.update().where(Company.parent_id == company_id).values(parent_id=None))
    await db.execute(delete(Company).where(Company.id == company_id))
    await db.commit()
    await _audit(request, current_user, "company_delete", company_id, {"name": name})
    return {"ok": True}
