"""
«נהלי עבודה» of a company (owner 2026-10-21; docs/WORK_PROCEDURES.md): a «תיק לקוח» tab with three columns — critical (red),
important (yellow), other (green). A procedure is rich text (the article editor; HTML stored through kb_html, like every
article) and may ask chosen users to «read, understand and approve», with a due date and an optional quiz — the rules of
«מאגר מידע פנימי» (routers/internal_kms.py: normalize_quiz, the e-mails through the system SMTP). The correct answers never
reach who takes the quiz.

A child company (`companies.parent_id`) also shows every procedure of its main company / companies (owner 2026-11-26,
`services/company_tree`): read and approve there, `inherited` names the owner company; it is edited / ordered / deleted only in its
own company (`_procedure(..., inherited=True)` only for the read endpoints).

Permission `portfolio.work_procedures`: read — see the procedures and answer what one was asked; write — edit / order, ask to
approve, remind, see the answers. Adding and deleting have their own permissions (owner 2026-12-04, migration b3d5f7h9j1l4 gave
them to every group with write): `portfolio.work_procedures_add` / `portfolio.work_procedures_delete` (none / write), each on top
of read of the tab.

GET    /companies/{cid}/work-procedures                    the list (three levels, my status, the answers' counts for writers)
GET    /companies/{cid}/work-procedures/{pid}              one (content; the quiz without the answers for readers)
POST   /companies/{cid}/work-procedures                    add                                                    add + read
PUT    /companies/{cid}/work-procedures/{pid}              change (assignees, «reconfirm» asks everyone again)    write
DELETE /companies/{cid}/work-procedures/{pid}                                                                     delete + read
PUT    /companies/{cid}/work-procedures/order              [{id, level, order}] — drag between / inside columns    write
GET    /companies/{cid}/work-procedures/{pid}/confirmations                                                       write
POST   /companies/{cid}/work-procedures/{pid}/confirm      my answer {status, comment, answers}                   read
POST   /companies/{cid}/work-procedures/{pid}/remind       a reminder to who did not approve                       write
GET    /work-procedures/assignable-users                   who may be asked (active, can read the tab)            write or add
GET    /work-procedures/mine                               what waits for my approval (every company)             read
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.user import User
from app.models.work_procedure import LEVELS, WorkProcedure, WorkProcedureConfirmation
from app.services import company_tree
from app.utils.audit_logger import log_audit_event

router = APIRouter(tags=["work-procedures"])
read_perm = check_permission("portfolio.work_procedures", "read")
write_perm = check_permission("portfolio.work_procedures", "write")
add_perm = check_permission("portfolio.work_procedures_add", "write")          # owner 2026-12-04: adding is its own permission
delete_perm = check_permission("portfolio.work_procedures_delete", "write")    # and so is deleting
assign_perm = check_any_permission(["portfolio.work_procedures", "portfolio.work_procedures_add"], "write")   # the editor's user list
LEVEL_HE = {"critical": "נוהל קריטי", "important": "נוהל חשוב", "other": "נוהל נוסף"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProcedureIn(BaseModel):
    level: Optional[str] = Field(None, pattern="^(critical|important|other)$")
    title: Optional[str] = Field(None, max_length=300)
    content: Optional[str] = None
    assignees: Optional[List[UUID]] = None           # who must read and approve (None = unchanged)
    confirm_due_at: Optional[date] = None
    confirm_quiz: Optional[list] = None
    clear_due: bool = False
    reconfirm: bool = False                          # a real change: everyone answers again


class OrderItem(BaseModel):
    id: UUID
    level: str = Field(..., pattern="^(critical|important|other)$")
    order: int


class ConfirmIn(BaseModel):
    status: str = Field("confirmed", pattern="^(confirmed|question)$")
    comment: Optional[str] = Field(None, max_length=2000)
    answers: Optional[List[int]] = None


async def _company(db: AsyncSession, cid: UUID) -> Company:
    c = await db.get(Company, cid)
    if not c:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return c


async def _procedure(db: AsyncSession, cid: UUID, pid: UUID, inherited: bool = False) -> WorkProcedure:
    """The company's own procedure; with `inherited` also one of its main company's (read / approve only)."""
    p = await db.get(WorkProcedure, pid)
    if not p or (p.company_id != cid and not (inherited and p.company_id in await company_tree.with_ancestors(db, cid))):
        raise HTTPException(status_code=404, detail="הנוהל לא נמצא")
    return p


async def _names(db: AsyncSession, ids) -> dict:
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    return {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()}


async def _assignable(db: AsyncSession, ids) -> list:
    """Users that may be asked: active and able to read the tab (others could not open the procedure)."""
    ids = list(dict.fromkeys(ids or []))
    if not ids:
        return []
    users = (await db.execute(select(User).options(selectinload(User.group)).where(User.id.in_(ids), User.is_active.isnot(False)))).scalars().all()
    return [u.id for u in users if user_can(u, "portfolio.work_procedures", "read")]


def _out(p: WorkProcedure, user: User, names: dict, mine: Optional[WorkProcedureConfirmation] = None, counts: Optional[dict] = None,
         full: bool = False, owner: Optional[Company] = None) -> dict:
    """`owner` — the main company the procedure comes from when it is shown in a child company (then read-only here)."""
    writer = user_can(user, "portfolio.work_procedures", "write")
    out = {"id": str(p.id), "company_id": str(p.company_id), "level": p.level, "title": p.title, "order": p.order,
           "updated_at": (p.updated_at or p.created_at).isoformat() if (p.updated_at or p.created_at) else None,
           "updated_by": names.get(p.updated_by or p.created_by), "confirm_due_at": p.confirm_due_at.isoformat() if p.confirm_due_at else None,
           "has_quiz": bool(p.confirm_quiz), "can_edit": writer and owner is None,
           "inherited": {"company_id": str(owner.id), "company": owner.name} if owner else None,
           "my": {"status": mine.status, "comment": mine.comment, "attempts": mine.quiz_attempts} if mine else None}
    if counts is not None:
        out["confirmations"] = counts
    if full:
        out["content"] = p.content
        # the correct answers never reach who takes the quiz
        out["confirm_quiz"] = p.confirm_quiz if writer else [{"q": q["q"], "options": q["options"]} for q in (p.confirm_quiz or [])]
    return out


async def _counts(db: AsyncSession, ids) -> dict:
    out: dict = {}
    for pid, status, n in (await db.execute(select(WorkProcedureConfirmation.procedure_id, WorkProcedureConfirmation.status, func.count())
                                            .where(WorkProcedureConfirmation.procedure_id.in_(list(ids) or [uuid.uuid4()]))
                                            .group_by(WorkProcedureConfirmation.procedure_id, WorkProcedureConfirmation.status))).all():
        c = out.setdefault(pid, {"total": 0, "confirmed": 0, "question": 0, "pending": 0})
        c["total"] += n
        c[status] = c.get(status, 0) + n
    return out


async def _audit(request: Request, user: User, action: str, company: Company, details: dict) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="portfolio.work_procedures",
                          target_id=str(company.id), ip_address=client_ip(request), details={"company": company.name, **details})


async def _notify(db: AsyncSession, company: Company, p: WorkProcedure, user_ids, by: User, again: bool = False) -> None:
    """E-mail to the users asked to read and approve (never blocks the save)."""
    from app.routers.internal_kms import _esc, _mail, _portal_url
    ids = list(user_ids or [])
    if not ids:
        return
    to = [e for (e,) in (await db.execute(select(User.email).where(User.id.in_(ids), User.email.isnot(None)))).all() if e]
    url = await _portal_url(db)
    due = f" עד {p.confirm_due_at.strftime('%d/%m/%Y')}" if p.confirm_due_at else ""
    await _mail(db, to, f"{'עודכן — ' if again else ''}לקריאה ואישור: {LEVEL_HE.get(p.level, 'נוהל')} של {company.name} — {p.title}",
                f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>{_esc(by.full_name or by.username)} ביקש/ה ממך לקרוא, להבין ולאשר"
                f"{due} את {_esc(LEVEL_HE.get(p.level, 'הנוהל'))} «{_esc(p.title)}» של {_esc(company.name)}"
                f"{' (הנוהל עודכן — יש לאשר שוב)' if again else ''}.</p>"
                + (f"<p><a href='{url}/portfolio/{company.id}/procedures?open={p.id}'>לפתיחת הנוהל</a> — בסופו «קראתי, הבנתי ומאשר/ת»"
                   f"{' ובוחן קצר' if p.confirm_quiz else ''}.</p>" if url else "") + "</div>")


async def _set_assignees(db: AsyncSession, p: WorkProcedure, wanted_ids, by: User) -> list:
    """The assignees become exactly `wanted_ids` (usable users only); returns the ones added now (they get the e-mail)."""
    wanted = set(await _assignable(db, wanted_ids))
    rows = (await db.execute(select(WorkProcedureConfirmation).where(WorkProcedureConfirmation.procedure_id == p.id))).scalars().all()
    have = {r.user_id for r in rows}
    for r in rows:
        if r.user_id not in wanted:
            await db.delete(r)
    added = [u for u in wanted if u not in have]
    for u in added:
        db.add(WorkProcedureConfirmation(procedure_id=p.id, user_id=u, assigned_by=by.id))
    return added


# ───────────────────────── the list and one procedure ─────────────────────────

@router.get("/companies/{company_id}/work-procedures")
async def listing(company_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(read_perm)):
    await _company(db, company_id)
    parents = {c.id: c for c in await company_tree.ancestors(db, company_id)}
    rows = (await db.execute(select(WorkProcedure).where(WorkProcedure.company_id.in_([company_id, *parents]))
                             .order_by(WorkProcedure.order, WorkProcedure.created_at))).scalars().all()
    # the company's own first, then its main company's (nearest first) — each keeps its own order
    rank = {cid: i for i, cid in enumerate([company_id, *parents])}
    rows = sorted(rows, key=lambda p: rank[p.company_id])
    mine = {c.procedure_id: c for c in (await db.execute(select(WorkProcedureConfirmation).where(
        WorkProcedureConfirmation.user_id == user.id, WorkProcedureConfirmation.procedure_id.in_([p.id for p in rows] or [uuid.uuid4()])))).scalars()}
    counts = await _counts(db, [p.id for p in rows]) if user_can(user, "portfolio.work_procedures", "write") else None
    names = await _names(db, [p.updated_by or p.created_by for p in rows])
    return [_out(p, user, names, mine.get(p.id), (counts or {}).get(p.id, {"total": 0, "confirmed": 0, "question": 0, "pending": 0})
                 if counts is not None else None, owner=parents.get(p.company_id)) for p in rows]


@router.get("/companies/{company_id}/work-procedures/{procedure_id}")
async def one(company_id: UUID, procedure_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(read_perm)):
    p = await _procedure(db, company_id, procedure_id, inherited=True)
    owner = await db.get(Company, p.company_id) if p.company_id != company_id else None
    mine = (await db.execute(select(WorkProcedureConfirmation).where(WorkProcedureConfirmation.procedure_id == p.id,
                                                                     WorkProcedureConfirmation.user_id == user.id))).scalars().first()
    counts = (await _counts(db, [p.id])).get(p.id) if user_can(user, "portfolio.work_procedures", "write") else None
    out = _out(p, user, await _names(db, [p.updated_by or p.created_by]), mine, counts, full=True, owner=owner)
    if out["can_edit"]:
        out["assignees"] = [str(u) for (u,) in (await db.execute(select(WorkProcedureConfirmation.user_id).where(
            WorkProcedureConfirmation.procedure_id == p.id))).all()]
    return out


@router.post("/companies/{company_id}/work-procedures")
async def create(company_id: UUID, body: ProcedureIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(add_perm),
                 _r: User = Depends(read_perm)):
    from app.routers.internal_kms import normalize_quiz
    from app.utils.kb_html import prepare_article_html
    company = await _company(db, company_id)
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="צריך כותרת לנוהל")
    level = body.level or "other"
    last = (await db.execute(select(func.coalesce(func.max(WorkProcedure.order), 0)).where(
        WorkProcedure.company_id == company_id, WorkProcedure.level == level))).scalar() or 0
    p = WorkProcedure(id=uuid.uuid4(), company_id=company_id, level=level, title=title[:300], content=prepare_article_html(body.content or ""),
                      order=last + 1, confirm_due_at=body.confirm_due_at, confirm_quiz=normalize_quiz(body.confirm_quiz),
                      created_by=user.id, updated_by=user.id)
    db.add(p)
    await db.flush()
    added = await _set_assignees(db, p, body.assignees or [], user) if body.assignees else []
    await db.commit()
    await db.refresh(p)
    await _notify(db, company, p, added, user)
    await _audit(request, user, "WORK_PROCEDURE_CREATE", company, {"title": p.title, "level": p.level, "assignees": len(added)})
    return await one(company_id, p.id, db, user)


@router.put("/companies/{company_id}/work-procedures/order")
async def order(company_id: UUID, body: List[OrderItem], request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    company = await _company(db, company_id)
    rows = {p.id: p for p in (await db.execute(select(WorkProcedure).where(WorkProcedure.company_id == company_id))).scalars()}
    for it in body:
        p = rows.get(it.id)
        if p is None:
            raise HTTPException(status_code=404, detail="נוהל לא נמצא")
        p.level, p.order = it.level, it.order
    await db.commit()
    await _audit(request, user, "WORK_PROCEDURE_ORDER", company, {"items": len(body)})
    return {"ok": True}


@router.put("/companies/{company_id}/work-procedures/{procedure_id}")
async def update(company_id: UUID, procedure_id: UUID, body: ProcedureIn, request: Request, db: AsyncSession = Depends(get_db),
                 user: User = Depends(write_perm)):
    from app.routers.internal_kms import normalize_quiz
    from app.utils.kb_html import prepare_article_html
    company = await _company(db, company_id)
    p = await _procedure(db, company_id, procedure_id)
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(status_code=422, detail="צריך כותרת לנוהל")
        p.title = body.title.strip()[:300]
    if body.level is not None:
        p.level = body.level
    if body.content is not None:
        p.content = prepare_article_html(body.content)
    if body.confirm_quiz is not None:
        p.confirm_quiz = normalize_quiz(body.confirm_quiz)
    if body.confirm_due_at is not None or body.clear_due:
        p.confirm_due_at = None if body.clear_due else body.confirm_due_at
    p.updated_by = user.id
    added = await _set_assignees(db, p, body.assignees, user) if body.assignees is not None else []
    again = []
    if body.reconfirm:
        for c in (await db.execute(select(WorkProcedureConfirmation).where(WorkProcedureConfirmation.procedure_id == p.id))).scalars():
            if c.user_id not in added:
                c.status, c.comment, c.responded_at, c.reminded_at, c.quiz_attempts = "pending", None, None, None, 0
                again.append(c.user_id)
    await db.commit()
    await db.refresh(p)                     # updated_at is set by the database
    await _notify(db, company, p, added, user)
    await _notify(db, company, p, again, user, again=True)
    await _audit(request, user, "WORK_PROCEDURE_UPDATE", company, {"title": p.title, "added": len(added), "reconfirm": bool(body.reconfirm)})
    return await one(company_id, p.id, db, user)


@router.delete("/companies/{company_id}/work-procedures/{procedure_id}")
async def remove(company_id: UUID, procedure_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(delete_perm),
                 _r: User = Depends(read_perm)):
    company = await _company(db, company_id)
    p = await _procedure(db, company_id, procedure_id)
    title = p.title
    await db.execute(delete(WorkProcedureConfirmation).where(WorkProcedureConfirmation.procedure_id == p.id))
    await db.delete(p)
    await db.commit()
    await _audit(request, user, "WORK_PROCEDURE_DELETE", company, {"title": title})
    return {"ok": True}


# ───────────────────────── read confirmations ─────────────────────────

@router.get("/companies/{company_id}/work-procedures/{procedure_id}/confirmations")
async def confirmations(company_id: UUID, procedure_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    p = await _procedure(db, company_id, procedure_id)
    order_ = {"question": 0, "pending": 1, "confirmed": 2}
    rows = (await db.execute(select(WorkProcedureConfirmation, User.full_name, User.username).outerjoin(User, User.id == WorkProcedureConfirmation.user_id)
                             .where(WorkProcedureConfirmation.procedure_id == p.id))).all()
    out = [{"id": str(c.id), "user_id": str(c.user_id), "user_name": fn or un, "status": c.status, "comment": c.comment,
            "assigned_at": c.assigned_at.isoformat() if c.assigned_at else None, "responded_at": c.responded_at.isoformat() if c.responded_at else None,
            "reminded_at": c.reminded_at.isoformat() if c.reminded_at else None, "quiz_attempts": c.quiz_attempts} for c, fn, un in rows]
    return sorted(out, key=lambda d: (order_.get(d["status"], 3), d["user_name"] or ""))


@router.post("/companies/{company_id}/work-procedures/{procedure_id}/confirm")
async def confirm(company_id: UUID, procedure_id: UUID, body: ConfirmIn, db: AsyncSession = Depends(get_db), user: User = Depends(read_perm)):
    """My answer: «קראתי, הבנתי ומאשר/ת» (with the quiz first, when there is one) or «יש לי שאלה» (an e-mail to who asked)."""
    from app.routers.internal_kms import _esc, _mail, _portal_url
    await _company(db, company_id)
    p = await _procedure(db, company_id, procedure_id, inherited=True)
    company = await _company(db, p.company_id)          # the mail names the procedure's own company
    conf = (await db.execute(select(WorkProcedureConfirmation).where(WorkProcedureConfirmation.procedure_id == p.id,
                                                                     WorkProcedureConfirmation.user_id == user.id))).scalars().first()
    if not conf:
        raise HTTPException(status_code=409, detail="לא התבקשת לאשר את הנוהל הזה")
    comment = (body.comment or "").strip() or None
    if body.status != "question" and p.confirm_quiz:            # approved only when every answer is right
        conf.quiz_attempts = (conf.quiz_attempts or 0) + 1
        answers = list(body.answers or [])
        wrong = [i for i, q in enumerate(p.confirm_quiz) if i >= len(answers) or answers[i] != q["correct"]]
        if wrong:
            await db.commit()
            return {"ok": False, "status": conf.status, "wrong": wrong, "attempts": conf.quiz_attempts}
    if body.status == "question":
        if not comment:
            raise HTTPException(status_code=422, detail="כתבו את השאלה או ההערה")
        conf.status, conf.comment, conf.responded_at = "question", comment, _now()
    else:
        conf.status, conf.comment, conf.responded_at = "confirmed", comment, _now()
    asker = await db.get(User, conf.assigned_by) if conf.assigned_by else None
    await db.commit()
    if body.status == "question" and asker and asker.email:
        url = await _portal_url(db)
        await _mail(db, [asker.email], f"שאלה על הנוהל «{p.title}» ({company.name})",
                    f"<div dir='rtl' style='font-family:Arial,sans-serif'><p><b>{_esc(user.full_name or user.username)}</b> לא אישר/ה עדיין את "
                    f"הנוהל «{_esc(p.title)}» של {_esc(company.name)} ושאל/ה:</p><blockquote>{_esc(comment)}</blockquote>"
                    + (f"<p><a href='{url}/portfolio/{company.id}/procedures?open={p.id}'>לפתיחת הנוהל</a></p>" if url else "") + "</div>")
    return {"ok": True, "status": conf.status}


async def send_reminders(db: AsyncSession, p: WorkProcedure, by: Optional[User], min_gap_hours: int = 1) -> int:
    from app.routers.internal_kms import _esc, _mail, _portal_url
    rows = (await db.execute(select(WorkProcedureConfirmation, User.email).join(User, User.id == WorkProcedureConfirmation.user_id)
                             .where(WorkProcedureConfirmation.procedure_id == p.id, WorkProcedureConfirmation.status == "pending",
                                    User.is_active.isnot(False)))).all()
    rows = [(c, e) for c, e in rows if e and (not c.reminded_at or _now() - c.reminded_at > timedelta(hours=min_gap_hours))]
    if not rows:
        return 0
    company = await db.get(Company, p.company_id)
    url = await _portal_url(db)
    due = f" עד {p.confirm_due_at.strftime('%d/%m/%Y')}" if p.confirm_due_at else ""
    overdue = p.confirm_due_at and p.confirm_due_at < _now().date()
    await _mail(db, [e for _, e in rows], f"{'באיחור: ' if overdue else 'תזכורת: '}לקרוא ולאשר את הנוהל «{p.title}» ({company.name if company else ''})",
                f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>תזכורת{(' מ-' + _esc(by.full_name or by.username)) if by else ''}: "
                f"יש לקרוא את הנוהל «{_esc(p.title)}» של {_esc(company.name if company else '')} ולאשר{due}.</p>"
                + (f"<p><a href='{url}/portfolio/{p.company_id}/procedures?open={p.id}'>לפתיחת הנוהל</a></p>" if url else "") + "</div>")
    for c, _ in rows:
        c.reminded_at = _now()
    await db.commit()
    return len(rows)


@router.post("/companies/{company_id}/work-procedures/{procedure_id}/remind")
async def remind(company_id: UUID, procedure_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    p = await _procedure(db, company_id, procedure_id)
    return {"ok": True, "sent": await send_reminders(db, p, user)}


@router.get("/work-procedures/assignable-users")
async def assignable_users(db: AsyncSession = Depends(get_db), _u: User = Depends(assign_perm)):
    rows = (await db.execute(select(User).options(selectinload(User.group)).where(User.is_active.isnot(False)).order_by(User.full_name))).scalars().all()
    return [{"id": str(u.id), "name": u.full_name or u.username, "username": u.username, "group_id": str(u.group_id) if u.group_id else None,
             "group": u.group.name if u.group else None} for u in rows if user_can(u, "portfolio.work_procedures", "read")]


@router.get("/work-procedures/mine")
async def mine(db: AsyncSession = Depends(get_db), user: User = Depends(read_perm)):
    """What waits for my approval, every company (the bell and the tab's banner)."""
    rows = (await db.execute(select(WorkProcedureConfirmation, WorkProcedure, Company.name).join(WorkProcedure, WorkProcedure.id == WorkProcedureConfirmation.procedure_id)
                             .join(Company, Company.id == WorkProcedure.company_id)
                             .where(WorkProcedureConfirmation.user_id == user.id, WorkProcedureConfirmation.status != "confirmed"))).all()
    return [{"id": str(p.id), "company_id": str(p.company_id), "company": cname, "title": p.title, "level": p.level, "status": c.status,
             "due": p.confirm_due_at.isoformat() if p.confirm_due_at else None} for c, p, cname in rows]
