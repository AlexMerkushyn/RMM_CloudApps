"""
Sending svc_outbox to Priority (stage 1B; CONCEPT.md §8 «Запись»). Runs only in Celery (`service_calls_push`, and after every
sync tick) under the lock of the sync — never in the API process. Only while «כתיבה ל-Priority» (svc_settings.writes_enabled)
is on: otherwise the rows wait and the card says «ממתין — הכתיבה ל-Priority כבויה».

For each waiting row, in order:
1. one GET of the ticket — another «סוג קריאה» than the one the person saw (`expect_call_type`), or a ticket already closed in
   Priority → «conflict», nothing is sent (Priority wins; the next sync brings its values);
2. one PATCH of DOCUMENTS_Q(DOCNO,TYPE) with CALLTYPECODE / TECHNICIANLOGIN — never CALLSTATUSCODE: Priority's own rules move the
   status by the call type (owner 2026-11-23); the status of its answer is kept, the portal's state stays the person's;
3. 4xx (a business refusal — e.g. the workflow refuses «נסגרה») → «failed» with Priority's own Hebrew text, no retries;
   5xx / network → retried with a growing pause, «failed» after MAX_ATTEMPTS.
Every call is counted (ops svc_status_get / svc_status). A file of a reply (action «file», owner 2026-11-25) is one POST of
EXTFILES_SUBFORM (op svc_file_put; after a failed attempt a GET of the list first, svc_files_get). The rows of the old kind (CALLSTATUSCODE / «status_next», before
2026-11-23) are cancelled with `LEGACY`, never sent.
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
    there (the earlier PATCH went through but its answer was lost), it is not appended twice — the whole entry's text is looked for
    (a technician's header has only the minute)."""
    from app.services.service_calls import body as bd
    find = (row.payload or {}).get("find") or (row.payload or {}).get("header") or ""     # the whole entry (older rows: the header line)
    if row.attempts > 0 and find:
        counter("svc_text_get")
        cur = client._request("GET", _key(t.docno) + "/DOCTEXT_Q_2_SUBFORM", ok_404=True) or {}
        if find in bd.plain(cur.get("TEXT") or ""):
            row.state, row.sent_at, row.error = "sent", now, None
            _event(db, row, "priority_written", {"append": True, "found": True}, now)
            return
    counter("svc_append")
    # retries=1: the client must never repeat an APPEND by itself — a lost answer is checked by the header on the next attempt
    client._request("PATCH", _key(t.docno) + "/DOCTEXT_Q_2_SUBFORM", body={"TEXT": (row.payload or {}).get("TEXT") or "", "APPEND": True}, retries=1)
    row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
    _event(db, row, "priority_written", {"append": True}, now)


async def _file(db: AsyncSession, client: Any, counter: Callable[[str], None], row: SvcOutbox, t: SvcTicket, now: datetime) -> None:
    """A file attached to a reply (owner 2026-11-25) → one POST to the ticket's attachments (EXTFILES_SUBFORM: the bytes as a data:
    URI in EXTFILENAME, the name in EXTFILEDES). After a failed attempt the list is read first (EXTFILEDES only — never EXTFILENAME,
    the bytes) and a file of that name already there is not sent twice. A file removed / missing on the disk → «failed»."""
    import base64
    from app.models.service_calls import SvcFile
    from app.services.service_calls import files as fl
    p = row.payload or {}
    f = await db.get(SvcFile, p.get("file_id") or 0)
    if f is None or not fl.path_of(f).exists():
        row.state, row.error = "failed", "הקובץ לא נמצא בשרת"
        _event(db, row, "priority_failed", {"error": row.error}, now)
        return
    des = (p.get("des") or f.filename)[:80]
    if row.attempts > 0:
        counter("svc_files_get")
        got = client._request("GET", _key(t.docno) + "/EXTFILES_SUBFORM", params={"$select": "EXTFILENUM,EXTFILEDES"}, ok_404=True) or {}
        if any((x.get("EXTFILEDES") or "") == des for x in got.get("value", [])):
            row.state, row.sent_at, row.error = "sent", now, None
            _event(db, row, "priority_written", {"file": des, "found": True}, now)
            return
    data = fl.path_of(f).read_bytes()
    mime = (f.mime or "application/octet-stream").split(";")[0]
    counter("svc_file_put")
    # retries=1: the client never repeats a POST by itself — a lost answer is checked by the name on the next attempt
    client._request("POST", _key(t.docno) + "/EXTFILES_SUBFORM",
                    body={"EXTFILENAME": f"data:{mime};base64," + base64.b64encode(data).decode(), "EXTFILEDES": des}, retries=1)
    row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
    _event(db, row, "priority_written", {"file": des}, now)


LEGACY = "בוטל: הפורטל כותב עכשיו את «סוג קריאה» ולא את הסטטוס — מעבירים את הקריאה שוב בפורטל"
WAITS_FOR_EARLIER = "ממתין: עדכון קודם של הקריאה לא עבר ב-Priority — «שוב» או «ביטול» עליו, ואז זה יישלח"


