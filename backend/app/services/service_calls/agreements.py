"""
Service agreements and plans (CONCEPT.md §11, stage 3a). Kept forever with every version: an agreement is never deleted — it
ends by «בתוקף עד»; every save bumps `version` and writes the whole agreement to `svc_agreement_versions` with the reason.
A plan is named default terms an agreement starts from (the form copies them; the agreement keeps its own copy).
Tickets keep the version they arrived under (services/service_calls/sla.snapshot_of) — a save here never rewrites them.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.service_calls import SvcAgreement, SvcAgreementVersion, SvcPlan
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

MAX_ESCALATION = 10


def _date(v, label: str, required: bool) -> Optional[date]:
    if v in (None, ""):
        if required:
            raise ActionError(422, f"{label} — חובה")
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ActionError(422, f"{label}: תאריך לא תקין")


def _terms(raw) -> dict:
    try:
        return cfg.normalize_terms(raw, strict=True)
    except cfg.SettingsError as e:
        raise ActionError(422, str(e))


async def check(db: AsyncSession, body: dict, company_id=None) -> dict:
    """A person's form → the columns (raises ActionError with a Hebrew text)."""
    if company_id is None:
        try:
            company_id = uuid.UUID(str(body.get("company_id") or ""))
        except ValueError:
            raise ActionError(422, "בוחרים חברה")
        if await db.get(Company, company_id) is None:
            raise ActionError(422, "החברה לא נמצאה")
    out = {"company_id": company_id, "title": (body.get("title") or "").strip()[:120] or None,
           "valid_from": _date(body.get("valid_from"), "בתוקף מ", True), "valid_to": _date(body.get("valid_to"), "בתוקף עד", False),
           "vip": bool(body.get("vip")), "terms": _terms(body.get("terms")), "notes": (body.get("notes") or "").strip()[:4000] or None}
    if out["valid_to"] and out["valid_to"] < out["valid_from"]:
        raise ActionError(422, "«בתוקף עד» לפני «בתוקף מ»")
    plan_id = body.get("plan_id")
    if plan_id in (None, ""):
        out["plan_id"] = None
    else:
        plan = await db.get(SvcPlan, int(plan_id)) if str(plan_id).isdigit() else None
        if plan is None:
            raise ActionError(422, "התוכנית לא נמצאה")
        out["plan_id"] = plan.id
    ids = []
    for x in (body.get("escalation") or [])[:MAX_ESCALATION]:
        try:
            ids.append(uuid.UUID(str(x)))
        except ValueError:
            raise ActionError(422, "איש קשר לא תקין")
    if ids:
        found = {e.id for e in (await db.execute(select(Employee).where(Employee.id.in_(ids), Employee.company_id == company_id))).scalars()}
        if len(found) != len(set(ids)):
            raise ActionError(422, "אנשי הקשר לאסקלציה — רק עובדים של החברה הזאת")
    out["escalation"] = [str(i) for i in dict.fromkeys(ids)]
    return out


def _data(ag: SvcAgreement) -> dict:
    return {"company_id": str(ag.company_id), "plan_id": ag.plan_id, "title": ag.title, "valid_from": ag.valid_from.isoformat(),
            "valid_to": ag.valid_to.isoformat() if ag.valid_to else None, "vip": ag.vip, "terms": ag.terms, "escalation": ag.escalation,
            "notes": ag.notes}


async def create(db: AsyncSession, user: User, body: dict) -> SvcAgreement:
    vals = await check(db, body)
    ag = SvcAgreement(**vals, version=1, created_by=user.username, updated_by=user.username)
    db.add(ag)
    await db.flush()
    db.add(SvcAgreementVersion(agreement_id=ag.id, version=1, data=_data(ag), reason="נוצר", by=user.username))
    await db.commit()
    return ag


