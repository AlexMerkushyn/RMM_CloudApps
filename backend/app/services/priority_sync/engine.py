"""
One run of a company: its employees ↔ the contacts of its Priority customer (custname from «דף הבית»).
Rules of the owner, 2026-10-19 (docs/EMPLOYEES_SYNC_AUDIT.md, docs/PRIORITY_SYNC.md):

- An employee and a contact are linked only by Priority's own identity: the stored key (NAME + FIRM) or Priority's contact
  number (PHONE — kept when the contact is renamed). A match by e-mail → phone → name (services/employee_match.py) is only a
  «הצעת קישור» (services/employee_links.py) — a person compares and decides; nothing is linked by itself.
- mode «pull» (the schedule, «קבלת נתונים מ-Priority», «בדיקה» = dry run): reads only. Priority is the main list — a linked
  employee gets Priority's values; what the portal changed and did not send stays waiting (`employees.proposed`); where the
  portal and Priority contradict each other (Priority changed while a change waited, or they differ since before the link)
  the proposal is marked `conflict` with the explanation and a person chooses. A contact nobody has → a suggestion when it
  looks like an employee, else a new employee (create_on_portal). A linked contact gone from Priority → `priority_missing`,
  unless it looks like a renamed one (a suggestion instead).
- mode «push» (`approve` = the employees a person sends by «שליחה ל-Priority», `kinds` = only some kinds, e.g. the nightly
  «לא פעיל»): exactly what `employee_identity.outbox` says goes — the proposals (the portal's choice replaces Priority's
  value), the status, the password (one is made for an employee without a password, owner 2026-10-19), a new contact for
  a person without one; a blocked item is reported with its reason. A value Priority refuses (an unknown code, e.g.
  «קוד תפקיד V») is left out and the rest is written; the proposal is marked `refused` with Priority's answer.
- Every run that writes holds the company's lock (lock.py) — two runs never work on the same employees together.
Employees waiting for deletion and hidden ones are left out; their contacts are never imported back.
"""
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.models.company import Company
from app.models.employee import Employee
from app.models.priority_sync import PrioritySyncCompany, PrioritySyncRun
from app.services import employee_fields as ef
from app.services import portfolio_home as ph
from app.services.mail2priority.priority_client import PriorityError, phone_keys
from app.services import employee_proposals as prop
from app.services import site_password as sp
from app.services.priority_sync.columns import COLUMNS, PASSWORD, PASSWORD_MAX, SITE_CONTACT, SITE_FLAGS, STATUS, VIP_COLUMN, VIP_VALUE
from app.services.priority_sync.port import Port, SyncError, contact_id, key_of
from app.services.priority_sync.settings import pulls, pushes

log = logging.getLogger(__name__)
SNAP = "_sync"          # employee.priority_fields[SNAP] = {column: value both sides had after the last run}


# ---------- fields ----------

def ensure_fields(settings: dict, opts: dict) -> tuple[dict, list[str]]:
    """The company's field schema with a field for every synced column. Returns (settings, labels of the new fields)."""
    fields = [dict(f) for f in settings["fields"]]
    by_col = {f["priority"]: f for f in fields if f.get("priority")}
    labels = {ef._norm(f["label"]): f for f in fields}
    added = []
    for col, (label, type_, _len, _w, builtin) in COLUMNS.items():
        if opts["fields"][col]["direction"] == "off" or col in by_col:
            continue
        if builtin:
            f = next(x for x in fields if x["key"] == builtin)
            f["priority"] = col
            by_col[col] = f
            continue
        want = opts["fields"][col]["label"]
        same = labels.get(ef._norm(want))
        if same and not same.get("priority") and not same["builtin"] and same["type"] in (type_, "text", "textarea"):
            same["priority"] = col            # e.g. «מחלקה» brought by the M365 sync
            if same["type"] != type_ and type_ in ("checkbox", "date", "number"):
                same["type"] = type_
            by_col[col] = same
            continue
        name = want if ef._norm(want) not in labels else f"{want} (Priority)"
        f = ef._field(ef.new_field_key(), name[:ef.MAX_LABEL], type_, False, visible=True, in_table=col in SITE_FLAGS, priority=col)
        fields.append(f)
        labels[ef._norm(name)] = f
        by_col[col] = f
        added.append(name)
    return {**settings, "fields": fields}, added


def field_map(settings: dict) -> dict:
    return {f["priority"]: f for f in settings["fields"] if f.get("priority") in COLUMNS}


# ---------- values ----------

def canon(col: str, value) -> str:
    """One comparable text for a value of either side."""
    if value is None:
        return ""
    t = COLUMNS[col][1] if col in COLUMNS else "text"
    if t == "checkbox":
        return "Y" if value is True or str(value).strip().upper() in ("Y", "TRUE", "1") else ""
    if t == "date":
        return ef.parse_date(value) or ""
    if t == "number":
        try:
            return str(int(float(value)))
        except (TypeError, ValueError):
            return ""
    s = str(value).strip()
    if col == "NAME":                         # Priority writes «last first» itself (2026-10-20): the order of words is not a change
        return " ".join(sorted(s.split()))
    if t == "email":
        return s.lower()
    if t == "phone":
        keys = phone_keys(s)
        return min(keys) if keys else re.sub(r"\D", "", s)
    return s