UNASSIGN_FIELDS = ("TECHNICIANLOGIN", "TECHNICIANLOGIN2", "TECHNICIANLOGIN3")
UNASSIGN_REFUSAL = "שובצו טכנאים"          # Priority's «לקריאה זו שובצו טכנאים ולכן יש לבטל את השיבוץ לפני ביטול הקריאה»
# «שיבוץ» → «עד תאריך» (EDATE) set also counts as «שובצו טכנאים» (production 2026-12-01, after 2.56.1: «מעבדה» passed, the cancel was
# still refused until the owner emptied it by hand). Priority's API empties a date only with its «empty date» 01/01/1988: null is
# answered 200 and ignored, "" is a 400 (Edm.DateTimeOffset) — checked live on SC26000828 (EDATE → null, then «מבוטלת» ok)
EMPTY_DATE = "1988-01-01T00:00:00+02:00"


NO_PLACEHOLDER = ("אין «שם טכנאי שמשמעותו «עוד לא שובץ»» בהגדרות (לשונית «סטטוסים») — Priority לא מבטל קריאה עם טכנאי, ושדה «לטיפול» "
                  "חובה, אז אין במה להחליף אותו")


class Unassignable(Exception):
    """No «nobody yet» login to put in TECHNICIANLOGIN — the cancel cannot be prepared (the row fails with NO_PLACEHOLDER)."""


def _assigned(cur: dict, rules: dict) -> bool:
    """Priority holds the call as «שובצו טכנאים»: TECHNICIANLOGIN other than a «nobody yet» login, TECHNICIANLOGIN2 / 3, or a
    «שיבוץ עד תאריך» (EDATE)."""
    main = cur.get("TECHNICIANLOGIN") or ""
    return bool((main and main not in rules["unassigned_logins"]) or cur.get("TECHNICIANLOGIN2") or cur.get("TECHNICIANLOGIN3")
                or cur.get("EDATE"))


