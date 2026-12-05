"""
Reading the Priority tickets into svc_tickets (docs/service_calls/PRIORITY_FIELDS.md §3). Runs only in Celery
(tasks/service_calls_tasks.py, Redis lock `svc:sync`), never in the API process. READ-ONLY towards Priority.

Priority has no «modified» date on DOCUMENTS_Q, so:
* «full» (every `full_minutes`, and the first time): every ACTIVE ticket whose STATUSDATE or STARTDATE is on / after
  `monitor_from`; local active tickets missing from that list are read again by number (they were closed or cancelled).
* «delta» (every `interval_work_s` inside working hours, `interval_off_s` outside): tickets whose STATUSDATE or STARTDATE is
  after the last read (minus a margin) — active or not, so closings are seen too.
Every call is counted (`priority_sync.port.count`, ops `svc_list` / `svc_get`). With a daily limit set and reached, only a
full list once in a while runs (the card says so). Each change becomes an svc_events row («priority» source).
After the list, the BODY (DOCTEXT_Q_2_SUBFORM) of up to BODY_MAX tickets is read in batches by number (op `svc_text`):
tickets open in a browser now («hot», every run, always first), tickets people work on NOW — «בטיפול» with an owner (once per
WORK_BODY_MINUTES; 2026-11-23: no longer every owned ticket — since the owner follows Priority's technician most tickets have one, and
re-reading them all every 5 minutes pushed the open cards out of BODY_MAX and cost ~2 paid calls a minute), tickets never read,
then those not read for `body_minutes`. New entries
become svc_messages (services/service_calls/body.py); our own replies are recognized by their header line.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcBodySnapshot, SvcEvent, SvcMessage, SvcSettings, SvcTicket
from app.services.service_calls import settings as cfg

log = logging.getLogger(__name__)

FIELDS = ("DOCNO,TYPE,DOC,CUSTNAME,CDES,NAME,PHONENUM,DETAILS,STARTDATE,CALLSTATUSCODE,STATUSDATE,ACTIVEFLAG,"
          "TECHNICIANLOGIN,TECHNICIANLOGIN2,TECHNICIANLOGIN3,SUSERLOGIN,PRIORITY,CALLTYPECODE,SERVTDES,CONTNUM,SERNUM")
PAGE = 1000
BY_NUMBER = 40                  # tickets per «DOCNO eq … or …» request
MARGIN = timedelta(minutes=10)  # overlap of «delta» reads (Priority keeps minutes, clocks differ)
MAX_PAGES = 30
EVENT_TEXT = {
    "new": "הקריאה נקלטה מ-Priority",
    "imported": "נקלטה מההיסטוריה של Priority (תאריכים וסטטוס בלבד)",
    "status": "הסטטוס ב-Priority השתנה",
    "technician": "הטכנאי ב-Priority השתנה",
    "closed": "הקריאה נסגרה ב-Priority",
    "reopened": "הקריאה נפתחה מחדש ב-Priority",
    "vip": "סומנה VIP לפי Priority (סטטוס או סוג קריאה)",
    "vip_contact": "סומנה VIP: איש הקשר מסומן VIP ב«עובדים»",
    "customer_message": "הודעה חדשה בקריאה",
    "body_edited": "הטקסט של הקריאה שונה ב-Priority (לא רק נוסף) — הטקסט המלא בלשונית «טקסט מלא»",
    "prio_file": "נוסף קובץ לקריאה ב-Priority",
    "call_type": "«סוג קריאה» ב-Priority השתנה",
    "state_from_priority": "המצב בפורטל השתנה לפי Priority",
    "owner_from_priority": "המטפל בפורטל השתנה לפי הטכנאי ב-Priority",
    "helpers_from_priority": "הטכנאים הנוספים בפורטל השתנו לפי Priority",
}


BODY_BATCH = 40
# the attachments' list comes with the body (owner 2026-11-22) — the same call; never EXTFILENAME (the whole file as a data: URI)
FILE_SELECT = "EXTFILENUM,EXTFILEDES,SUFFIX,FILESIZE,UDATE"
BODY_MAX = 80
HOT_KEY = "svc:hot"            # Redis sorted set: docno → until (epoch) — cards open in a browser
WORK_STATES = ("in_progress",)      # 2026-11-23: was assigned / in_progress / waiting — see the docstring
WORK_BODY_MINUTES = 5          # the body of a ticket someone works on (not open in a browser) is read again after this


class Reader:
    """GET-only access to DOCUMENTS_Q through the shared Priority connection; every call counted."""

    def __init__(self, client: Any, counter: Callable[[str], None]):
        self.client, self.counter, self.calls = client, counter, 0

    def get(self, op: str, path: str, params: dict) -> dict:
        self.calls += 1
        self.counter(op)
        return self.client._request("GET", path, params=params)

    def rows(self, flt: str) -> list[dict]:
        out, skip = [], 0
        for _ in range(MAX_PAGES):
            page = self.get("svc_list", "DOCUMENTS_Q", {"$select": FIELDS, "$filter": flt, "$orderby": "DOC",
                                                         "$top": str(PAGE), "$skip": str(skip)}).get("value", [])
            out += page
            if len(page) < PAGE:
                break
            skip += PAGE
        return out

    def by_numbers(self, docnos: Iterable[str]) -> list[dict]:
        docnos = list(docnos)
        out = []
        for i in range(0, len(docnos), BY_NUMBER):
            part = docnos[i:i + BY_NUMBER]
            flt = " or ".join("DOCNO eq '" + d.replace("'", "''") + "'" for d in part)
            out += self.get("svc_get", "DOCUMENTS_Q", {"$select": FIELDS, "$filter": flt}).get("value", [])
        return out


    def bodies(self, docnos: Iterable[str]) -> dict[str, tuple[str, list[dict]]]:
        """DOCNO → (the body HTML, the attachments' list), one call per BODY_BATCH tickets (TYPE must be in $select with $expand)."""
        docnos, out = list(docnos), {}
        for i in range(0, len(docnos), BODY_BATCH):
            part = docnos[i:i + BODY_BATCH]
            flt = " or ".join("DOCNO eq '" + d.replace("'", "''") + "'" for d in part)
            for r in self.get("svc_text", "DOCUMENTS_Q", {"$select": "DOCNO,TYPE", "$filter": flt,
                                                          "$expand": f"DOCTEXT_Q_2_SUBFORM,EXTFILES_SUBFORM($select={FILE_SELECT})"}).get("value", []):
                out[r.get("DOCNO")] = (((r.get("DOCTEXT_Q_2_SUBFORM") or {}).get("TEXT")) or "", list(r.get("EXTFILES_SUBFORM") or []))
        return out


def mark_hot(docno: str, minutes: int = 10) -> None:
    """A card is open in a browser: its body is read on the next run (the API never calls Priority itself)."""
    try:
        import redis
        import time
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        r.zadd(HOT_KEY, {docno: time.time() + minutes * 60})
        r.zremrangebyscore(HOT_KEY, "-inf", time.time())
    except Exception:
        pass


def mark_due(docno: str, minutes: int = 2) -> None:
    """Something new was written into the ticket outside the portal (Mail2Priority appended a customer's e-mail, owner 2026-11-28):
    read its body on the next run(s). Never shortens the mark of a card open in a browser (ZADD GT)."""
    try:
        import redis
        import time
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        r.zadd(HOT_KEY, {docno: time.time() + minutes * 60}, gt=True)
    except Exception:
        pass


def hot_now() -> set[str]:
    try:
        import redis
        import time
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, decode_responses=True)
        return set(r.zrangebyscore(HOT_KEY, time.time(), "+inf"))
    except Exception:
        return set()


