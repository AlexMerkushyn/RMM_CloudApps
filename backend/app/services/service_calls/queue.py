"""
The queue's own tools (CONCEPT.md §9, stage 2e).
* Saved views (`svc_views`): the queue's filters under a name — personal, or shared with everybody by someone with
  «שיבוץ וניהול» / the settings (`can_share`). Only the known filter keys are kept (`normalize_view`).
* Mass actions (Т05) with a preview and a result per ticket: «שיבוץ ל…» (a manager — `manager.is_manager`) and «שחרור» (only my
  own tickets). Each ticket goes through the same single action as from its card (version check, outbox), never a bulk UPDATE.
* «שינוי מצב» (owner 2026-11-22): «נסגרה» / «ממתינה» for several tickets — only with `service_calls.bulk_state` (its own permission,
  not given to the manager of the day), also tickets of others and of nobody (owner 2026-11-23: «ממתינה» needs no owner either); each through `actions.move(bulk=True)`. The preview runs the same
  refusals (`state_refusal`) so «יבוצע» means it will.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import CLOSED, ActionError

VIEW_BOOLS = ("active", "vip", "mine", "replied", "no_technician")
VIEWS_PER_USER = 30
BULK_MAX = 100
BULK_ACTIONS = {"assign": "שיבוץ ל…", "release": "שחרור", "tag_add": "הוספת תווית", "tag_remove": "הסרת תווית", "due": "מועד יעד",
                "state": "שינוי מצב"}


SLA_FILTERS = {"breached": "חריגה מ-SLA", "risk": "בסיכון SLA"}


def normalize_view(q: Optional[dict]) -> dict:
    q = q if isinstance(q, dict) else {}
    out: dict = {}
    text = str(q.get("q") or "").strip()[:100]
    if text:
        out["q"] = text
    if q.get("state") in cfg.STATES:
        out["state"] = q["state"]
    if q.get("sla") in SLA_FILTERS:
        out["sla"] = q["sla"]
    from app.services.service_calls.labels import clean_tag
    if clean_tag(q.get("tag")):
        out["tag"] = clean_tag(q.get("tag"))
    for k in VIEW_BOOLS:
        if k in q and q[k] is not None:
            out[k] = bool(q[k])
    owners = owner_list(q.get("owners"))
    if owners:
        out["owners"] = owners
    out.setdefault("active", True)
    return out


OWNERS_MAX = 20
NO_OWNER = "none"          # «ללא מטפל» in the owners' filter


def owner_list(v) -> list[str]:
    """The queue's «מטפל» filter (owner 2026-12-04, several people): user ids and `NO_OWNER`, from a list or «a,b,c»."""
    import uuid as _uuid
    raw = v.split(",") if isinstance(v, str) else v if isinstance(v, list) else []
    out: list[str] = []
    for x in raw:
        x = str(x or "").strip().lower()
        if x != NO_OWNER:
            try:
                x = str(_uuid.UUID(x))
            except ValueError:
                continue
        if x not in out:
            out.append(x)
    return out[:OWNERS_MAX]


def can_share(user: User) -> bool:
    from app.dependencies import user_can
    return user_can(user, "service_calls.assign", "write") or user_can(user, "service_calls.settings", "write")


async def state_refusal(db: AsyncSession, t: SvcTicket, state: str) -> Optional[str]:
    """Why `actions.move(bulk=True)` would refuse this ticket (None = it goes) — the preview's text, the same checks."""
    from app.services.service_calls.actions import BULK_FROM_UNASSIGNED
    if t.state == state:
        return "כבר במצב הזה"
    allowed = cfg.PERSON_MOVES.get(t.state, set()) | (BULK_FROM_UNASSIGNED if t.state == "unassigned" else set())
    if state not in allowed:
        return f"אי אפשר לעבור מ«{cfg.STATES.get(t.state, t.state)}» ל«{cfg.STATES.get(state, state)}»"
    if state == "closed":
        from app.services.service_calls.work import open_required
        req = await open_required(db, t.id)
        if req is not None:
            return f"יש משימת חובה פתוחה: «{req.title[:60]}»"
        if t.state == "lab":
            from app.services.service_calls.routes import open_lab_job
            if await open_lab_job(db, t.id):
                return "המכשיר עוד במעבדה"
    return None