def portal_raw(e: Employee, f: dict):
    return getattr(e, f["key"]) if f["builtin"] else (e.extra_data or {}).get(f["key"])


def to_priority(col: str, value):
    t, maxlen = COLUMNS[col][1], COLUMNS[col][2]
    if col == VIP_COLUMN:                     # «קוד תפקיד» is only the VIP mark (owner 2026-10-19): any text → VIP
        return VIP_VALUE if str(value or "").strip() else ""
    if t == "checkbox":
        return "Y" if canon(col, value) == "Y" else ""
    if t == "date":
        d = canon(col, value)
        return f"{d}T00:00:00Z" if d else None
    if t == "number":
        c = canon(col, value)
        return int(c) if c else None
    s = "" if value is None else str(value).strip()
    return s[:maxlen] if maxlen else s


def to_portal(col: str, value):
    t = COLUMNS[col][1]
    if t == "checkbox":
        return canon(col, value) == "Y"
    if t in ("date", "number"):
        c = canon(col, value)
        return (int(c) if t == "number" else c) if c else None
    s = "" if value is None else str(value).strip()
    return s or None


def portal_name(c: dict) -> str:
    """A contact's name as the portal shows it. Priority builds NAME as «last first» when the contact has a first and a last
    name (seen 2026-10-20: the portal created «Avigail Engel», Priority keeps «Engel Avigail») — the portal shows «first last»."""
    name = re.sub(r"\s+", " ", str(c.get("NAME") or "")).strip()
    first, last = str(c.get("FIRSTNAME") or "").strip(), str(c.get("LASTNAME") or "").strip()
    if first and last and name and sorted(name.split()) == sorted(f"{first} {last}".split()):
        return f"{first} {last}"
    return name


def contact_value(col: str, c: dict):
    """The portal value of a contact's column (the name in the portal's order)."""
    return (portal_name(c) or None) if col == "NAME" else to_portal(col, c.get(col))


def set_portal(e: Employee, f: dict, value) -> None:
    if f["builtin"]:
        if f["key"] == "full_name" and not value:
            return
        setattr(e, f["key"], value)
    else:
        extra = dict(e.extra_data or {})
        if value in (None, ""):
            extra.pop(f["key"], None)
        else:
            extra[f["key"]] = value
        e.extra_data = extra
        flag_modified(e, "extra_data")


# ---------- writing: one place for Priority's refusals ----------

# columns Priority checks against its own tables: an unknown value refuses the whole contact
CODE_COLUMNS = ("POSITIONCODE", "DCODE", "AGENTCODE", "LANG", "OWNERLOGIN", "TITLEDES", "GENDER")
_UNKNOWN = ("לא קיים", "אינו קיים", "does not exist", "not exist", "not found in")


def refused_columns(err, fields: dict) -> list:
    """The columns of `fields` Priority refused in `err` — an unknown code («ערך 'V' לא קיים בעמודה 'קוד תפקיד'»)."""
    text = str(err)
    if not any(w in text for w in _UNKNOWN):
        return []
    named = [c for c in fields if c in COLUMNS and c != "NAME" and (f"'{COLUMNS[c][0]}'" in text or COLUMNS[c][0] in text or c in text)]
    return named or [c for c in fields if c in CODE_COLUMNS]


async def write(call, fields: dict, row: dict):
    """call(fields) under the refusal rules: a value Priority refuses (an unknown code) is left out and the rest written.
    Returns (Priority's answer, {column: Priority's text} left out). Raises PriorityError when nothing could be written.
    (A new NAME of a linked contact never comes here — `_Run.send_contact` renames it through PHONEBOOK.)"""
    left: dict = {}
    while True:
        try:
            answer = await run_in_threadpool(call, dict(fields)) if fields else None
            return answer, left
        except PriorityError as err:
            bad = refused_columns(err, fields)
            if not bad or len(bad) >= len(fields):
                raise
            for c in bad:
                v = fields.pop(c)
                left[c] = str(err)[:200]
                row["warnings"].append(f"«{COLUMNS[c][0]}» לא נשלח: Priority לא מקבלת את הערך «{v}» — {str(err)[:120]}")


def new_from_contact(db, company: Company, settings: dict, opts: dict, c: dict, custname: str) -> Employee:
    """A contact nobody has → a new employee (create_on_portal), linked to it."""
    now = datetime.now(timezone.utc)
    fmap = field_map(settings)
    cols = [col for col in fmap if opts["fields"][col]["direction"] != "off"]
    inactive = (c.get(STATUS) or "") == "Y"
    import uuid as _uuid
    e = Employee(id=_uuid.uuid4(), company_id=company.id, full_name=portal_name(c) or "—", extra_data={}, source="priority")
    for col in cols:
        if pulls(opts, col):
            set_portal(e, fmap[col], contact_value(col, c))
    e.terminated_date = now if inactive else None
    e.priority_key = key_of(custname, c)
    e.priority_fields = {SNAP: {**{col: canon(col, c.get(col)) for col in cols}, STATUS: "Y" if inactive else ""}}
    e.priority_synced_at = now
    pw = (c.get(PASSWORD) or "").strip()
    if pw:
        e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(pw), now, False
    db.add(e)
    from app.services import employee_history as hist
    hist.record(db, e, "create", "priority", None, note=f"נוסף מאיש קשר ב-Priority ({custname})")
    return e


