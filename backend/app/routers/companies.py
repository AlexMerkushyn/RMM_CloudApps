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

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.user import User
from app.schemas.company import CompanyCreate, CompanyRead, CompanyStats, CompanyUpdate, CompanyUsage
from app.utils.audit_logger import log_audit_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companies", tags=["companies"])

# Everyone who works with a company's data needs its name and settings
COMPANY_READERS = ["companies", "portfolio.home", "portfolio.employees", "portfolio.kb", "portfolio.notes", "portfolio.network_map", "portfolio.diagram", "tickets.submit", "tickets.forms", "system.smtp"]

# Fields a portfolio editor may change without companies:write
PORTFOLIO_FIELDS = {"portfolio_data": "portfolio.home", "employee_settings": "portfolio.employees"}

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$")
SLUG_HELP = "מזהה (slug) — אותיות לטיניות קטנות, ספרות ומקף, עד 50 תווים"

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


# ---------- Excel import (services/company_import.py, docs/PORTFOLIO_HOME.md § Импорт) ----------

async def _system(db: AsyncSession):
    from app.models.system_settings import SystemSettings
    return (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()


async def _home_template(db: AsyncSession, template_id: Optional[int] = None):
    """(row, structure) of the chosen «דף הבית» template — the default one when none is chosen."""
    from app.models.portfolio_home import PortfolioHomeTemplate
    from app.routers.portfolio_home import default_template
    from app.services import portfolio_home as ph
    if template_id:
        t = await db.get(PortfolioHomeTemplate, template_id)
        if not t:
            raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
        return t, ph.as_template(t.data)
    return await default_template(db)


def _read_sheet(filename: str, data: bytes, sheet: Optional[str], header_row: Optional[int]):
    from app.services import employee_import as ei
    sheets = ei.read_sheets(filename, data)
    names = list(sheets)
    name = sheet if sheet in sheets else next((n for n in names if sheets[n]), names[0])
    rows = sheets[name]
    hdr = (header_row - 1) if header_row else ei.detect_header_row(rows)
    headers, body = ei.table(rows, hdr)
    return names, name, hdr, headers, body


async def _load_sheet(file: UploadFile, sheet: Optional[str], header_row: Optional[int]):
    from app.services import employee_import as ei
    data = await file.read(ei.MAX_BYTES + 1)
    try:
        return await run_in_threadpool(_read_sheet, file.filename or "", data, sheet, header_row)
    except ei.SpreadsheetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/import-template")
async def import_template(db: AsyncSession = Depends(get_db), _user: User = Depends(check_permission("companies", "write"))):
    """An Excel with the company columns + every «דף הבית» field of the template + one contact."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from app.services import company_import as ci
    cat = ci.catalog((await _home_template(db))[1])
    labels = [f["label"] for f in cat["fields"]]
    headers = ["שם חברה", "מזהה", "חברת אם", "פעילה", "תיאור", "תגיות"]
    headers += [f"{f['label']} ({f['section']})" if labels.count(f["label"]) > 1 else f["label"] for f in cat["fields"]]
    headers += ["איש קשר", "טלפון איש קשר", "מייל איש קשר", "תפקיד איש קשר"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "חברות"
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    ws.append(["חברה לדוגמה בע\"מ", "example", "", "כן", "משרד עורכי דין, 15 עמדות", "VIP, הסכם שעות"])
    for i in range(1, len(headers) + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(14, min(32, len(headers[i - 1]) + 4))
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename=companies-template.xlsx"})


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), sheet: Optional[str] = Form(None), header_row: Optional[int] = Form(None),
                         template_id: Optional[int] = Form(None),
                         db: AsyncSession = Depends(get_db), _user: User = Depends(check_permission("companies", "write"))):
    """Columns of the file with samples and the suggested target of each (nothing is saved)."""
    from app.services import company_import as ci
    from app.services import employee_fields as ef
    names, name, hdr, headers, body = await _load_sheet(file, sheet, header_row)
    if not body:
        raise HTTPException(status_code=400, detail="אין שורות נתונים מתחת לשורת הכותרות")
    _, template = await _home_template(db, template_id)
    s = await _system(db)
    samples = [[row[i] if i < len(row) else None for row in body[:30]] for i in range(len(headers))]
    suggestions = ci.suggest(template, headers, samples, (s.company_import_mapping if s else None) or {})
    columns = []
    for i, header in enumerate(headers):
        shown = [ef.plain_text(v) for v in samples[i] if ef.plain_text(v)][:4]
        filled = sum(1 for row in body if i < len(row) and ef.plain_text(row[i]))
        columns.append({"index": i, "header": header, "samples": shown, "filled": filled, **suggestions[i]})
    return {"filename": file.filename, "sheets": names, "sheet": name, "header_row": hdr + 1, "rows": len(body),
            "columns": columns, "catalog": ci.catalog(template)}


class ImportMapping(BaseModel):
    index: int
    target: str
    label: Optional[str] = None        # __new__: the field's name (default: the header)
    type: Optional[str] = None         # __new__: its «דף הבית» type
    section: Optional[str] = None      # __new__: the section (an existing one or a new title)


class ImportOptions(BaseModel):
    sheet: Optional[str] = None
    header_row: Optional[int] = None
    mapping: list[ImportMapping]
    mode: str = Field("skip", pattern="^(skip|update)$")     # an existing company (same name / slug): skip / fill its page
    dry_run: bool = False
    remember: bool = True
    add_to_template: bool = True
    template_id: Optional[int] = None     # the «דף הבית» template of new companies (default: the default one)


@router.post("/import")
async def import_companies(request: Request, file: UploadFile = File(...), options: str = Form(...),
                           db: AsyncSession = Depends(get_db), current_user: User = Depends(check_permission("companies", "write"))):
    """
    One row = one company. Values go to the company / its «דף הבית» by the reviewed mapping. dry_run=true returns the
    same report without writing. New fields are added to the pages (and, with add_to_template, to the chosen template);
    with remember the header → target choices are kept for the next import.
    """
    import json
    from app.services import company_import as ci
    from app.services import employee_fields as ef
    from app.services import portfolio_home as ph
    try:
        opts = ImportOptions.model_validate(json.loads(options))
    except Exception:
        raise HTTPException(status_code=422, detail="אפשרויות ייבוא לא תקינות")
    _, _, _, headers, body = await _load_sheet(file, opts.sheet, opts.header_row)
    tpl_row, template = await _home_template(db, opts.template_id)
    types = {f["key"]: f["type"] for f in ci.catalog(template)["fields"]}

    # column → (kind, spec)
    cols: dict[int, tuple] = {}
    new_fields: list[dict] = []
    used: set = set()
    for m in opts.mapping:
        if m.index < 0 or m.index >= len(headers) or m.target == "__ignore__":
            continue
        if m.target == "__new__":
            label = (m.label or headers[m.index] or f"עמודה {m.index + 1}").strip()[: ph.SHORT]
            section = (m.section or ci.NEW_SECTION).strip()[: ph.SHORT] or ci.NEW_SECTION
            type_ = m.type if m.type in ph.FIELD_TYPES else "text"
            key = ci.field_key(section, label)
            if key in used or key in types:
                cols[m.index] = ("field", (section, label, types.get(key, type_)))
                used.add(key)
                continue
            used.add(key)
            new_fields.append({"section": section, "label": label, "type": type_})
            cols[m.index] = ("field", (section, label, type_))
            continue
        if not ci.valid_target(template, m.target):
            raise HTTPException(status_code=422, detail=f"יעד לא מוכר: {m.target}")
        if m.target in used:
            raise HTTPException(status_code=422, detail=f"«{headers[m.index] or m.index + 1}»: היעד נבחר ליותר מעמודה אחת")
        used.add(m.target)
        if m.target in ci.PROPS:
            cols[m.index] = ("prop", m.target)
        elif m.target.startswith("contact:"):
            cols[m.index] = ("contact", ci.parse_contact_key(m.target))
        else:
            section, label = ci.parse_field_key(m.target)
            cols[m.index] = ("field", (section, label, types[m.target]))
    if "name" not in used:
        raise HTTPException(status_code=422, detail="בחרו את העמודה של שם החברה")

    existing = (await db.execute(select(Company))).scalars().all()
    by_name = {c.name.strip().lower(): c for c in existing}
    by_slug = {c.slug: c for c in existing}
    parents = {c.id: c.parent_id for c in existing}
    taken = set(by_slug)
    rows: list[dict] = []
    counts = {"create": 0, "update": 0, "skip": 0, "error": 0}
    pending_parent: list = []
    seen_names: dict[str, int] = {}

    for n, row in enumerate(body, start=1):
        cell = lambda i: row[i] if i < len(row) else None  # noqa: E731
        props = {k: ef.plain_text(cell(i)) for i, (kind, k) in cols.items() if kind == "prop"}
        name = re.sub(r"\s+", " ", props.get("name", "")).strip()[:255]
        slug_in = props.get("slug", "").strip().lower()
        rep = {"row": n, "name": name or "—", "action": "", "reason": "", "problems": []}
        if not name:
            rep.update(action="error", reason="שם החברה ריק")
        elif name.lower() in seen_names:
            rep.update(action="error", reason=f"כפול בקובץ (שורה {seen_names[name.lower()]})")
        elif slug_in and not SLUG_RE.match(slug_in):
            rep.update(action="error", reason=SLUG_HELP)
        if rep["action"]:
            counts["error"] += 1
            rows.append(rep)
            continue
        seen_names[name.lower()] = n
        company = by_name.get(name.lower()) or (by_slug.get(slug_in) if slug_in else None)
        if company and opts.mode == "skip":
            rep.update(action="skip", reason="החברה כבר קיימת")
            counts["skip"] += 1
            rows.append(rep)
            continue

        page = ph.from_template(template) if not company or ph.is_empty(company.portfolio_data) else ph.normalize(company.portfolio_data)
        contacts: dict[int, dict] = {}
        for i, (kind, spec) in cols.items():
            if kind == "field":
                section, label, type_ = spec
                value, problem = ci.coerce(type_, cell(i))
                if problem:
                    rep["problems"].append(f"{label}: {problem}")
                ci.set_field(page, section, label, type_, value)
            elif kind == "contact":
                slot, prop = spec
                value = ef.phone_text(cell(i)) if prop == "phone" else ef.plain_text(cell(i))
                contacts.setdefault(slot, {})[prop] = value[: ph.VALUE]
        ci.set_contacts(page, contacts)
        if props.get("about"):
            page["about"] = props["about"]
        if props.get("tags"):
            page["tags"] = list(dict.fromkeys([*page.get("tags", []), *(t.strip() for t in re.split(r"[,;\n]", props["tags"]) if t.strip())]))
        page = ph.normalize(page)
        active = None
        if props.get("is_active"):
            low = props["is_active"].lower()
            active = low not in ("0", "false", "no", "לא", "לא פעילה", "לא פעיל", "inactive", "מושבתת")

        if company:
            rep.update(action="update", reason="החברה קיימת — הדף עודכן")
            if not opts.dry_run:
                company.portfolio_data = page
                if active is not None:
                    company.is_active = active
            target = company
        else:
            if slug_in and slug_in in taken:
                rep.update(action="error", reason=f"המזהה «{slug_in}» כבר בשימוש")
                counts["error"] += 1
                rows.append(rep)
                continue
            slug = slug_in or await unique_slug(db, name, taken)
            taken.add(slug)
            rep.update(action="create", reason=f"מזהה: {slug}")
            target = Company(name=name, slug=slug, is_active=True if active is None else active, employee_settings={}, portfolio_data=page)
            if not opts.dry_run:
                db.add(target)
                await db.flush()
                parents[target.id] = None
            by_name[name.lower()] = target
            by_slug[slug] = target
        counts[rep["action"]] += 1
        rows.append(rep)
        if props.get("parent"):
            pending_parent.append((target, props["parent"], rep))

    for company, parent, rep in pending_parent:
        p = by_slug.get(parent.strip().lower()) or by_name.get(parent.strip().lower())
        if not p or p is company:
            rep["problems"].append(f"חברת האם «{parent}» לא נמצאה — נשארה בלי שינוי")
            continue
        if opts.dry_run:
            continue
        cur, seen = p.id, set()
        while cur is not None and cur not in seen:       # the parent may not be one of the company's descendants
            if cur == company.id:
                break
            seen.add(cur)
            cur = parents.get(cur)
        if cur == company.id:
            rep["problems"].append(f"«{parent}» היא תת-חברה של החברה — חברת האם לא שונתה")
            continue
        company.parent_id = p.id
        parents[company.id] = p.id

    contacts_used = any(kind == "contact" for kind, _ in cols.values())
    if not opts.dry_run:
        s = await _system(db)
        if tpl_row is not None and opts.add_to_template and (new_fields or contacts_used):
            tpl_row.data = ci.add_to_template(template, new_fields, contacts_used)
        if s and opts.remember:
            saved = dict(s.company_import_mapping or {})
            for m in opts.mapping:
                if 0 <= m.index < len(headers) and headers[m.index]:
                    saved[ci.norm(headers[m.index])] = {"target": m.target, "label": m.label, "type": m.type, "section": m.section}
            s.company_import_mapping = dict(list(saved.items())[-300:])
        await db.commit()
        if counts["create"] or counts["update"]:
            await _audit(request, current_user, "company_import", "-", {"created": counts["create"], "updated": counts["update"], "file": file.filename})
    return {"dry_run": opts.dry_run, "counts": counts, "total_rows": len(rows), "rows": rows[:1000],
            "new_fields": [f"{f['label']} ({f['section']})" for f in new_fields],
            "warnings": sum(1 for r in rows if r["problems"])}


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