async def bulk(db: AsyncSession, me: User, action: str, docnos: list[str], to_user: Optional[User], rules: dict, dry_run: bool,
               note: str = "", tag: str = "", due_at=None, state: str = "", close_code: Optional[str] = None,
               wait_reason: Optional[str] = None, follow_up_at=None) -> dict:
    from datetime import datetime, timezone
    from app.dependencies import user_can
    from app.services.service_calls import actions, labels, manager
    if action not in BULK_ACTIONS:
        raise ActionError(422, "פעולה לא מוכרת")
    if action == "state":
        if not user_can(me, "service_calls.bulk_state", "write"):
            raise ActionError(403, "שינוי מצב לכמה קריאות — רק בהרשאה «שינוי מצב לכמה קריאות»")
        if state not in actions.BULK_STATES:
            raise ActionError(422, "בוחרים «נסגרה» או «ממתינה»")
        if state == "closed" and close_code not in cfg.CLOSE_CODES:
            raise ActionError(422, "בוחרים איך הקריאות נסגרו")
        if state == "waiting":
            if wait_reason not in cfg.WAIT_REASONS:
                raise ActionError(422, "בוחרים סיבת המתנה")
            if follow_up_at and follow_up_at <= datetime.now(timezone.utc):      # optional (owner 2026-11-23); a past one is refused
                raise ActionError(422, "מועד החזרה לטיפול כבר עבר")
    names = list(dict.fromkeys(d.strip().upper()[:16] for d in docnos if d and d.strip()))
    if not names:
        raise ActionError(422, "לא סומנו קריאות")
    if len(names) > BULK_MAX:
        raise ActionError(422, f"עד {BULK_MAX} קריאות בפעם אחת")
    if action == "assign":
        if not await manager.is_manager(db, me):
            raise ActionError(403, "שיבוץ לאחרים — למנהל התורן או בהרשאה «שיבוץ וניהול»")
        if to_user is None or not to_user.is_active:
            raise ActionError(422, "בוחרים למי לשבץ")
    if action in ("tag_add", "tag_remove") and not labels.clean_tag(tag):
        raise ActionError(422, "כותבים את התווית")
    is_mgr = await manager.is_manager(db, me) if action == "due" else False
    tickets = {t.docno: t for t in (await db.execute(select(SvcTicket).where(SvcTicket.docno.in_(names)))).scalars().all()}
    owners = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_({t.owner_id for t in tickets.values() if t.owner_id})))).scalars()} if tickets else {}
    rows, queued = [], False
    ids = {d: t.id for d, t in tickets.items()}
    for d in names:
        t = await db.get(SvcTicket, ids[d], populate_existing=True) if d in ids else None   # fresh: a failed one rolls back
        if t is None:
            rows.append({"docno": d, "ok": False, "text": "לא נמצאה"})
            continue
        resend = action == "state" and state == "closed" and t.state == "closed" and t.prio_active   # closed here only (2026-11-25)
        if resend:
            why = await actions.close_resend_refusal(db, t, rules, close_code)
            if why:
                rows.append({"docno": d, "ok": False, "text": why})
                continue
            if dry_run:
                rows.append({"docno": d, "ok": True, "text": f"נסגרה בפורטל, ב-Priority עוד «{t.prio_status or '—'}» — הסגירה תישלח שוב ל-Priority"})
                continue
            try:
                out = await actions.resend_close(db, t, me, rules, close_code)
                queued = queued or out is not None
                rows.append({"docno": d, "ok": True, "text": "הסגירה נשלחה שוב"})
            except ActionError as e:
                await db.rollback()
                await db.refresh(me)
                rows.append({"docno": d, "ok": False, "text": e.message})
            continue
        if t.state in CLOSED or not t.prio_active:
            rows.append({"docno": d, "ok": False, "text": "סגורה"})
            continue
        if action == "assign":
            if t.owner_id == to_user.id:
                rows.append({"docno": d, "ok": False, "text": f"כבר אצל {to_user.full_name or to_user.username}"})
                continue
            plan = f"תשובץ ל-{to_user.full_name or to_user.username}" + (f" (עכשיו אצל {owners.get(t.owner_id)})" if t.owner_id else "")
        elif action in ("tag_add", "tag_remove"):
            has = labels.clean_tag(tag) in (t.tags or [])
            if (action == "tag_add") == has:
                rows.append({"docno": d, "ok": False, "text": "כבר יש" if has else "אין תווית כזו"})
                continue
            plan = ("תתווסף" if action == "tag_add" else "תוסר") + f" «{labels.clean_tag(tag)}»"
        elif action == "due":
            if t.owner_id != me.id and not is_mgr:
                rows.append({"docno": d, "ok": False, "text": "לא אצלך"})
                continue
            plan = "מועד יעד: " + (due_at.astimezone(cfg.TZ).strftime("%d/%m %H:%M") if due_at else "בלי")
        elif action == "state":
            why = await state_refusal(db, t, state)
            if why:
                rows.append({"docno": d, "ok": False, "text": why})
                continue
            who = owners.get(t.owner_id) if t.owner_id and t.owner_id != me.id else None
            plan = (f"תיסגר — {cfg.CLOSE_CODES[close_code]}" if state == "closed"
                    else f"תעבור ל«ממתינה» — {cfg.WAIT_REASONS[wait_reason]}"
                         + (f" עד {follow_up_at.astimezone(cfg.TZ).strftime('%d/%m %H:%M')}" if follow_up_at else ""))
            plan += f" (מ«{cfg.STATES.get(t.state, t.state)}»" + (f", אצל {who})" if who else ")")
        else:
            if t.owner_id != me.id:
                rows.append({"docno": d, "ok": False, "text": "לא אצלך"})
                continue
            plan = "תחזור ל«ממתינה להקצאה»"
        if dry_run:
            rows.append({"docno": d, "ok": True, "text": plan})
            continue
        try:
            out = None
            if action == "assign":
                out = await manager.assign(db, t, me, t.version, to_user, rules, note)
            elif action == "tag_add":
                await labels.set_tags(db, t, me, add=[tag])
            elif action == "tag_remove":
                await labels.set_tags(db, t, me, remove=[tag])
            elif action == "due":
                await labels.set_due(db, t, me, due_at)
            elif action == "state":
                out = await actions.move(db, t, me, t.version, state, rules, wait_reason=wait_reason if state == "waiting" else None,
                                         follow_up_at=follow_up_at if state == "waiting" else None,
                                         close_code=close_code if state == "closed" else None, bulk=True)
            else:
                out = await actions.release(db, t, me, t.version, rules, note)
            queued = queued or out is not None
            rows.append({"docno": d, "ok": True, "text": "בוצע"})
        except ActionError as e:
            await db.rollback()
            await db.refresh(me)
            if to_user is not None:
                await db.refresh(to_user)
            rows.append({"docno": d, "ok": False, "text": e.message})
    return {"action": action, "dry_run": dry_run, "rows": rows, "ok": sum(1 for r in rows if r["ok"]),
            "skipped": sum(1 for r in rows if not r["ok"]), "queued": queued}