def _odata_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(v: Optional[str]) -> Optional[datetime]:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _s(v: Any, n: int) -> Optional[str]:
    v = (str(v).strip() if v is not None else "")
    return v[:n] or None


def fields_of(r: dict) -> dict:
    """The Priority values kept on svc_tickets (and hashed to see a change)."""
    techs = [x for x in (_s(r.get("TECHNICIANLOGIN2"), 32), _s(r.get("TECHNICIANLOGIN3"), 32)) if x]
    pr = r.get("PRIORITY")
    return {
        "doc": r.get("DOC"), "custname": _s(r.get("CUSTNAME"), 16), "cust_des": _s(r.get("CDES"), 64),
        "contact_name": _s(r.get("NAME"), 64), "contact_phone": _s(r.get("PHONENUM"), 32), "details": _s(r.get("DETAILS"), 64),
        "started_at": _when(r.get("STARTDATE")), "prio_status": _s(r.get("CALLSTATUSCODE"), 32),
        "prio_status_at": _when(r.get("STATUSDATE")), "prio_active": r.get("ACTIVEFLAG") == "Y",
        "prio_technician": _s(r.get("TECHNICIANLOGIN"), 32), "prio_technicians": techs, "prio_opened_by": _s(r.get("SUSERLOGIN"), 32),
        "prio_priority": int(pr) if isinstance(pr, (int, float)) else None, "call_type": _s(r.get("CALLTYPECODE"), 32),
        "service_type": _s(r.get("SERVTDES"), 64), "contract_no": _s(r.get("CONTNUM"), 32), "serial_no": _s(r.get("SERNUM"), 64),
    }