async def update(db: AsyncSession, ag: SvcAgreement, user: User, body: dict) -> SvcAgreement:
    if int(body.get("version") or 0) != ag.version:
        raise ActionError(409, "ההסכם השתנה בינתיים — טוענים מחדש")
    reason = (body.get("reason") or "").strip()
    if not reason:
        raise ActionError(422, "כותבים מה השתנה ולמה")
    vals = await check(db, body, company_id=ag.company_id)       # an agreement never moves to another company
    vals.pop("company_id")
    for k, v in vals.items():
        setattr(ag, k, v)
    ag.version, ag.updated_by = ag.version + 1, user.username
    db.add(SvcAgreementVersion(agreement_id=ag.id, version=ag.version, data=_data(ag), reason=reason[:2000], by=user.username))
    await db.commit()
    return ag


def status_of(ag: SvcAgreement, today: date) -> str:
    if ag.valid_from > today:
        return "future"
    if ag.valid_to and ag.valid_to < today:
        return "ended"
    return "active"


STATUS_LABELS = {"active": "בתוקף", "future": "עתידי", "ended": "הסתיים"}


def row(ag: SvcAgreement, company: Optional[str], plan: Optional[str], today: date) -> dict:
    st = status_of(ag, today)
    return {"id": ag.id, "company_id": str(ag.company_id), "company": company, "plan_id": ag.plan_id, "plan": plan, "title": ag.title,
            "valid_from": ag.valid_from.isoformat(), "valid_to": ag.valid_to.isoformat() if ag.valid_to else None, "vip": ag.vip,
            "terms": cfg.normalize_terms(ag.terms), "escalation": ag.escalation or [], "notes": ag.notes, "version": ag.version,
            "status": st, "status_label": STATUS_LABELS[st], "updated_by": ag.updated_by,
            "updated_at": ag.updated_at.isoformat() if ag.updated_at else None}


async def listing(db: AsyncSession, today: date, company_id=None) -> list[dict]:
    q = select(SvcAgreement, Company.name, SvcPlan.name).join(Company, Company.id == SvcAgreement.company_id).outerjoin(SvcPlan, SvcPlan.id == SvcAgreement.plan_id)
    if company_id is not None:
        q = q.where(SvcAgreement.company_id == company_id)
    rows = (await db.execute(q.order_by(Company.name, SvcAgreement.valid_from.desc()))).all()
    return [row(a, c, p, today) for a, c, p in rows]


async def versions(db: AsyncSession, ag: SvcAgreement) -> list[dict]:
    rows = (await db.execute(select(SvcAgreementVersion).where(SvcAgreementVersion.agreement_id == ag.id).order_by(SvcAgreementVersion.version.desc()))).scalars()
    return [{"version": v.version, "reason": v.reason, "by": v.by, "at": v.at.isoformat(), "data": v.data} for v in rows]


# ---------- plans ----------

async def save_plan(db: AsyncSession, user: User, body: dict, plan: Optional[SvcPlan] = None) -> SvcPlan:
    name = (body.get("name") or "").strip()[:80]
    if not name:
        raise ActionError(422, "שם התוכנית — חובה")
    other = (await db.execute(select(SvcPlan).where(SvcPlan.name == name))).scalars().first()
    if other is not None and (plan is None or other.id != plan.id):
        raise ActionError(409, "כבר יש תוכנית בשם הזה")
    terms = _terms(body.get("terms"))
    if plan is None:
        plan = SvcPlan(name=name, terms=terms, active=bool(body.get("active", True)), updated_by=user.username)
        db.add(plan)
    else:
        plan.name, plan.terms, plan.active, plan.updated_by = name, terms, bool(body.get("active", True)), user.username
    await db.commit()
    return plan


def plan_row(p: SvcPlan) -> dict:
    return {"id": p.id, "name": p.name, "terms": cfg.normalize_terms(p.terms), "active": p.active, "updated_by": p.updated_by}


def period_start(period: str, today: date) -> date:
    """The current bank period (Israel's date): the 1st of the month / of the quarter."""
    if period == "quarter":
        return date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
    return date(today.year, today.month, 1)