def _error(e: Employee, text: Optional[str]) -> None:
    pf = dict(e.priority_fields or {})
    if text:
        pf["_error"] = {"at": datetime.now(timezone.utc).isoformat(), "text": text[:300]}
    else:
        pf.pop("_error", None)
    e.priority_fields = pf
    flag_modified(e, "priority_fields")


# ---------- a run ----------

COUNTS = ("pushed", "pulled", "created_priority", "created_portal", "status", "missing", "errors", "kept", "suggested",
          "skipped", "conflicts", "awaiting")


async def run(db: AsyncSession, company: Company, port: Port, opts: dict, trigger: str, user_name: str,
              dry_run: bool = False, contacts: Optional[list] = None, only: Optional[set] = None,
              approve: Optional[set] = None, mode: str = "pull", kinds: Optional[set] = None, cached: bool = False,
              suggest: bool = False) -> PrioritySyncRun:
    """mode «pull» (reads only) or «push» (`approve` = the employees sent now; `kinds` = only these outbox kinds).
    `contacts`: read beforehand (Port.read_many — fewer paid calls); `cached` = they are our copy, not a fresh read (the
    copy is then not renewed). `only`: the run handles these employees alone. `suggest`: a dry run still records the «הצעות
    קישור» it finds (the approval tabs: a person sees the comparison button at once) — nothing else is written."""
    from app.services.priority_sync.lock import Busy, company_lock
    company_id, custname = company.id, ph.custname_of(company.portfolio_data)   # read before a rollback expires them
    rec = PrioritySyncRun(company_id=company_id, trigger=trigger, dry_run=dry_run, user_name=user_name, status="running")
    db.add(rec)
    await db.commit()
    run_id = rec.id
    r = _Run(db, company, port, opts, custname, dry_run=dry_run, only=only, kinds=kinds,
             approve={str(x) for x in (approve or ())} if mode == "push" else set())
    r.user_name = user_name
    r.record_suggestions = suggest or not dry_run
    try:
        if dry_run:
            await r.go(contacts)
        else:
            async with company_lock(company_id):
                await r.go(contacts)
        status, error = ("partial" if r.counts["errors"] else "ok"), None
    except (SyncError, Busy) as e:
        await db.rollback()
        status, error = "error", str(e)
    except Exception as e:           # never leave the run «running»
        await db.rollback()
        log.exception("priority sync %s", company_id)    # company is expired after the rollback
        status, error = "error", f"{type(e).__name__}: {e}"[:500]
    rec = await db.get(PrioritySyncRun, run_id)
    rec.custname, rec.status, rec.error, rec.counts, rec.rows = custname, status, error, r.counts, r.rows[:3000]
    rec.finished_at = datetime.now(timezone.utc)
    state = await db.get(PrioritySyncCompany, company_id)
    if state is None and (not dry_run or (r.contacts is not None and not cached)):
        # a manual run neither turns the automatic sync on nor off (in «all companies» a company without a row is on)
        state = PrioritySyncCompany(company_id=company_id, enabled=opts["companies"] == "all")
        db.add(state)
    if state is not None and r.contacts is not None and status != "error" and not cached:
        from app.services.employee_links import clean_contact
        state.contacts, state.contacts_at = [clean_contact(c, custname) for c in r.contacts], datetime.now(timezone.utc)
    if not dry_run and state is not None:
        state.last_run_at, state.last_status, state.last_error = rec.finished_at, status, error
    await db.commit()
    return rec


