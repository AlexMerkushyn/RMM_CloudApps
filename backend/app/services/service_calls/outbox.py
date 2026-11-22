"""
Sending svc_outbox to Priority (stage 1B; CONCEPT.md §8 «Запись»). Runs only in Celery (`service_calls_push`, and after every
sync tick) under the lock of the sync — never in the API process. Only while «כתיבה ל-Priority» (svc_settings.writes_enabled)
is on: otherwise the rows wait and the card says «ממתין — הכתיבה ל-Priority כבויה».

For each waiting row, in order:
1. one GET of the ticket's current status — not the one the person saw (`expect_status`) → «conflict», nothing is sent
   (Priority wins; the next sync brings its status);
2. one PATCH of DOCUMENTS_Q(DOCNO,TYPE) with CALLSTATUSCODE / TECHNICIANLOGIN;
3. 4xx (a business refusal — e.g. the workflow refuses «נסגרה») → «failed» with Priority's own Hebrew text, no retries;
   5xx / network → retried with a growing pause, «failed» after MAX_ATTEMPTS.
Every call is counted (ops svc_status_get / svc_status).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcOutbox, SvcTicket
from app.services.mail2priority.priority_client import PriorityError

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 6
BATCH = 30


def _key(docno: str) -> str:
    return "DOCUMENTS_Q(DOCNO='" + docno.replace("'", "''") + "',TYPE='Q')"


def _when(v: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(v) if v else None
    except ValueError:
        return None


def _event(db: AsyncSession, row: SvcOutbox, kind: str, data: dict, now: datetime) -> None:
    db.add(SvcEvent(ticket_id=row.ticket_id, kind=kind, source="system", user_id=row.created_by, data=data, at=now))


async def _append(db: AsyncSession, client: Any, counter: Callable[[str], None], row: SvcOutbox, t: SvcTicket, now: datetime) -> None:
    """A reply to the customer → APPEND to the body. After a failed attempt the body is read first: if our header is already
    there (the earlier PATCH went through but its answer was lost), it is not appended twice."""
    from app.services.service_calls import body as bd
    header = (row.payload or {}).get("header") or ""
    if row.attempts > 0 and header:
        counter("svc_text_get")
        cur = client._request("GET", _key(t.docno) + "/DOCTEXT_Q_2_SUBFORM", ok_404=True) or {}
        if header in bd.plain(cur.get("TEXT") or ""):
            row.state, row.sent_at, row.error = "sent", now, None
            _event(db, row, "priority_written", {"append": True, "found": True}, now)
            return
    counter("svc_append")
    # retries=1: the client must never repeat an APPEND by itself — a lost answer is checked by the header on the next attempt
    client._request("PATCH", _key(t.docno) + "/DOCTEXT_Q_2_SUBFORM", body={"TEXT": (row.payload or {}).get("TEXT") or "", "APPEND": True}, retries=1)
    row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
    _event(db, row, "priority_written", {"append": True}, now)


WAITS_FOR_EARLIER = "ממתין: עדכון קודם של הקריאה לא עבר ב-Priority — «שוב» או «ביטול» עליו, ואז זה יישלח"


async def push(db: AsyncSession, client: Any, counter: Callable[[str], None], now: Optional[datetime] = None,
               ticket_ids: Optional[set] = None) -> dict:
    """Send what is due; returns counts. The caller checked the module and the switch. `ticket_ids` limits it (tests)."""
    now = now or datetime.now(timezone.utc)
    counts = {"sent": 0, "failed": 0, "conflict": 0, "retry": 0}
    q = select(SvcOutbox).where(SvcOutbox.state == "pending", (SvcOutbox.next_at.is_(None)) | (SvcOutbox.next_at <= now))
    if ticket_ids is not None:
        q = q.where(SvcOutbox.ticket_id.in_(ticket_ids or {0}))
    rows = (await db.execute(q.order_by(SvcOutbox.id).limit(BATCH))).scalars().all()
    from app.services.service_calls import settings as cfg
    from app.services.service_calls.sync import get_or_create
    srow = await get_or_create(db)
    status_map = cfg.normalize_status_map(srow.status_map)
    rules = cfg.normalize_rules(srow.rules)
    from app.services.service_calls.actions import _after
    stuck: set[int] = set()            # a ticket whose earlier write did not go: its later ones wait (order inside a ticket)
    for row in rows:
        if row.ticket_id in stuck:
            continue
        t = await db.get(SvcTicket, row.ticket_id)
        if t is None:
            row.state, row.error = "cancelled", "הקריאה לא קיימת"
            continue
        try:
            if row.action == "append":
                await _append(db, client, counter, row, t, now)
                counts["sent"] += 1
                continue
            if row.action == "status_next":
                # the second step of a pair: only right after the previous write of the ticket was sent
                prev = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == row.ticket_id, SvcOutbox.id < row.id,
                                                                 SvcOutbox.action.in_(("status", "status_next"))).order_by(SvcOutbox.id.desc()).limit(1))).scalars().first()
                if prev is not None and prev.state == "cancelled":
                    row.state, row.error = "cancelled", "בוטל: העדכון הקודם (הטכנאי) בוטל"
                    continue
                if prev is not None and prev.state != "sent":
                    if prev.state in ("failed", "conflict"):
                        row.error = WAITS_FOR_EARLIER
                    stuck.add(row.ticket_id)
                    continue
            # built on an earlier write of this ticket that did not go (it expects the status that one failed to set): it waits,
            # without a paid call, until the person presses «שוב» or «ביטול» there (SC26000068, 2026-11-22: it went and got a false
            # «מישהו שינה אותו»). A write made after the failure expects Priority's real status and goes as usual.
            if row.expect_status is not None and row.expect_status != t.prio_status:
                earlier = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == row.ticket_id, SvcOutbox.id < row.id,
                                                                    SvcOutbox.action.in_(("status", "status_next")), SvcOutbox.state.in_(("failed", "conflict"))))).scalars().all()
                if any(_after(o.payload or {}, None, rules) == row.expect_status for o in earlier):
                    row.error = WAITS_FOR_EARLIER
                    stuck.add(row.ticket_id)
                    continue
            cur: dict = {}
            if row.expect_status is not None:           # the second step of a pair has no expectation — no GET (paid)
                counter("svc_status_get")
                cur = client._request("GET", _key(t.docno), params={"$select": "DOCNO,TYPE,CALLSTATUSCODE,TECHNICIANLOGIN,STATUSDATE"})
            if row.expect_status is not None and cur.get("CALLSTATUSCODE") != row.expect_status:
                row.state = "conflict"
                row.error = (f"הסטטוס ב-Priority הוא «{cur.get('CALLSTATUSCODE')}» ולא «{row.expect_status}» כפי שהפורטל ציפה — "
                             "השתנה ב-Priority בינתיים, או שעדכון קודם בוטל")
                _event(db, row, "priority_conflict", {"priority": cur.get("CALLSTATUSCODE"), "expected": row.expect_status}, now)
                counts["conflict"] += 1
                stuck.add(row.ticket_id)
                continue
            counter("svc_status")
            res = client._request("PATCH", _key(t.docno), body=dict(row.payload or {}), retries=1) or {}   # one attempt; the outbox retries after a fresh GET
            row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
            t.prio_status = res.get("CALLSTATUSCODE", (row.payload or {}).get("CALLSTATUSCODE", t.prio_status))
            t.prio_technician = res.get("TECHNICIANLOGIN", (row.payload or {}).get("TECHNICIANLOGIN", t.prio_technician))
            t.prio_status_at = _when(res.get("STATUSDATE")) or t.prio_status_at
            t.prio_hash = None          # the next read compares afresh (without an event: the change is ours)
            sent_status = (row.payload or {}).get("CALLSTATUSCODE")
            if sent_status:
                # Priority now has what the person chose: the portal's state follows it (after a conflict + «שוב» it was reset)
                st = cfg.state_for(sent_status, status_map, True)
                if st != t.state:
                    t.state, t.state_since = st, now
                    t.version = (t.version or 1) + 1
            _event(db, row, "priority_written", {k: v for k, v in (row.payload or {}).items()}, now)
            counts["sent"] += 1
        except PriorityError as e:
            row.attempts += 1
            if e.transient and row.attempts < MAX_ATTEMPTS:
                row.next_at = now + timedelta(minutes=2 ** (row.attempts - 1))
                row.error = f"ניסיון {row.attempts}: {str(e)[:300]}"
                counts["retry"] += 1
            else:
                row.state, row.error = "failed", str(e)[:500]
                _event(db, row, "priority_failed", {"error": str(e)[:300]}, now)
                counts["failed"] += 1
            stuck.add(row.ticket_id)
    await db.commit()
    return counts