def _unassign(db: AsyncSession, client: Any, counter: Callable[[str], None], row: SvcOutbox, t: SvcTicket, body: dict, now: datetime,
              rules: dict) -> None:
    """Take the call's technicians off in Priority (one PATCH, op `svc_unassign`) before the cancel. «לטיפול» (TECHNICIANLOGIN) is
    required there — an empty value is refused («חסר לטיפול», production 2026-11-30 / 12-01, SC26000822 / 828 / 1362) — so it gets
    the first «nobody yet» login (`rules.unassigned_logins`, «מעבדה»: the calls cancelled by hand in Priority carry it); TECHNICIANLOGIN2
    / 3 are cleared and «שיבוץ עד תאריך» (EDATE) gets Priority's empty date (`EMPTY_DATE`; production 2026-12-01: a call with it is
    refused like one with technicians). The cancel then carries no technician. The portal's own owner / «טכנאים נוספים» stay (who worked on it)."""
    placeholder = (rules.get("unassigned_logins") or [""])[0]
    if not placeholder:
        raise Unassignable(NO_PLACEHOLDER)
    from app.services.service_calls.actions import HELPER_FIELDS
    counter("svc_unassign")
    client._request("PATCH", _key(t.docno), body={"TECHNICIANLOGIN": placeholder, **{f: "" for f in HELPER_FIELDS}, "EDATE": EMPTY_DATE},
                    retries=1)
    for f in UNASSIGN_FIELDS:
        body.pop(f, None)
    t.prio_technician, t.prio_technicians = placeholder, []
    _event(db, row, "priority_unassigned", {"TECHNICIANLOGIN": placeholder, "cleared": [*HELPER_FIELDS, "EDATE"]}, now)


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
    from app.services.service_calls.actions import HELPER_FIELDS, SEND_FIELDS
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
            if row.action == "file":
                await _file(db, client, counter, row, t, now)
                counts["sent" if row.state == "sent" else "failed"] += 1
                continue
            payload = row.payload or {}
            if row.action != "status" or row.expect_call_type is None or "CALLSTATUSCODE" in payload:
                # a write of the old kind (the status / a «status_next» pair, before 2026-11-23 — every new write expects a call
                # type, "" included): the portal no longer writes the status
                row.state, row.error = "cancelled", LEGACY
                continue
            # built on an earlier write of this ticket that did not go (it expects the call type that one failed to set): it waits,
            # without a paid call, until the person presses «שוב» or «ביטול» there (SC26000068, 2026-11-22: it went and got a false
            # «מישהו שינה אותו»). A write made after the failure expects Priority's real call type and goes as usual.
            have = t.call_type or ""
            if row.expect_call_type != have:
                earlier = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == row.ticket_id, SvcOutbox.id < row.id,
                                                                    SvcOutbox.action == "status", SvcOutbox.state.in_(("failed", "conflict"))))).scalars().all()
                if any((o.payload or {}).get("CALLTYPECODE") == row.expect_call_type for o in earlier):
                    row.error = WAITS_FOR_EARLIER
                    stuck.add(row.ticket_id)
                    continue
            counter("svc_status_get")
            cur = client._request("GET", _key(t.docno), params={"$select": "DOCNO,TYPE,CALLTYPECODE,CALLSTATUSCODE,ACTIVEFLAG,TECHNICIANLOGIN,"
                                                                           "TECHNICIANLOGIN2,TECHNICIANLOGIN3,EDATE,STATUSDATE"}) or {}
            why = None
            if cur.get("ACTIVEFLAG") != "Y" or cfg.state_for(cur.get("CALLSTATUSCODE"), status_map, True) in ("closed", "final", "cancelled"):
                why = f"הקריאה כבר סגורה ב-Priority (סטטוס «{cur.get('CALLSTATUSCODE') or '—'}»)"
            elif (cur.get("CALLTYPECODE") or "") != row.expect_call_type:
                why = (f"«סוג קריאה» ב-Priority הוא «{cur.get('CALLTYPECODE') or 'ריק'}» ולא «{row.expect_call_type or 'ריק'}» כפי שהפורטל ציפה — "
                       "השתנה ב-Priority בינתיים, או שעדכון קודם בוטל")
            if why:
                t.call_type = cur.get("CALLTYPECODE") or None      # «שוב» then expects what Priority has (the sync brings the rest)
                row.state, row.error = "conflict", why
                _event(db, row, "priority_conflict", {"priority": cur.get("CALLTYPECODE"), "status": cur.get("CALLSTATUSCODE"),
                                                      "expected": row.expect_call_type}, now)
                counts["conflict"] += 1
                stuck.add(row.ticket_id)
                continue
            # a «טכנאים נוספים» slot may be cleared ("") — the call type / main technician only ever set
            body = {k: payload[k] for k in SEND_FIELDS if payload.get(k) or (k in HELPER_FIELDS and k in payload)}
            # Priority refuses to cancel a call with technicians on it (owner 2026-11-29, SC26001313: «לקריאה זו שובצו טכנאים ולכן יש
            # לבטל את השיבוץ לפני ביטול הקריאה») — for such a call type the technicians are cleared first, in a PATCH of their own
            cleared = False
            if body.get("CALLTYPECODE") in rules["unassign_call_types"]:
                for f in UNASSIGN_FIELDS:          # a cancel never puts a technician on the call (Priority would refuse it for that)
                    body.pop(f, None)
                if _assigned(cur, rules):
                    _unassign(db, client, counter, row, t, body, now, rules)
                    cleared = True
                if not body:
                    row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
                    counts["sent"] += 1
                    continue
            counter("svc_status")
            try:
                res = client._request("PATCH", _key(t.docno), body=body, retries=1) or {}   # one attempt; the outbox retries after a fresh GET
            except PriorityError as e:
                if cleared or not body.get("CALLTYPECODE") or UNASSIGN_REFUSAL not in str(e):
                    raise
                _unassign(db, client, counter, row, t, body, now, rules)   # the same refusal for a call type not in the list: once more
                counter("svc_status")
                res = client._request("PATCH", _key(t.docno), body=body, retries=1) or {}
            row.state, row.sent_at, row.error, row.attempts = "sent", now, None, row.attempts + 1
            t.call_type = res.get("CALLTYPECODE", body.get("CALLTYPECODE", t.call_type))
            t.prio_technician = res.get("TECHNICIANLOGIN", body.get("TECHNICIANLOGIN", t.prio_technician)) or None
            if any(f in body or f in res for f in HELPER_FIELDS):
                t.prio_technicians = [x for x in (res.get(f, body.get(f, (list(t.prio_technicians or []) + ["", ""])[i])) for i, f in enumerate(HELPER_FIELDS)) if x]
            # the status Priority's rules set, from its answer (without one the next read brings it and the state follows it)
            t.prio_status = res.get("CALLSTATUSCODE") or t.prio_status
            t.prio_status_at = _when(res.get("STATUSDATE")) or t.prio_status_at
            t.prio_hash = None          # the next read compares afresh (without an event: the change is ours)
            sent = body.get("CALLTYPECODE")
            if sent and cfg.call_type_for(rules, t.state, t.wait_reason, t.close_code) != sent:
                # after a conflict + «שוב» the sync had brought Priority's state: the portal follows what the person chose again
                st = cfg.state_of_call_type(sent, rules)
                if st and st != t.state:
                    t.state, t.state_since = st, now
                    t.version = (t.version or 1) + 1
            _event(db, row, "priority_written", {**body, **({"status": t.prio_status} if t.prio_status else {})}, now)
            counts["sent"] += 1
        except Unassignable as e:               # nothing was sent: the setting is missing
            row.state, row.error = "failed", str(e)
            _event(db, row, "priority_failed", {"error": str(e)[:300]}, now)
            counts["failed"] += 1
            stuck.add(row.ticket_id)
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