class _Run:
    def __init__(self, db, company, port, opts, custname, dry_run, only, kinds, approve):
        self.db, self.company, self.port, self.opts, self.custname = db, company, port, opts, custname
        self.dry, self.only, self.kinds, self.approve = dry_run, ({str(x) for x in only} if only is not None else None), kinds, approve
        self.counts = {k: 0 for k in COUNTS}
        self.rows: list = []
        self.contacts: Optional[list] = None
        self.now = datetime.now(timezone.utc)

    def kind_ok(self, k: str) -> bool:
        return self.kinds is None or k in self.kinds

    def history(self, e: Employee, action: str, items: Optional[dict] = None, note: Optional[str] = None, source: str = "priority") -> None:
        """The employee's history (services/employee_history.py) — never in a dry run."""
        if self.dry:
            return
        from app.services import employee_history as hist
        hist.record(self.db, e, action, source, getattr(self, "user_name", None) or "מערכת",
                    hist.columns_changes(self.settings, items) if items else None, note)

    # -- the contacts --

    async def go(self, contacts):
        from app.services import employee_identity as ident
        from app.services import employee_links as links
        db, custname = self.db, self.custname
        if not custname:
            raise SyncError("לחברה לא הוגדר מספר לקוח ב-Priority — מלאו אותו בדף הבית (מידע כללי ← «מספר לקוח ב-Priority»)")
        try:
            from app.models.priority_sync import PriorityCustomer
            known = await db.get(PriorityCustomer, custname)        # our copy of the customers: no call when it is there
            if known is None and contacts is None and not await run_in_threadpool(self.port.customer, custname):
                raise SyncError(f"הלקוח {custname} לא נמצא ב-Priority — בדקו את המספר בדף הבית")
            if contacts is None:
                contacts = await run_in_threadpool(self.port.read, custname)
        except PriorityError as e:
            raise SyncError(f"Priority: {e}")
        self.contacts = contacts
        settings, added = ensure_fields(ef.normalize_settings(self.company.employee_settings), self.opts)
        if added and not self.dry:
            self.company.employee_settings = settings
            flag_modified(self.company, "employee_settings")
        if added:
            self.rows.append({"employee_id": None, "name": "שדות חדשים", "action": "fields", "push": {}, "pull": {}, "warnings": added})
        self.settings, self.fmap = settings, field_map(settings)
        self.cols = [c for c in self.fmap if self.opts["fields"][c]["direction"] != "off"]

        employees = (await db.execute(select(Employee).where(Employee.company_id == self.company.id).order_by(Employee.full_name))).scalars().all()
        self.ctx = await ident.context(db, self.company)
        for e in employees:
            e._ctx = self.ctx
        self.by_key = {((c.get("NAME") or "").strip(), (c.get("FIRM") or "").strip()): c for c in contacts}
        self.by_id = {contact_id(c): c for c in contacts if contact_id(c)}
        self.used: set = set()
        claims: dict = {}
        live = [e for e in employees if e.hidden_at is None and e.delete_due_at is None]
        for e in employees:                     # hidden / waiting ones keep their contacts: never imported back
            if e.priority_linked and (e.hidden_at is not None or e.delete_due_at is not None):
                c = self.linked_contact(e)
                if c is not None:
                    self.used.add(id(c))
        for e in live:
            if e.priority_linked:
                c = self.linked_contact(e)
                if c is not None and id(c) not in self.used:
                    self.used.add(id(c))
                    claims[e.id] = c
        self.open_pairs, self.rejected = await links.pairs(db, self.company.id)
        self.suggested_contacts: set = set()
        self.pre_ids = {contact_id(c) for c in contacts}
        self.created: list = []
        work = [e for e in live if self.only is None or str(e.id) in self.only]
        missing = []
        for e in work:
            row = {"employee_id": str(e.id), "name": e.full_name, "match": "", "push": {}, "pull": {}, "warnings": [],
                   "source": e.source or "manual"}
            if e.priority_linked:
                c = claims.get(e.id)
                if c is None:
                    missing.append((e, row))
                    continue
                row["match"] = "key"
                await self.linked(e, c, row)
            elif str(e.id) in self.approve:
                await self.create(e, row)
            else:
                waits = [x for x in ident.outbox(e) if x["kind"] in ("new", "approved") and not x.get("blocked")]
                if not waits:
                    continue
                row["action"] = "awaiting"
                self.counts["awaiting"] += 1
            self.rows.append(row)
        for e, row in missing:
            await self.missing(e, row)
            self.rows.append(row)
        if self.only is None:
            await self.contact_loop([e for e in live if not e.priority_linked])
        await self.read_back()
        if not self.dry and (self.counts["pushed"] or self.counts["created_priority"]):
            await run_in_threadpool(self.port.done)

    def linked_contact(self, e: Employee) -> Optional[dict]:
        pk = e.priority_key or {}
        if pk.get("custname") and pk["custname"] != self.custname:
            return None
        c = self.by_key.get((pk.get("NAME"), pk.get("FIRM")))
        if c is None:
            pid = pk.get("id") or ((e.priority_fields or {}).get(SNAP) or {}).get("PHONE")
            c = self.by_id.get(str(pid)) if pid else None
        return c

    async def suggest(self, e: Employee, c: dict, how: str) -> None:
        from app.services import employee_links as links
        self.suggested_contacts.add(id(c))
        if getattr(self, "record_suggestions", not self.dry):
            await links.suggest(self.db, self.company.id, e, how, contact=c, custname=self.custname, known=(self.open_pairs, self.rejected))
        self.counts["suggested"] += 1

    def candidates(self, e: Employee) -> tuple[list, str]:
        from app.services import employee_links as links
        from app.services import employee_match as em
        pool = [(c, em.of_contact(c)) for c in self.contacts
                if id(c) not in self.used and id(c) not in self.suggested_contacts and (c.get("NAME") or "").strip()
                and (str(e.id), links.contact_ident(c)) not in self.rejected]
        return em.find(em.of_employee(e, self.settings), pool)

    # -- a linked employee: Priority's values, the contradictions, and (push) what the portal sends --

    async def linked(self, e: Employee, c: dict, row: dict) -> None:
        from app.services import employee_identity as ident
        opts, dry = self.opts, self.dry
        key = {"NAME": (c.get("NAME") or "").strip(), "FIRM": (c.get("FIRM") or "").strip()}
        addr = {"NAME": str(c.get("NAME") or ""), "FIRM": str(c.get("FIRM") or "")}     # exactly as Priority has it
        snap = dict((e.priority_fields or {}).get(SNAP) or {})
        props = prop.active(e)
        pull, new_snap, dropped, conflicts = {}, {}, set(), {}
        for col in self.cols:
            f = self.fmap[col]
            q_raw = c.get(col)
            p, q, s = canon(col, portal_raw(e, f)), canon(col, q_raw), snap.get(col)
            pr = props.get(col)
            if pr is not None and canon(col, to_priority(col, pr["new"]) if col == VIP_COLUMN else pr["new"]) == q:
                dropped.add(col)                    # Priority already has the proposed value
            if not pulls(opts, col):
                new_snap[col] = s if s is not None else q
                continue
            if p == q:
                new_snap[col] = q
                if col == "NAME" and not dry and portal_raw(e, f) and portal_raw(e, f) != portal_name(c):
                    set_portal(e, f, portal_name(c))      # «last first» copied from Priority before 2026-10-20 → «first last»
                continue
            pushable = pushes(opts, col) and COLUMNS[col][3]
            if pr is None and s is None and p != "" and pushable:
                # never compared (a link from before 2026-10-19, a new column): both sides have a value — a person chooses
                conflicts[col] = ("new", portal_raw(e, f), {"priority": to_portal(col, q_raw), "why":
                                  f"בפורטל «{ef.plain_text(portal_raw(e, f))}», ב-Priority «{ef.plain_text(to_portal(col, q_raw)) or 'ריק'}» — "
                                  "הערכים שונים. בחרו איזה להשאיר; ערך הפורטל יישלח ל-Priority בלחיצה על «שליחה ל-Priority»."})
            elif col == "NAME" and pr is None and s is not None and p == s and pushable and await self.name_not_kept(e, p):
                # a name the portal «sent» before 2026-11-23 that Priority never kept (it was PATCHed into the subform's key):
                # never take Priority's back silently — a person chooses, and the portal's goes again (through PHONEBOOK)
                conflicts[col] = ("new", portal_raw(e, f), {"priority": contact_value(col, c), "why":
                                  f"השם «{ef.plain_text(portal_raw(e, f))}» נשלח בעבר ל-Priority, אבל Priority לא שמרה אותו "
                                  f"(ב-Priority: «{contact_value(col, c) or 'ריק'}»). בחרו איזה להשאיר; שם הפורטל יישלח שוב "
                                  "בלחיצה על «שליחה ל-Priority»."})
            elif pr is not None and col not in dropped and not pr.get("conflict") and s is not None and q != s:
                conflicts[col] = ("mark", None, {"priority": to_portal(col, q_raw), "why":
                                  f"ב-Priority הערך שונה ל-«{ef.plain_text(to_portal(col, q_raw)) or 'ריק'}» בזמן שהשינוי בפורטל "
                                  f"(«{ef.plain_text(pr['new'])}») חיכה לשליחה. בחרו איזה להשאיר."})
            pull[col] = (portal_raw(e, f), contact_value(col, c))
            new_snap[col] = q
        # the status: the portal's unsent change waits; otherwise Priority's
        ps, qs = ("Y" if e.terminated_date else ""), ("Y" if (c.get(STATUS) or "") == "Y" else "")
        s_st = snap.get(STATUS)
        sd = None
        status_waits = False
        if ps != qs:
            if s_st is not None and ps != s_st and qs == s_st:
                status_waits = True
            else:
                sd = "pull"
                row["status"] = "left" if qs else "back"
        new_snap[STATUS] = s_st if status_waits else qs
        # the site password: the portal's unsent one waits; otherwise Priority's comes
        ppw, mine = (c.get(PASSWORD) or "").strip(), sp.decrypt(e.site_password_enc)
        pw_pull = ppw if (ppw and ppw != mine and not (e.site_password_dirty and mine)) else None
        if pw_pull:
            row["password"] = "from_priority"
        if status_waits or (e.site_password_dirty and mine and mine != ppw) or props:
            self.counts["kept"] += 1

        # push: exactly what the outbox lets go
        send: dict = {}
        if str(e.id) in self.approve:
            blocked_cols = set(conflicts) | {col for col, p in props.items() if p.get("conflict") or p.get("refused")}
            if self.kind_ok("fields"):
                for col, pr in props.items():
                    if col in dropped or col in blocked_cols:
                        continue
                    if not (col in COLUMNS and pushes(opts, col) and COLUMNS[col][3]):
                        row["warnings"].append(f"«{COLUMNS.get(col, (col,))[0]}» לא נשלח — העמודה מוגדרת «רק מ-Priority» בהגדרות")
                        continue
                    send[col] = to_priority(col, pr["new"])
                waiting = sorted(c2 for c2 in blocked_cols if c2 in props or conflicts.get(c2, ("",))[0] == "new")
                if waiting:
                    row["warnings"].append("לא נשלח עד שתבחרו ערך (סתירה): " + ", ".join(COLUMNS[c2][0] for c2 in waiting if c2 in COLUMNS))
            if status_waits and self.kind_ok("status"):
                if opts["status_sync"]:
                    send[STATUS] = ps
                else:
                    row["warnings"].append("הסטטוס לא נשלח — סנכרון הסטטוס כבוי בהגדרות")
            if self.kind_ok("password"):
                if e.site_password_dirty and mine and mine != ppw:
                    send[PASSWORD] = mine[:PASSWORD_MAX]
                    row["password"] = "update"
                elif not mine and not ppw and opts["site"]["password_auto"] and self.kinds is None:
                    send[PASSWORD] = sp.generate(opts["site"]["password"])          # no password yet: one is made (owner)
                    row["password"] = "set"
            if ident.approved(e) and opts["site"]["contact_flag"] and (c.get(SITE_CONTACT) or "") != "Y" and self.kinds is None:
                send[SITE_CONTACT] = "Y"
        row["push"] = {k: [c.get(k) or "", v] for k, v in send.items() if k != PASSWORD}
        row["pull"] = {k: [v[0], v[1]] for k, v in pull.items()}
        if conflicts:
            row["conflicts"] = {col: x[2] for col, x in conflicts.items()}
            self.counts["conflicts"] += 1
        row["action"] = "update" if (send or pull or sd) else "unchanged"
        self.counts["pulled"] += bool(pull) or sd == "pull"
        self.counts["status"] += bool(sd) or STATUS in send
        if dry:
            self.counts["pushed"] += bool(send)
            return
        # write the portal side
        for col, (kind_, value, info) in conflicts.items():
            if kind_ == "new":
                prop.propose(e, col, value, e.source or "manual", conflict=info)
            else:
                prop.mark(e, col, "conflict", info)
        if dropped:
            prop.drop(e, dropped)
        for col, (_old, new) in pull.items():
            set_portal(e, self.fmap[col], new)
        if sd == "pull":
            e.terminated_date = self.now if qs else None
        if pull or sd == "pull":
            self.history(e, "pull", {**pull, **({STATUS: ("Y" if ps else "", qs)} if sd == "pull" else {})},
                         "התקבל מ-Priority")
        for col, (_k, _v, info) in conflicts.items():
            self.history(e, "conflict", note=f"{COLUMNS[col][0]}: {info['why']}")
        if pw_pull:
            e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(pw_pull), self.now, False
        if send:
            try:
                answer, left, lost, kept_name = await self.send_contact(addr, send, row)
            except PriorityError as err:
                row["action"], row["error"] = "error", str(err)[:300]
                self.counts["errors"] += 1
                _error(e, str(err))
                self.history(e, "error", note=f"Priority סירבה: {str(err)[:300]}", source="system")
            else:
                skipped = [COLUMNS[k][0] for k in (*left, *lost) if k in COLUMNS]
                self.history(e, "push", {k: (c.get(k) if k != PASSWORD else "", v) for k, v in send.items()},
                             "נשלח ל-Priority" + (f" · לא נשמר: {', '.join(skipped)}" if skipped else ""), source="manual")
                for col, v in send.items():
                    if col in COLUMNS:
                        if col in self.fmap:
                            set_portal(e, self.fmap[col], to_portal(col, v))
                        new_snap[col] = canon(col, v)
                prop.drop(e, {col for col in send if col in COLUMNS})
                for col, text in left.items():
                    prop.mark(e, col, "refused", text)      # waits, marked, with Priority's answer (a name too, since 2026-11-23)
                for col, kept in lost.items():
                    new_snap[col] = canon(col, kept)
                    prop.mark(e, col, "refused", f"Priority החזירה «{ef.plain_text(contact_value(col, answer)) or 'ריק'}» — "
                                                 "הערך לא נשמר שם")
                if STATUS in send:
                    new_snap[STATUS] = send[STATUS]
                if PASSWORD in send:
                    e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(send[PASSWORD]), self.now, False
                if kept_name is not None:                     # the key follows the name exactly as Priority kept it
                    key = {"NAME": kept_name.strip(), "FIRM": key["FIRM"]}
                    addr = {"NAME": kept_name, "FIRM": addr["FIRM"]}
                self.counts["pushed"] += 1
                if str(e.id) in self.approve:
                    e.m365_pending = None
                _error(e, None)
        e.priority_key = {"custname": self.custname, **key, **({"addr": addr} if addr != key else {}),
                          **({"id": contact_id(c)} if contact_id(c) else {})}
        e.priority_fields = {**(e.priority_fields or {}), SNAP: new_snap}
        e.priority_fields.pop("_kept", None)
        flag_modified(e, "priority_fields")
        e.priority_synced_at = self.now
        if pull and "NAME" not in pull:            # Priority's NAME stays; else «שם פרטי» + «שם משפחה» when both are there
            vals = {k: getattr(e, k) for k in ef.BUILTIN_KEYS} | dict(e.extra_data or {})
            e.full_name = ef.display_name(self.settings, vals) or e.full_name

    async def send_contact(self, addr: dict, send: dict, row: dict):
        """Writes a linked contact and checks what Priority kept (owner's bug 2026-11-23: a new name was reported sent and
        Priority still had the old one). The columns go in one PATCH of the subform; NAME is that subform's key and is
        answered «200» without a change there, so a new name goes alone through PHONEBOOK (`Port.rename`). Priority answers
        both with the record as kept: a column it answers with another value is «lost» — taken out of `send`, reported.
        Returns (answer, left = refused {col: text}, lost = {col: Priority's value}, the name Priority has now or None).
        Raises PriorityError when nothing was written."""
        name = send.pop("NAME", None)
        answer, left = {}, {}
        if send:
            got, left = await write(lambda f: self.port.update(self.custname, addr, f), send, row)
            answer = {k: v for k, v in (got or {}).items() if k != "NAME"}       # the subform answers the old name
        kept_name = None
        if name is not None:
            try:
                renamed = await run_in_threadpool(self.port.rename, self.custname, addr, name) or {}
            except PriorityError as err:
                if not send:
                    raise
                left["NAME"] = str(err)[:200]
                row["warnings"].append(f"השם לא עודכן ב-Priority — {str(err)[:120]}")
            else:
                send["NAME"] = name
                if renamed.get("NAME") is not None:
                    answer["NAME"] = renamed["NAME"]
                kept_name = str(answer.get("NAME", name))
        lost = {col: answer[col] for col in list(send)
                if col in COLUMNS and col in answer and canon(col, answer[col]) != canon(col, send[col])}
        for col in lost:
            v = send.pop(col)
            row["warnings"].append(f"«{COLUMNS[col][0]}» לא נשמר ב-Priority: נשלח «{ef.plain_text(v)}», "
                                   f"Priority השאירה «{ef.plain_text(contact_value(col, answer)) or 'ריק'}»")
        return answer, left, lost, kept_name

    async def name_not_kept(self, e: Employee, name: str) -> bool:
        """Before 2026-11-23 a new name was PATCHed into the subform's key: Priority answered «200», kept the old name, and
        the portal recorded it as sent. True when the employee's last NAME entry in the history is such a push of `name`
        (canon) — then Priority's other name is a contradiction for a person, not a change to take silently."""
        from app.models.employee import EmployeeHistory
        rows = (await self.db.execute(
            select(EmployeeHistory.action, EmployeeHistory.changes)
            .where(EmployeeHistory.employee_id == e.id, EmployeeHistory.action.in_(("push", "pull")),
                   EmployeeHistory.changes.contains([{"field": "NAME"}]))
            .order_by(EmployeeHistory.id.desc()).limit(1))).first()
        if not rows or rows[0] != "push":
            return False
        new = next((x.get("new") for x in rows[1] or [] if x.get("field") == "NAME"), None)
        return new is not None and canon("NAME", new) == name

    # -- a person without a contact, sent by a person --

    async def create(self, e: Employee, row: dict) -> None:
        from app.services import employee_identity as ident
        from app.services import employee_match as em
        opts = self.opts
        item = next((x for x in ident.outbox(e) if x["kind"] in ("new", "approved")), None)
        if item is None and self.dry and (ident.pending_new(e) or ident.stuck_imported(e)):
            item = ident.new_item(e, "approved")[0]           # the tab's plan: what approving this person would do
        if item is None or not self.kind_ok(item["kind"]):
            row["action"] = "none"
            return
        if item.get("blocked"):
            row["action"] = "skipped"
            row["warnings"].append(item["blocked"])
            self.counts["skipped"] += 1
            return
        hits, how = self.candidates(e)
        if hits:
            for c in hits[:3]:
                await self.suggest(e, c, how)
            row["action"] = "skipped"
            row["warnings"].append(f"נמצא ב-Priority איש קשר דומה («{(hits[0].get('NAME') or '').strip()}», לפי {em.HOW[how]}) — "
                                   "פתחו את «הצעות קישור», השוו ואשרו או דחו; אחר כך שלחו שוב")
            self.counts["skipped"] += 1
            return
        fields = {}
        for col in self.cols:
            if pushes(opts, col) and COLUMNS[col][3]:
                v = to_priority(col, portal_raw(e, self.fmap[col]))
                if v not in (None, ""):
                    fields[col] = v
        if not fields.get("NAME"):
            row["action"] = "skipped"
            row["warnings"].append("אין שם — לא נוצר איש קשר")
            self.counts["skipped"] += 1
            return
        if opts["site"]["contact_flag"]:
            fields[SITE_CONTACT] = "Y"
        mine = sp.decrypt(e.site_password_enc)
        pw = mine or (sp.generate(opts["site"]["password"]) if opts["site"]["password_auto"] else None)
        row["action"] = "create_priority"
        row["push"] = {k: ["", v] for k, v in fields.items()}
        if pw:
            fields[PASSWORD] = pw[:PASSWORD_MAX]                 # never in the row (the row only says it is set)
            row["password"] = "set"
        self.counts["created_priority"] += 1
        if self.dry:
            return
        try:
            answer, left = await write(lambda f: self.port.create(self.custname, f), fields, row)
        except PriorityError as err:
            self.counts["created_priority"] -= 1
            row["action"], row["error"] = "error", str(err)[:300]
            self.counts["errors"] += 1
            _error(e, str(err))
            self.history(e, "error", note=f"יצירת איש קשר ב-Priority נכשלה: {str(err)[:300]}", source="system")
            return
        self.history(e, "create_contact", {k: ("", v) for k, v in fields.items() if k not in left},
                     f"נוצר איש קשר ב-Priority ({self.custname})", source="manual")
        if pw:
            e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(pw), self.now, False
        e.m365_pending = None
        _error(e, None)
        for col, text in left.items():                    # what Priority refused waits, marked, until it is changed
            prop.propose(e, col, portal_raw(e, self.fmap[col]), e.source or "manual")
            prop.mark(e, col, "refused", text)
        sent = {k: v for k, v in fields.items() if k != PASSWORD}
        answer = answer or {}
        if answer.get("NAME"):                              # Priority answers with the new contact: its key, no read-back
            self.link_new(e, answer, sent)
        else:
            self.created.append((e, sent))

    def link_new(self, e: Employee, contact: dict, sent: dict) -> None:
        e.priority_key = key_of(self.custname, contact)
        e.priority_fields = {**(e.priority_fields or {}), SNAP: {**{col: canon(col, contact.get(col, sent.get(col))) for col in self.cols},
                                                                 STATUS: ""}}
        flag_modified(e, "priority_fields")
        e.priority_synced_at = self.now

    async def read_back(self) -> None:
        """The keys of new contacts Priority did not answer with: one read; the contact that is new since the run started
        (its number was not there) with the same name — never a namesake that existed before."""
        if not self.created or self.dry:
            return
        try:
            fresh = await run_in_threadpool(self.port.read, self.custname)
        except PriorityError:
            return
        new = [x for x in fresh if contact_id(x) and contact_id(x) not in self.pre_ids] or \
              [x for x in fresh if not contact_id(x)]
        for e, sent in self.created:
            name, mail = str(sent.get("NAME") or "").strip(), str(sent.get("EMAIL") or "").strip().lower()
            hits = [x for x in new if (x.get("NAME") or "").strip() == name]
            if mail and len(hits) > 1:
                hits = [x for x in hits if (x.get("EMAIL") or "").strip().lower() == mail]
            if len(hits) == 1:
                self.link_new(e, hits[0], sent)
                new.remove(hits[0])

    # -- a linked contact Priority no longer has under its key / number --

    async def missing(self, e: Employee, row: dict) -> None:
        from app.services import employee_match as em
        hits, how = self.candidates(e)
        if hits:
            for c in hits[:3]:
                await self.suggest(e, c, how)
            row["action"] = "suggested"
            row["warnings"].append(f"איש הקשר המקושר לא נמצא ב-Priority — נמצא איש קשר דומה («{(hits[0].get('NAME') or '').strip()}», "
                                   f"לפי {em.HOW[how]}), אולי שונה שמו. אשרו את «הצעת הקישור» כדי לקשר מחדש")
            return
        row["action"] = "missing"
        self.counts["missing"] += 1
        if str(e.id) in self.approve:
            row["warnings"].append("איש הקשר לא נמצא ב-Priority — לא נשלח דבר")
            self.counts["skipped"] += 1
            return
        if self.only is not None:
            return
        pm = self.opts["priority_missing"]
        if pm == "terminate" and e.terminated_date is None:
            row["warnings"].append("איש הקשר נמחק ב-Priority — העובד סומן כלא פעיל")
            if not self.dry:
                e.terminated_date = self.now
            self.history(e, "status", note="איש הקשר נמחק ב-Priority — סומן כלא פעיל והקישור בוטל")
        elif pm == "unlink":
            self.history(e, "link", note="איש הקשר נמחק ב-Priority — הקישור בוטל")
        if pm == "unlink":
            row["warnings"].append("איש הקשר נמחק ב-Priority — הקישור בוטל")
        if not self.dry and pm in ("terminate", "unlink"):
            e.priority_key = None
            e.priority_fields = {k: v for k, v in (e.priority_fields or {}).items() if k != SNAP}

    # -- contacts nobody has: a suggestion when they look like an employee, else a new employee --

    async def contact_loop(self, pool_rows: list) -> None:
        from app.services import employee_links as links
        from app.services import employee_match as em
        pool = [(e, em.of_employee(e, self.settings)) for e in pool_rows]
        waiting = {b for _a, b in self.open_pairs}
        opts = self.opts
        for c in self.contacts:
            name = portal_name(c)
            if id(c) in self.used or id(c) in self.suggested_contacts or not name:
                continue
            ident_ = links.contact_ident(c)
            hits, how = em.find(em.of_contact(c), [(e, k) for e, k in pool if (str(e.id), ident_) not in self.rejected])
            if hits:
                for e in hits[:3]:
                    await self.suggest(e, c, how)
                self.rows.append({"employee_id": str(hits[0].id), "name": name, "match": how, "action": "suggested", "push": {}, "pull": {},
                                  "warnings": [f"דומה לעובד «{hits[0].full_name}» (לפי {em.HOW[how]}) — ממתין להחלטה ב«הצעות קישור»"]})
                continue
            if ident_ in waiting or not opts["create_on_portal"]:
                continue
            inactive = (c.get(STATUS) or "") == "Y"
            if inactive and not opts["import_inactive"]:
                continue
            self.rows.append({"employee_id": None, "name": name, "match": "", "action": "create_portal", "push": {},
                              "pull": {col: ["", contact_value(col, c)] for col in self.cols if pulls(opts, col) and canon(col, c.get(col))},
                              "warnings": ["לא פעיל ב-Priority — נוסף כלא פעיל"] if inactive else []})
            self.counts["created_portal"] += 1
            if not self.dry:
                new_from_contact(self.db, self.company, self.settings, opts, c, self.custname)
