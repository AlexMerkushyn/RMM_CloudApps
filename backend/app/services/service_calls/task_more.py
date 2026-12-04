"""«משימות», 2nd round (owner 2026-11-28: «выполни все предложения, всё должно быть полностью настраиваемо») — what a task has
besides its row (services/service_calls/tasks.py is the task itself):

* `detail` — the task's window: the row, its sub-tasks, comments + history (`svc_task_notes`), files (`svc_files` kind «task»);
* `comment` — a comment (never deleted, like the task); `can_see` — who may open a task (whoever works on tickets, or a user
  without «קריאות שירות» for his own / the ones he made / the ones of his tickets);
* `bulk` — «פעולה על כמה משימות»: each task through its own function (`tasks.edit` / `resolve` / `cancel` with their checks),
  the result per task — never one UPDATE;
* templates («תבניות משימה», the module's settings) and the user's own choice (the morning e-mail on / off).
Each part has a switch in `options.tasks.features` — a part switched off is refused here, not only hidden.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcTask, SvcTaskNote, SvcTaskPref, SvcTaskTemplate, SvcTicket
from app.models.user import User
from app.services.service_calls import tasks
from app.services.service_calls.actions import ActionError

BULK_MAX = 200
BULK_ACTIONS = ("assign", "due", "priority", "status", "resolve", "cancel")
NOTE_MAX = 4000


async def feature(db: AsyncSession, name: str) -> None:
    if not (await tasks.options(db))["features"].get(name, True):
        raise ActionError(403, "האפשרות כבויה בהגדרות המשימות")


async def can_see(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User) -> bool:
    from app.dependencies import user_can
    if user_can(user, "service_calls.work", "read"):
        return True
    who, _ = tasks.effective(k, t, await tasks.duty_id(db))
    return user.id in (who, k.created_by, k.assignee_id) or user.id in (k.co_assignees or [])


async def detail(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User) -> dict:
    from app.services.service_calls import files as svc_files
    from app.services.service_calls.manager import is_manager
    if not await can_see(db, k, t, user):
        raise ActionError(404, "המשימה לא נמצאה")
    now = tasks._now()
    duty = await tasks.duty_id(db)
    notes = (await db.execute(select(SvcTaskNote).where(SvcTaskNote.task_id == k.id).order_by(SvcTaskNote.at, SvcTaskNote.id))).scalars().all()
    subs = (await db.execute(select(SvcTask).where(SvcTask.parent_id == k.id).order_by(SvcTask.done_at.isnot(None), SvcTask.created_at))).scalars().all()
    parent = await db.get(SvcTask, k.parent_id) if k.parent_id else None
    ids = {k.assignee_id, k.created_by, k.done_by_id, t.owner_id if t else None, duty} | {n.user_id for n in notes} | {s.assignee_id for s in subs}
    names = await tasks._names(db, ids)
    co = await db.get(Company, k.company_id) if k.company_id else None
    who, how = tasks.effective(k, t, duty)
    manager = await is_manager(db, user)
    can = user.id in (who, k.created_by) or user.id in (k.co_assignees or []) or (t is not None and t.owner_id == user.id) or manager
    out = tasks.row(k, t, co.name if co else None, names, who, how, now, can=can or await tasks.may_act(db, k, t, user),
                    subs=await tasks.sub_counts(db, [k.id]))
    sub_rows = []
    for s in subs:
        sw, sh = tasks.effective(s, t, duty)
        sub_rows.append(tasks.row(s, t, co.name if co else None, names, sw, sh, now, can=await tasks.may_act(db, s, t, user)))
    await tasks.decorate(db, [out, *sub_rows])
    out.update({
        "notes": [{"id": n.id, "kind": n.kind, "text": n.text, "by": names.get(n.user_id) or ("המערכת" if n.kind == "change" else None),
                   "mine": n.user_id == user.id, "at": tasks._iso(n.at)} for n in notes],
        "subtasks_list": sub_rows,
        "parent": {"id": parent.id, "title": parent.title} if parent is not None else None,
        "files": await svc_files.of(db, await _uploaders(db, k.id), task_id=k.id, kinds=("task",)),
        "features": (await tasks.options(db))["features"],
    })
    return out


async def _uploaders(db: AsyncSession, task_id: int) -> dict:
    from app.models.service_calls import SvcFile
    ids = {u for (u,) in (await db.execute(select(SvcFile.uploaded_by).where(SvcFile.task_id == task_id))).all()}
    return await tasks._names(db, ids)


async def comment(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, text: str) -> SvcTaskNote:
    await feature(db, "comments")
    if not await can_see(db, k, t, user):
        raise ActionError(404, "המשימה לא נמצאה")
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "מה לכתוב?")
    if len(text) > NOTE_MAX:
        raise ActionError(422, f"התגובה ארוכה מדי (עד {NOTE_MAX} תווים)")
    n = SvcTaskNote(task_id=k.id, kind="comment", text=text, user_id=user.id, at=tasks._now())
    db.add(n)
    k.last_activity_at = tasks._now()
    await db.commit()
    return n


async def add_file(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, name: str, data: bytes):
    from app.services.service_calls import files as svc_files
    await feature(db, "files")
    if not await can_see(db, k, t, user):
        raise ActionError(404, "המשימה לא נמצאה")
    f = await svc_files.save(db, user, "task", name, data, task_id=k.id, commit=False)
    tasks.history(db, k, user, f"צורף קובץ: {f.filename}")
    await db.commit()
    return f


async def bulk(db: AsyncSession, user: User, ids: list[int], action: str, value=None, note: str = "", mode: str = "by") -> dict:
    """Each task through its own action and checks; returns {done: [ids], refused: [{id, title, why}]}."""
    from datetime import datetime
    await feature(db, "bulk")
    if action not in BULK_ACTIONS:
        raise ActionError(422, "פעולה לא מוכרת")
    ids = list(dict.fromkeys(int(i) for i in ids))[:BULK_MAX]
    if not ids:
        raise ActionError(422, "לא נבחרו משימות")
    data: dict = {}
    if action == "assign":
        data["assignee_id"] = value or None
    elif action == "due":
        due = None
        if value:
            try:
                due = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                raise ActionError(422, "מועד לא תקין")
            due = due.replace(tzinfo=due.tzinfo or tasks.cfg.TZ)
        data["due_at"] = due
        data["due_mode"] = tasks.check_mode(mode, due)
    elif action == "priority":
        data["priority"] = value
    elif action == "status":
        data["status"] = value
    done, refused = [], []
    for kid in ids:
        title = ""
        try:
            k, t = await tasks.get(db, kid)
            title = k.title
            if action in ("resolve", "cancel") and k.done_at:
                raise ActionError(409, "כבר בארכיון")
            if action == "resolve":
                await tasks.resolve(db, k, t, user, note)
            elif action == "cancel":
                await tasks.cancel(db, k, t, user, note)
            else:
                await tasks.edit(db, k, t, user, dict(data))
            done.append(kid)
        except ActionError as e:
            await db.rollback()
            refused.append({"id": kid, "title": title, "why": e.message})
    return {"done": done, "refused": refused}


# ───────────────────────────── templates («תבניות משימה») ─────────────────────────────

def template_row(x: SvcTaskTemplate) -> dict:
    return {"id": x.id, "name": x.name, "title": x.title, "description": x.description, "priority": x.priority, "due_hours": x.due_hours,
            "assignee_id": str(x.assignee_id) if x.assignee_id else None, "checklist": x.checklist or [], "active": x.active,
            "updated_by": x.updated_by}


async def templates(db: AsyncSession, active_only: bool = False) -> list[dict]:
    q = select(SvcTaskTemplate).order_by(SvcTaskTemplate.name)
    if active_only:
        q = q.where(SvcTaskTemplate.active.is_(True))
    return [template_row(x) for x in (await db.execute(q)).scalars()]


async def save_template(db: AsyncSession, user: User, data: dict, tid: Optional[int] = None) -> SvcTaskTemplate:
    x = await db.get(SvcTaskTemplate, tid) if tid else SvcTaskTemplate()
    if x is None:
        raise ActionError(404, "התבנית לא נמצאה")
    name = " ".join(str(data.get("name") or "").split())[:120]
    if not name:
        raise ActionError(422, "שם התבנית?")
    title, text = tasks._clean(data.get("title") or "", data.get("description"))
    if data.get("priority", "normal") not in tasks.PRIORITIES:
        raise ActionError(422, "עדיפות לא מוכרת")
    hours = int(data.get("due_hours") or 0)
    if not 0 <= hours <= 24 * 90:
        raise ActionError(422, "מועד: בין 0 ל-2160 שעות")
    who = await tasks._assignee(db, data.get("assignee_id"))
    x.name, x.title, x.description, x.priority, x.due_hours = name, title, text, data.get("priority", "normal"), hours
    x.assignee_id = who.id if who else None
    x.checklist = tasks.clean_checklist(data.get("checklist") or [])
    x.active = bool(data.get("active", True))
    x.updated_by = user.username
    if not tid:
        db.add(x)
    await db.commit()
    return x


# ───────────────────────────── the user's own choice ─────────────────────────────

async def prefs(db: AsyncSession, user: User) -> dict:
    p = await db.get(SvcTaskPref, user.id)
    opt = await tasks.options(db)
    return {"digest": p.digest if p else True, "digest_on": opt["digest"]["enabled"], "digest_hour": opt["digest"]["hour"],
            "email": bool(user.email)}


async def set_prefs(db: AsyncSession, user: User, digest: bool) -> dict:
    p = await db.get(SvcTaskPref, user.id)
    if p is None:
        db.add(SvcTaskPref(user_id=user.id, digest=bool(digest)))
    else:
        p.digest = bool(digest)
    await db.commit()
    return await prefs(db, user)