def _hash(f: dict) -> str:
    return hashlib.sha256(json.dumps(f, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


async def get_or_create(db: AsyncSession) -> SvcSettings:
    row = await db.get(SvcSettings, 1)
    if row is None:
        row = SvcSettings(id=1, auto_sync=True, interval_work_s=60, interval_off_s=900, full_minutes=60, calendar={}, status_map={}, last_sync={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def calls_today() -> int:
    """Calls of this module to Priority today (UTC day, as the portal's «קריאות ל-Priority» card counts them)."""
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, decode_responses=True)
        h = r.hgetall("prio:api:" + datetime.now(timezone.utc).strftime("%Y%m%d"))
        return sum(int(v) for k, v in h.items() if k.startswith("svc_"))
    except Exception:
        return 0


def due(row: SvcSettings, now: Optional[datetime] = None, used_today: Optional[int] = None) -> Optional[str]:
    """«full», «delta» or None. Nothing before `monitor_from` is set."""
    if not row.monitor_from:
        return None
    now = now or datetime.now(timezone.utc)
    full_every = timedelta(minutes=row.full_minutes or 60)
    if row.daily_call_limit and (used_today if used_today is not None else calls_today()) >= row.daily_call_limit:
        # the limit is reached: one full list per `full_minutes` at most, no deltas (the card says so)
        return "full" if not row.last_full_at or now - row.last_full_at >= full_every else None
    if not row.last_full_at or now - row.last_full_at >= full_every:
        return "full"
    last = _when((row.last_sync or {}).get("at"))
    if not last or (now - last).total_seconds() >= cfg.interval_s(row, now):
        # a short monitored list (production: ~90 active) fits one page: a full read costs the same one call as a delta and
        # also sees what does not move STATUSDATE — the technician («לטיפול») and the call type, the most frequent changes
        return "full" if 0 <= _active_last(row) < PAGE else "delta"
    return None


def _active_last(row: SvcSettings) -> int:
    """How many active tickets the last successful full read returned (-1: unknown)."""
    c = (row.last_sync or {}).get("counts") or {}
    return int(c["active"]) if isinstance(c.get("active"), int) else -1


async def _company_map(db: AsyncSession) -> dict[str, Any]:
    from app.models.company import Company
    from app.services import portfolio_home as ph
    out = {}
    for c in (await db.execute(select(Company))).scalars().all():
        cn = (ph.custname_of(c.portfolio_data) or "").upper()
        if cn and cn not in out:
            out[cn] = c.id
    return out


def _event(db: AsyncSession, t: SvcTicket, kind: str, data: Optional[dict] = None, now: Optional[datetime] = None) -> None:
    db.add(SvcEvent(ticket_id=t.id, kind=kind, source="priority", data=data or {}, at=now or datetime.now(timezone.utc)))


async def apply_rows(db: AsyncSession, rows: list[dict], status_map: dict, companies: dict, now: datetime,
                     monitor_from: date, rules: Optional[dict] = None) -> dict:
    """Upsert the rows read from Priority; returns counts."""
    rules = rules or cfg.normalize_rules(None)
    counts = {"read": len(rows), "new": 0, "changed": 0, "closed": 0, "skipped_old": 0}
    touched: list[SvcTicket] = []
    border = cfg.day_start(monitor_from)
    docnos = [r.get("DOCNO") for r in rows if r.get("DOCNO")]
    have = {t.docno: t for t in (await db.execute(select(SvcTicket).where(SvcTicket.docno.in_(docnos)))).scalars().all()} if docnos else {}
    owners = await _owner_maps(db, [t.id for t in have.values()])
    for r in rows:
        docno = _s(r.get("DOCNO"), 16)
        if not docno:
            continue
        f = fields_of(r)
        h = _hash(f)
        t = have.get(docno)
        if t is None:
            # an old ticket that only shows up because of the overlap: below the border it is not monitored
            if max((d for d in (f["started_at"], f["prio_status_at"]) if d), default=border) < border:
                counts["skipped_old"] += 1
                continue
            t = SvcTicket(docno=docno, **f, prio_hash=h, synced_at=now, company_id=companies.get((f["custname"] or "").upper()),
                          state=cfg.state_for(f["prio_status"], status_map, f["prio_active"]), state_since=now, version=1)
            if cfg.is_vip(f["prio_status"], f["call_type"], rules):
                t.vip, t.vip_source = True, "priority"
            db.add(t)
            await db.flush()
            _event(db, t, "new", {"status": f["prio_status"], "technician": f["prio_technician"]}, now)
            await _follow_owner(db, t, f["prio_technician"], False, rules, owners, now)
            _follow_helpers(db, t, f["prio_technicians"], True, rules, owners, now)
            counts["new"] += 1
            have[docno] = t
            touched.append(t)
            continue
        t.synced_at = now
        if t.prio_hash == h:
            # the same row as before — still, a ticket whose portal owner is not Priority's technician is put right
            if await _follow_owner(db, t, f["prio_technician"], False, rules, owners, now):
                t.version = (t.version or 1) + 1
                touched.append(t)
            continue
        counts["changed"] += 1
        if f["prio_status"] != t.prio_status:
            _event(db, t, "status", {"before": t.prio_status, "after": f["prio_status"]}, now)
        if (f["call_type"] or "") != (t.call_type or ""):
            _event(db, t, "call_type", {"before": t.call_type, "after": f["call_type"]}, now)
        # the portal's state follows «סוג קריאה» first, then the status (settings.follow_priority, owner 2026-11-23)
        moved = False
        was_closed = (not t.prio_active) or t.state in ("closed", "final", "cancelled")
        nxt = cfg.follow_priority(t, f, rules, status_map)
        if nxt is not None and (nxt[0] != t.state or (nxt[0] == "waiting" and nxt[1] and nxt[1] != t.wait_reason)):
            new_state, reason = nxt
            _event(db, t, "state_from_priority", {"before": cfg.label_of(t), "after": cfg.state_label(new_state, f["prio_status"], f["prio_active"]),
                                                  **({"reason": cfg.WAIT_REASONS[reason]} if reason else {})}, now)
            if new_state != t.state:
                t.state_since = now
            t.state = new_state
            if new_state == "waiting":
                t.wait_reason = reason or t.wait_reason
            else:
                t.wait_reason, t.follow_up_at = None, None
            moved = True
        moved = moved or t.prio_active != f["prio_active"]
        if not t.vip and cfg.is_vip(f["prio_status"], f["call_type"], rules):
            t.vip, t.vip_source = True, "priority"
            _event(db, t, "vip", {}, now)
        tech_changed = f["prio_technician"] != t.prio_technician
        if tech_changed:
            _event(db, t, "technician", {"before": t.prio_technician, "after": f["prio_technician"]}, now)
        if t.prio_active and not f["prio_active"]:
            _event(db, t, "closed", {"status": f["prio_status"]}, now)
            counts["closed"] += 1
        elif not t.prio_active and f["prio_active"]:
            _event(db, t, "reopened", {"status": f["prio_status"]}, now)
        if not was_closed and (not f["prio_active"] or t.state in ("closed", "final", "cancelled")):
            t.closed_at, t.closed_by_id = now, None    # closed in Priority, not here: «סגורות» shows this moment and «Priority» (owner 2026-12-05)
        helpers_changed = list(f["prio_technicians"] or []) != list(t.prio_technicians or [])
        for k, v in f.items():
            setattr(t, k, v)
        if t.company_id is None and f["custname"]:
            t.company_id = companies.get(f["custname"].upper())
        t.prio_hash = h
        # the portal's owner follows Priority's technician (owner 2026-11-23)
        moved = await _follow_owner(db, t, f["prio_technician"], tech_changed, rules, owners, now) or moved
        if helpers_changed:
            _follow_helpers(db, t, f["prio_technicians"], False, rules, owners, now)
        if moved:
            # only a change of the portal's state (or Priority's «active») makes an open card stale — a new status / technician /
            # call type alone does not (owner 2026-11-23: after every write the next read gave «הקריאה עודכנה בינתיים»)
            t.version = (t.version or 1) + 1
        touched.append(t)
    counts["contacts"] = await match_contacts(db, [t for t in touched if t.company_id], now)
    return counts


UNSENT = ("pending", "failed", "conflict")


async def _owner_maps(db: AsyncSession, ticket_ids: list[int]) -> dict:
    """For `_follow_owner`: Priority login → portal user (active users with a «שם ב-Priority»), user → login, and the tickets
    with a write of the portal not sent yet (theirs wins — Priority will get it)."""
    from app.models.service_calls import SvcOutbox, SvcTechnician
    from app.models.user import User
    pairs = (await db.execute(select(SvcTechnician.priority_login, SvcTechnician.user_id).join(User, User.id == SvcTechnician.user_id)
                              .where(SvcTechnician.priority_login.isnot(None), User.is_active.is_(True)))).all()
    unsent = set((await db.execute(select(SvcOutbox.ticket_id).where(SvcOutbox.ticket_id.in_(ticket_ids), SvcOutbox.state.in_(UNSENT)))).scalars().all()) \
        if ticket_ids else set()
    return {"user": {lg: uid for lg, uid in pairs}, "login": {uid: lg for lg, uid in pairs}, "unsent": unsent}


async def _follow_owner(db: AsyncSession, t: SvcTicket, login: Optional[str], changed: bool, rules: dict, maps: dict, now: datetime) -> bool:
    """Owner 2026-11-23: the portal's owner = the portal user of Priority's technician («שם ב-Priority» on «טכנאים»). The
    «nobody yet» logins («מעבדה», «ODATA») and a technician who is not a portal user mean no owner. It is applied when the
    technician changed in Priority, when the ticket has no owner and the technician is a portal user, and when the owner has a
    Priority login of their own that is not the technician (their own write would have put it there). Never on a closed ticket,
    or while the portal's own write to this ticket waits / failed (it will change Priority). Returns whether the owner changed.
    «משויכת» without an owner becomes «ממתינה להקצאה» and «ממתינה להקצאה» with one — «משויכת»; the old owner's timer on the
    ticket stops and a waiting hand-over is cancelled."""
    if t.state in ("closed", "final", "cancelled") or not t.prio_active or t.id in maps["unsent"]:
        return False
    target = None if not login or login in rules["unassigned_logins"] else maps["user"].get(login)
    if target == t.owner_id:
        return False
    if not (changed or t.owner_id is None or t.owner_id in maps["login"]):
        return False                     # an owner without a Priority login: nothing to compare with
    from app.models.user import User
    from app.services.service_calls import timer
    from app.services.service_calls.transfers import cancel_open
    before = await db.get(User, t.owner_id) if t.owner_id else None
    after = await db.get(User, target) if target else None
    t.owner_id = target
    if target and t.state == "unassigned":
        t.state, t.state_since = "assigned", now
    elif not target and t.state == "assigned":
        t.state, t.state_since = "unassigned", now
    await cancel_open(db, t.id, "הטכנאי הוחלף ב-Priority")
    if before is not None:
        await timer.stop(db, before, commit=False, only_ticket=t.id, note="הטכנאי הוחלף ב-Priority")
    name = lambda u: (u.full_name or u.username) if u else None   # noqa: E731
    _event(db, t, "owner_from_priority", {"before": name(before), "after": name(after), "technician": login}, now)
    return True


def _follow_helpers(db: AsyncSession, t: SvcTicket, logins: list, new: bool, rules: dict, maps: dict, now: datetime) -> bool:
    """«טכנאים נוספים» follow Priority's TECHNICIANLOGIN2 / 3 when they changed there (owner 2026-11-29): each login → its portal user
    («שם ב-Priority»); «nobody» logins and logins of no portal user are left out; the owner is never his own helper. Not on a closed
    ticket or while the portal's own write waits (it will change Priority)."""
    if t.state in ("closed", "final", "cancelled") or not t.prio_active or t.id in maps["unsent"]:
        return False
    ids = []
    for lg in logins or []:
        uid = None if not lg or lg in rules["unassigned_logins"] else maps["user"].get(lg)
        if uid and uid != t.owner_id and str(uid) not in ids:
            ids.append(str(uid))
    if ids == [str(x) for x in (t.helpers or [])]:
        return False
    if not ids and new:
        return False
    t.helpers = ids
    _event(db, t, "helpers_from_priority", {"technicians": [x for x in logins or [] if x]}, now)
    return True


async def match_contacts(db: AsyncSession, tickets: list[SvcTicket], now: datetime) -> int:
    """The ticket's contact (NAME / PHONENUM) → ONE employee of the same company on «עובדים», by phone, else by name (word
    order ignored) — never a guess: several or none = no link. A VIP employee («קוד תפקיד» VIP) makes the ticket VIP."""
    if not tickets:
        return 0
    from app.models.employee import Employee
    from app.services.mail2priority.priority_client import phone_keys
    from app.services.priority_sync.columns import VIP_COLUMN, VIP_VALUE
    from app.services.priority_sync.engine import canon
    emps = (await db.execute(select(Employee).where(Employee.company_id.in_({t.company_id for t in tickets}), Employee.hidden_at.is_(None)))).scalars().all()
    by_co: dict = {}
    for e in emps:
        by_co.setdefault(e.company_id, []).append(e)
    n = 0
    for t in tickets:
        people = by_co.get(t.company_id, [])
        found = None
        keys = phone_keys(t.contact_phone) if t.contact_phone else set()
        if keys:
            hits = [e for e in people if keys & (phone_keys(e.work_phone) | phone_keys(e.mobile_phone))]
            found = hits[0] if len(hits) == 1 else None
        if found is None and t.contact_name:
            want = canon("NAME", t.contact_name)
            hits = [e for e in people if canon("NAME", e.full_name) == want]
            found = hits[0] if len(hits) == 1 else None
        if found is not None and found.id != t.employee_id:
            t.employee_id = found.id
            n += 1
        if found is not None and not t.vip and str((found.priority_fields or {}).get(VIP_COLUMN) or "").strip().upper() == VIP_VALUE:
            t.vip, t.vip_source = True, "contact"
            _event(db, t, "vip_contact", {"employee": found.full_name}, now)
    return n


async def run(db: AsyncSession, reader: Reader, kind: str, now: Optional[datetime] = None) -> dict:
    """One read; updates svc_settings.last_* and returns the result written to `last_sync`."""
    now = now or datetime.now(timezone.utc)
    row = await get_or_create(db)
    if not row.monitor_from:
        return {"kind": kind, "at": now.isoformat(), "ok": False, "error": "לא נקבע מאיזה תאריך לעקוב אחרי קריאות"}
    status_map = cfg.normalize_status_map(row.status_map)
    border = cfg.day_start(row.monitor_from)
    companies = await _company_map(db)
    result: dict = {"kind": kind, "at": now.isoformat()}
    try:
        if kind == "full":
            b = _odata_time(border)
            rows = reader.rows(f"ACTIVEFLAG eq 'Y' and (STATUSDATE ge {b} or STARTDATE ge {b})")
            active_read = len(rows)
            seen = {r.get("DOCNO") for r in rows}
            # only tickets inside the border: after «מעקב מתאריך» moved later, older ones are no longer re-read every hour
            inside = or_(SvcTicket.started_at >= border, SvcTicket.prio_status_at >= border)
            missing = [d for (d,) in (await db.execute(select(SvcTicket.docno).where(SvcTicket.prio_active.is_(True), inside))).all() if d not in seen]
            if missing:
                rows += reader.by_numbers(missing)
        else:
            since = max(border, (row.last_list_at or border) - MARGIN)
            s = _odata_time(since)
            rows = reader.rows(f"STATUSDATE ge {s} or STARTDATE ge {s}")
        counts = await apply_rows(db, rows, status_map, companies, now, row.monitor_from, cfg.normalize_rules(row.rules))
        if kind == "full":
            counts["active"] = active_read
        row.last_list_at = now
        if kind == "full":
            row.last_full_at = now
        await db.commit()
        counts["bodies"] = await read_bodies(db, reader, now, row.body_minutes or 60)
        result.update(ok=True, counts=counts, calls=reader.calls)
    except Exception as exc:   # noqa: BLE001 — the text goes to the card; Priority's own Hebrew error when it is one
        await db.rollback()
        row = await get_or_create(db)
        log.warning("service_calls sync %s failed: %s", kind, exc)
        result.update(ok=False, error=str(exc)[:300], calls=reader.calls)
    row.last_sync = result
    await db.commit()
    return result


async def refresh_one(db: AsyncSession, reader: Reader, docno: str, now: Optional[datetime] = None) -> dict:
    """«רענון מ-Priority» of one ticket (a person's button, owner 2026-11-23): its row by number and its body — 2 counted GETs
    (`svc_get`, `svc_text`), through the same `apply_rows` / `apply_body` as the scheduled read. Celery only."""
    now = now or datetime.now(timezone.utc)
    row = await get_or_create(db)
    t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
    if t is None or not row.monitor_from:
        return {"ok": False, "error": "הקריאה לא במעקב"}
    rows = reader.by_numbers([docno])
    counts = await apply_rows(db, rows, cfg.normalize_status_map(row.status_map), await _company_map(db), now, row.monitor_from,
                              cfg.normalize_rules(row.rules))
    await db.commit()
    texts = reader.bodies([docno])
    if docno in texts:
        await db.refresh(t)
        html_text, prio_files = texts[docno]
        first = t.body_read_at is None
        counts["messages"] = await apply_body(db, t, html_text, now, await _people(db))
        await apply_files(db, t, prio_files, now, first)
        await db.commit()
    return {"ok": True, "counts": counts, "calls": reader.calls}


# ---------------------------------------------------------------- the body → messages

async def _people(db: AsyncSession) -> set[str]:
    """Names a technician signs with in Priority: portal users' full names and the mapped Priority logins."""
    from app.models.service_calls import SvcTechnician
    from app.models.user import User
    names = {n for (n,) in (await db.execute(select(User.full_name).where(User.full_name.isnot(None)))).all() if n}
    names |= {n for (n,) in (await db.execute(select(SvcTechnician.priority_login).where(SvcTechnician.priority_login.isnot(None)))).all() if n}
    return {n.strip() for n in names}


def body_due(tickets: Iterable[Any], hot: set, now: datetime, body_minutes: int) -> list:
    """Which active tickets get their body read in this run, most urgent first (at most BODY_MAX)."""
    old = now - timedelta(minutes=body_minutes)
    work_old = now - timedelta(minutes=WORK_BODY_MINUTES)
    never = datetime.min.replace(tzinfo=timezone.utc)

    def rank(t: Any):
        if t.docno in hot:              # its card is open in a browser: every run, before anything else
            return (0, (t.body_read_at or never).timestamp())
        if t.owner_id is not None and t.state in WORK_STATES:
            if t.body_read_at is None or t.body_read_at < work_old:
                return (1, (t.body_read_at or never).timestamp())
            return None
        if t.body_read_at is None:      # never read: the newest first (a first sync can bring hundreds of old tickets)
            return (2, -(t.started_at or now).timestamp())
        if t.body_read_at < old:
            return (3, t.body_read_at.timestamp())
        return None
    ranked = [(r, t) for t in tickets if (r := rank(t)) is not None]
    ranked.sort(key=lambda x: x[0])
    return [t for _, t in ranked[:BODY_MAX]]


async def read_bodies(db: AsyncSession, reader: Reader, now: datetime, body_minutes: int, hot: Optional[set] = None) -> dict:
    hot = hot_now() if hot is None else hot
    tickets = (await db.execute(select(SvcTicket).where(SvcTicket.prio_active.is_(True)))).scalars().all()
    due_tickets = body_due(tickets, hot, now, body_minutes)
    if not due_tickets:
        return {"read": 0, "new": 0}
    texts = reader.bodies(t.docno for t in due_tickets)
    people = await _people(db)
    counts = {"read": len(texts), "new": 0}
    for t in due_tickets:
        if t.docno in texts:
            first = t.body_read_at is None
            html_text, prio_files = texts[t.docno]
            counts["new"] += await apply_body(db, t, html_text, now, people)
            await apply_files(db, t, prio_files, now, first)
    await db.commit()
    return counts


async def apply_files(db: AsyncSession, t: SvcTicket, rows: list[dict], now: datetime, first: bool) -> None:
    """The ticket's attachments in Priority as just read: new ones added (a timeline event unless it is the first read), changed ones
    updated, those no longer listed hidden (`gone_at`). The bytes are never read here (`prio_files.fetch`, on a person's request)."""
    from app.models.service_calls import SvcPrioFile
    have = {f.num: f for f in (await db.execute(select(SvcPrioFile).where(SvcPrioFile.ticket_id == t.id))).scalars().all()}
    seen: set[int] = set()
    for r in rows:
        try:
            num = int(r.get("EXTFILENUM"))
        except (TypeError, ValueError):
            continue
        seen.add(num)
        name = _s(r.get("EXTFILEDES"), 255) or f"file-{num}"
        size = r.get("FILESIZE") if isinstance(r.get("FILESIZE"), int) else None
        f = have.get(num)
        if f is None:
            db.add(SvcPrioFile(ticket_id=t.id, num=num, name=name, suffix=_s(r.get("SUFFIX"), 20), size=size, prio_at=_when(r.get("UDATE"))))
            if not first:
                _event(db, t, "prio_file", {"name": name}, now)
            continue
        if (f.name, f.size) != (name, size):           # another file under the same number: the kept copy is no longer it
            f.state, f.stored, f.mime, f.sha256, f.error, f.fetched_at = None, None, None, None, None, None
        f.name, f.suffix, f.size, f.prio_at, f.gone_at = name, _s(r.get("SUFFIX"), 20), size, _when(r.get("UDATE")), None
    for num, f in have.items():
        if num not in seen and f.gone_at is None:
            f.gone_at = now


async def apply_body(db: AsyncSession, t: SvcTicket, html_text: str, now: datetime, people: set[str]) -> int:
    """One ticket's body read now; returns how many new messages it brought."""
    from app.services.service_calls import body as bd
    text = bd.plain(html_text)
    t.body_read_at = now
    snap = await db.get(SvcBodySnapshot, t.id)
    h = bd.digest(text)
    if snap is not None and snap.hash == h:
        snap.read_at = now
        return 0
    first = snap is None
    part = text if first else bd.new_part(snap.text, text)
    if snap is None:
        snap = SvcBodySnapshot(ticket_id=t.id, text=text, hash=h, read_at=now)
        db.add(snap)
    else:
        snap.text, snap.hash, snap.read_at = text, h, now
    if part is None:
        _event(db, t, "body_edited", {}, now)
        return 0
    n = 0
    for e in reversed(bd.split(part)):            # oldest first
        if e.header:
            mine = (await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id, SvcMessage.header_key == e.header))).scalars().first()
            if mine is not None:                  # our own reply (or an entry already known): it reached Priority
                continue
        if e.kind == "unknown":
            kind, source = "unknown", "unknown"
        elif e.kind == "tech" or (e.kind == "priority" and e.author in people):     # «תאריך …» + «בברכה, name»: a technician
            kind, source = "reply", "priority"
        else:
            kind, source = "customer", ("bots" if e.kind == "ours" else "priority")
        db.add(SvcMessage(ticket_id=t.id, kind=kind, source=source, author=(e.author or None) and e.author[:120], text=e.text[:20000],
                          header_key=(e.header or None) and e.header[:255], history=first, at=e.at or now))
        n += 1
        if not first and kind == "customer":
            t.last_customer_at = now
            _event(db, t, "customer_message", {"author": e.author}, now)
    return n
