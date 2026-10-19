"""
One sync run of a company: its employees ↔ the contacts of its Priority customer (custname from «דף הבית»).

1. The fields: every Priority column (columns.COLUMNS, not «off») is an employee field — a built-in one (NAME → full_name,
   EMAIL, CELLPHONE, PHONENUM, POSITIONDES) or an own field linked by `priority` (an existing own field with the same
   label is linked instead of adding a twin). Labels come from the settings; renaming a field later keeps the link.
2. Matching an employee to a contact: the stored key (NAME, FIRM), then the e-mail, a phone, the exact name.
3. Every column of a pair is compared with the value both sides had after the last run (employee.priority_fields["_sync"]):
   only the portal changed → pushed, only Priority changed → pulled, both → the `conflict` setting; the column's direction
   (both / from_priority / to_priority / off) and the sync's direction limit it. The status: «לא פעיל» ↔ INACTIVE='Y'.
4. An employee without a contact → a new contact (create_in_priority) — only by «עדכון ב-Priority» on «עובדים» (approve; 2026-10-17); a contact without an employee → a new employee
   (create_on_portal; inactive contacts only with import_inactive); a linked contact gone from Priority → `priority_missing`.
Employees waiting for deletion are left out (services/priority_sync/deletions.py). A dry run (check) changes nothing.
Microsoft 365 (2026-10-08): what M365 brought waits for an approval (employee.m365_pending) — a new M365 employee is not created
in Priority, a column M365 changed is not pushed, nor a status — until `approve` (services/priority_sync/approval.py) lets them
go; and Priority never overwrites on the portal a value M365 owns for an M365 employee (no ping-pong).
`only`: the run handles these employees alone (an approval, the nightly deactivation of leavers).

`mode` (owner 2026-10-18): «pull» — FROM Priority only, nothing is written to Priority (the schedule, «סנכרן עכשיו מ-Priority»
and «בדיקה» on «עובדים»). Everything that goes TO Priority goes only by a person's «סנכרון ... ל-Priority» on «עובדים» (the
approve run, mode «both» with `approve`). With `overwrite` (the buttons) Priority's values replace what the portal has and
did not send — a waiting change, a password made on the portal, a status changed on the portal — and every such loss is
listed in the row (`lost`) so «בדיקה» warns first; without it (the schedule) unsent portal changes are kept.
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
from app.services.employee_identity import pending_new
from app.services.priority_sync.columns import COLUMNS, PASSWORD, SITE_CONTACT, SITE_FLAGS, STATUS
from app.services.priority_sync.port import Port, SyncError, key_of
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


def decide(p: str, q: str, s: Optional[str], can_push: bool, can_pull: bool, conflict: str) -> Optional[str]:
    """push | pull | None for one column of a linked pair (portal p, Priority q, both after the last run s)."""
    if p == q or not (can_push or can_pull):
        return None
    if not can_pull:
        return "push"
    if not can_push:
        return "pull"
    if s is None:                      # never synced: fill an empty side, else the conflict rule
        if p == "":
            return "pull"
        if q == "":
            return "push"
    elif p != s and q == s:
        return "push"
    elif q != s and p == s:
        return "pull"
    return "push" if conflict == "portal" else "pull"


# ---------- a run ----------

def _match(employees, contacts):
    by_key = {((c.get("NAME") or "").strip(), (c.get("FIRM") or "").strip()): c for c in contacts}
    by_email, by_phone, by_name = {}, {}, {}
    for c in contacts:
        if c.get("EMAIL"):
            by_email.setdefault(c["EMAIL"].strip().lower(), c)
        for f in ("CELLPHONE", "PHONENUM", "OFFICEPHONE"):
            for k in phone_keys(c.get(f)):
                by_phone.setdefault(k, c)
        by_name.setdefault((c.get("NAME") or "").strip(), c)
    used, pairs = set(), []
    for e in employees:
        pk = e.priority_key or {}
        cands = []
        if (pk.get("NAME"), pk.get("FIRM")) in by_key:
            cands.append((by_key[(pk["NAME"], pk["FIRM"])], "key"))
        if e.email and e.email.strip().lower() in by_email:
            cands.append((by_email[e.email.strip().lower()], "email"))
        for k in phone_keys(e.mobile_phone) | phone_keys(e.work_phone):
            if k in by_phone:
                cands.append((by_phone[k], "phone"))
                break
        if (e.full_name or "").strip() in by_name:
            cands.append((by_name[(e.full_name or "").strip()], "name"))
        hit = next(((c, how) for c, how in cands if id(c) not in used), (None, ""))
        if hit[0] is not None:
            used.add(id(hit[0]))
        pairs.append((e, hit[0], hit[1]))
    return pairs, used


async def run(db: AsyncSession, company: Company, port: Port, opts: dict, trigger: str, user_name: str,
              dry_run: bool = False, contacts: Optional[list] = None, only: Optional[set] = None,
              approve: Optional[set] = None, mode: str = "both", overwrite: bool = False) -> PrioritySyncRun:
    """`contacts`: read beforehand for many companies at once (Port.read_many — fewer paid calls).
    `only`: employee ids this run handles (nothing else: no new employees from Priority, no other rows).
    `approve`: employee ids whose M365 changes are approved — they go now (and m365_pending is cleared)."""
    approve = {str(x) for x in (approve or ())}
    pull_only = mode == "pull"
    if pull_only:
        approve = set()                      # a pull never approves (nothing goes to Priority)
    company_id, custname = company.id, ph.custname_of(company.portfolio_data)   # read before a rollback expires them
    rec = PrioritySyncRun(company_id=company_id, trigger=trigger, dry_run=dry_run, user_name=user_name, status="running")
    db.add(rec)
    await db.commit()
    run_id = rec.id
    rows, counts = [], {k: 0 for k in ("pushed", "pulled", "created_priority", "created_portal", "linked", "status", "missing", "errors", "lost", "kept")}
    try:
        if not custname:
            raise SyncError("לחברה לא הוגדר מספר לקוח ב-Priority — מלאו אותו בדף הבית (מידע כללי ← «מספר לקוח ב-Priority»)")
        try:
            from app.models.priority_sync import PriorityCustomer
            known = await db.get(PriorityCustomer, custname)        # our copy of the customers: no call when it is there
            if known is None and contacts is None and not await run_in_threadpool(port.customer, custname):
                raise SyncError(f"הלקוח {custname} לא נמצא ב-Priority — בדקו את המספר בדף הבית")
            if contacts is None:
                contacts = await run_in_threadpool(port.read, custname)
        except PriorityError as e:
            raise SyncError(f"Priority: {e}")

        settings, added = ensure_fields(ef.normalize_settings(company.employee_settings), opts)
        if added and not dry_run:
            company.employee_settings = settings
            flag_modified(company, "employee_settings")
        fmap = field_map(settings)
        cols = [c for c in fmap if opts["fields"][c]["direction"] != "off"]
        employees = (await db.execute(select(Employee).where(Employee.company_id == company.id).order_by(Employee.full_name))).scalars().all()
        waiting = [e for e in employees if e.delete_due_at is not None]
        active = [e for e in employees if e.delete_due_at is None]
        if only is not None:
            keep = {str(x) for x in only}
            active = [e for e in active if str(e.id) in keep]
        pairs, used = _match(active, contacts)
        for e in waiting:                      # their contacts are not imported back while they wait
            pk = e.priority_key or {}
            for c in contacts:
                if ((c.get("NAME") or "").strip(), (c.get("FIRM") or "").strip()) == (pk.get("NAME"), pk.get("FIRM")):
                    used.add(id(c))
        status_push = opts["status_sync"] and opts["direction"] in ("both", "to_priority")
        status_pull = opts["status_sync"] and opts["direction"] in ("both", "from_priority")
        now = datetime.now(timezone.utc)
        created = []

        for e, c, how in pairs:
            row = {"employee_id": str(e.id), "name": e.full_name, "match": how, "push": {}, "pull": {}, "warnings": [],
                   "source": e.source or "manual"}
            snap = dict((e.priority_fields or {}).get(SNAP) or {})
            pend = None if str(e.id) in approve else (e.m365_pending or None)
            held = set(pend.get("fields") or []) if pend else set()
            if pend:
                row["pending"] = True
            if c is None:
                pk = e.priority_key or {}
                if pk.get("custname") == custname and pk.get("NAME"):
                    row["action"] = "missing"
                    counts["missing"] += 1
                    if opts["priority_missing"] == "terminate" and e.terminated_date is None:
                        row["warnings"].append("איש הקשר נמחק ב-Priority — העובד סומן כלא פעיל")
                        if not dry_run:
                            e.terminated_date = now
                    elif opts["priority_missing"] == "unlink":
                        row["warnings"].append("איש הקשר נמחק ב-Priority — הקישור בוטל")
                    if not dry_run and opts["priority_missing"] in ("terminate", "unlink"):
                        e.priority_key = None
                        e.priority_fields = {k: v for k, v in (e.priority_fields or {}).items() if k != SNAP}
                elif pend and (pend.get("new") or pend.get("approved")):
                    # from M365 / AD: Priority gets it only by «עדכון ב-Priority» on «עובדים» (approved = on the list, not sent)
                    row["action"] = "awaiting"
                    counts["awaiting"] = counts.get("awaiting", 0) + 1
                elif (e.terminated_date is None and str(e.id) not in approve and opts["create_in_priority"]
                      and opts["direction"] in ("both", "to_priority")):
                    # typed / Excel without a contact (owner 2026-10-17): nothing goes by itself — a new contact is created
                    # only by «עדכון ב-Priority» on «עובדים» (approve), like the approved people from M365 / AD
                    row["action"] = "awaiting"
                    counts["awaiting"] = counts.get("awaiting", 0) + 1
                elif not pull_only and e.terminated_date is None and str(e.id) in approve and opts["direction"] in ("both", "to_priority") and (
                        opts["create_in_priority"] or (e.source or "") in ("m365", "ad")):
                    fields = {}
                    for col in cols:
                        if pushes(opts, col) and COLUMNS[col][3]:
                            v = to_priority(col, portal_raw(e, fmap[col]))
                            if v not in (None, ""):
                                fields[col] = v
                    # the customer site (owner 2026-10-13): a new contact gets «איש קשר לאתר שירות» and a password
                    new_pw = None
                    if fields.get("NAME"):
                        if opts["site"]["contact_flag"]:
                            fields[SITE_CONTACT] = "Y"
                        new_pw = sp.decrypt(e.site_password_enc) or (sp.generate(opts["site"]["password"]) if opts["site"]["password_auto"] else None)
                    if not fields.get("NAME"):
                        row["action"] = "skipped"
                        row["warnings"].append("אין שם — לא נוצר איש קשר")
                        counts["skipped"] = counts.get("skipped", 0) + 1
                    else:
                        row["action"] = "create_priority"
                        row["push"] = {k: ["", v] for k, v in fields.items()}
                        if new_pw:
                            fields[PASSWORD] = new_pw             # never in the row (the row only says it is set)
                            row["password"] = "set"
                        if not dry_run:
                            try:
                                answer = await run_in_threadpool(port.create, custname, fields) or {}
                                if new_pw:
                                    e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(new_pw), now, False
                                if str(e.id) in approve:
                                    e.m365_pending = None
                                if answer.get("NAME"):          # Priority answers with the new contact: its key, no read-back
                                    e.priority_key = key_of(custname, answer)
                                    e.priority_fields = {**(e.priority_fields or {}), SNAP: {**{col: canon(col, answer.get(col, fields.get(col))) for col in cols}, STATUS: ""}}
                                    e.priority_synced_at = now
                                else:
                                    created.append((e, fields))
                                counts["created_priority"] += 1
                            except PriorityError as err:
                                row["action"], row["error"] = "error", str(err)[:300]
                                counts["errors"] += 1
                        else:
                            counts["created_priority"] += 1
                elif str(e.id) in approve:
                    # a person asked to send it and nothing could be done — say why (owner 2026-10-19: «15 synced»
                    # was shown while nothing reached Priority and the button stayed lit)
                    row["action"] = "skipped"
                    row["warnings"].append(
                        "לא פעיל — לא נוצר איש קשר" if e.terminated_date is not None
                        else "ההגדרות מאפשרות רק סנכרון מ-Priority (כיוון)" if opts["direction"] not in ("both", "to_priority")
                        else "יצירת אנשי קשר חדשים ב-Priority כבויה בהגדרות הסנכרון («עובד בלי איש קשר → איש קשר חדש»)")
                    counts["skipped"] = counts.get("skipped", 0) + 1
                else:
                    row["action"] = "none"
                rows.append(row)
                continue

            key = {"NAME": (c.get("NAME") or "").strip(), "FIRM": (c.get("FIRM") or "").strip()}
            addr = {"NAME": str(c.get("NAME") or ""), "FIRM": str(c.get("FIRM") or "")}     # exactly as Priority has it
            push, pull, new_snap = {}, {}, {}
            kept, new_kept = dict((e.priority_fields or {}).get("_kept") or {}), {}
            # the changes waiting for «עדכון ב-Priority» (services/employee_proposals.py) count only when approved
            approved = str(e.id) in approve
            props = prop.active(e) if approved else {}

            def raw(col, f):
                return props[col]["new"] if col in props else portal_raw(e, f)
            lost, kept_local = [], []
            if pull_only:
                waiting_props = prop.active(e)
                if overwrite and waiting_props:
                    lost += [f"{COLUMNS[c][0] if c in COLUMNS else c}: שינוי שלא נשלח" for c in waiting_props]
                    if not dry_run:
                        prop.drop(e)
            for col in cols:
                if pull_only:
                    f = fmap[col]
                    p, q = canon(col, portal_raw(e, f)), canon(col, c.get(col))
                    hold = bool(pend) and (pend.get("new") or col in held)
                    if p == q:
                        new_snap[col] = p
                        if col in (e.proposed or {}) and canon(col, e.proposed[col].get("new")) == q and not dry_run:
                            prop.drop(e, {col})
                        continue
                    if not pulls(opts, col) or (hold and p != ""):
                        new_snap[col] = snap.get(col, p)
                        continue
                    local = col in snap and p != snap[col] and q == snap[col]       # changed on the portal, not sent
                    if local and not overwrite:
                        kept_local.append(COLUMNS[col][0])
                        new_snap[col] = snap[col]
                        continue
                    if snap.get(col) is None and p != "" and not overwrite:
                        # never compared yet (a new link, an imported person): the portal's value is not lost — it waits as
                        # a change for «סנכרון ... ל-Priority», the field shows Priority's value
                        if not dry_run and pushes(opts, col) and COLUMNS[col][3]:
                            prop.propose(e, col, portal_raw(e, f), e.source or "manual")
                    elif local or (snap.get(col) is None and p != ""):
                        lost.append(f"{COLUMNS[col][0]}: «{portal_raw(e, f) or ''}» → «{to_portal(col, c.get(col)) or ''}»")
                    pull[col] = (portal_raw(e, f), to_portal(col, c.get(col)))
                    new_snap[col] = q
                    continue
                f = fmap[col]
                p, q = canon(col, raw(col, f)), canon(col, c.get(col))
                if not approved and col in (e.proposed or {}) and canon(col, e.proposed[col].get("new")) == q and not dry_run:
                    prop.drop(e, {col})                  # Priority already has the proposed value
                hold = bool(pend) and (pend.get("new") or col in held)          # waits for the M365 approval
                # a person still waiting for the approval keeps what M365 / AD brought (Priority fills only its empty fields)
                d = decide(p, q, snap.get(col), pushes(opts, col) and COLUMNS[col][3] and not hold, pulls(opts, col) and not (hold and p != ""),
                           opts["conflict"])
                if hold and d is None and p != q:
                    row["warnings"].append(f"{COLUMNS[col][0]}: ממתין לאישור (Microsoft 365)")
                    new_snap[col] = snap.get(col)
                    if new_snap[col] is None:
                        new_snap.pop(col)
                    continue
                # an M365 / AD employee and a contact that is already in Priority: Priority is the company's main list — a
                # value it HAS is what the portal shows; the imported one becomes a proposal for «עדכון ב-Priority»
                # (owner 2026-10-13; rows from before, kept in `_kept`, are converted the same way)
                if e.source in ("m365", "ad") and col not in props and p != "" and q != "" and p != q and (
                        col not in snap or (kept.get(col) == q and snap.get(col) == p)):
                    pull[col] = (portal_raw(e, f), to_portal(col, c.get(col)))
                    new_snap[col] = q
                    if not dry_run and pushes(opts, col) and COLUMNS[col][3]:
                        prop.propose(e, col, portal_raw(e, f), e.source)
                    continue
                if d == "push" and col == "NAME" and not p:
                    d = None
                if d == "push":
                    push[col] = (c.get(col), to_priority(col, raw(col, f)))
                    new_snap[col] = p
                elif d == "pull":
                    pull[col] = (portal_raw(e, f), to_portal(col, c.get(col)))
                    new_snap[col] = q
                else:
                    new_snap[col] = p if p == q else snap.get(col, p)
            ps, qs = ("Y" if e.terminated_date else ""), ("Y" if (c.get(STATUS) or "") == "Y" else "")
            status_hold = bool(pend) and (pend.get("new") or pend.get("status"))
            if pull_only:
                sd = None
                if ps != qs and status_pull and not (e.source in ("m365", "ad") and status_hold):
                    local = STATUS in snap and ps != snap[STATUS] and qs == snap[STATUS]
                    if local and not overwrite:
                        kept_local.append("סטטוס")
                    else:
                        sd = "pull"
                        if local:
                            lost.append("סטטוס: " + ("לא פעיל → פעיל" if ps else "פעיל → לא פעיל"))
            else:
                sd = decide(ps, qs, snap.get(STATUS), status_push and not status_hold, status_pull and not (e.source in ("m365", "ad") and status_hold),
                            opts["conflict"])
            if sd == "push":
                push[STATUS] = (c.get(STATUS), ps)
            elif sd == "pull":
                row["status"] = "left" if qs else "back"
            new_snap[STATUS] = ps if sd == "push" else qs if sd == "pull" else (ps if ps == qs else snap.get(STATUS, ps))
            if pull_only and kept_local and STATUS not in snap:
                new_snap.pop(STATUS, None)
            # the customer site (owner 2026-10-13) — written with the PATCH, the password never shown in the row:
            # a password changed on the portal goes when the employee is approved / pushed by a person; Priority's one
            # comes to the portal while the portal has no unsent change; an approved contact without a password gets one;
            # «איש קשר לאתר שירות» is turned on for an approved contact
            extra = {}
            site_new = approved and pending_new(e)        # «new and approved» (owner): an imported person approved now
            ppw, mine = (c.get(PASSWORD) or "").strip(), sp.decrypt(e.site_password_enc)
            pw_pull = None
            pw_clear = False
            if pull_only:
                if e.site_password_dirty and mine and ppw != mine:
                    if overwrite:
                        lost.append("סיסמה לאתר שנוצרה בפורטל ולא נשלחה")
                        pw_pull, pw_clear = (ppw or None), not ppw
                        row["password"] = "from_priority"
                    else:
                        kept_local.append("סיסמה לאתר")
                elif ppw and ppw != mine:
                    pw_pull = ppw
                    row["password"] = "from_priority"
            elif e.site_password_dirty and mine and approved:
                if mine != ppw:
                    extra[PASSWORD] = mine
                    row["password"] = "update"
            elif not e.site_password_dirty and ppw and ppw != mine:
                pw_pull = ppw
                row["password"] = "from_priority"
            elif site_new and not ppw and not mine and opts["site"]["password_auto"]:
                extra[PASSWORD] = sp.generate(opts["site"]["password"])
                row["password"] = "set"
            if site_new and opts["site"]["contact_flag"] and (c.get(SITE_CONTACT) or "") != "Y":
                extra[SITE_CONTACT] = "Y"
            if lost:
                row["lost"] = lost
                counts["lost"] += 1
            if kept_local:
                row["warnings"].append("נשאר בפורטל (עוד לא נשלח ל-Priority): " + ", ".join(kept_local))
                counts["kept"] += 1
            row["push"] = {k: [v[0], v[1]] for k, v in push.items()}
            if SITE_CONTACT in extra:
                row["push"][SITE_CONTACT] = [c.get(SITE_CONTACT) or "", "Y"]
            row["pull"] = {k: [v[0], v[1]] for k, v in pull.items()}
            if props:
                row["proposals"] = sorted(props)
            if how in ("phone", "name"):
                row["warnings"].append("זוהה לפי " + ("טלפון" if how == "phone" else "שם") + " — ודאו שזה אותו אדם")
            row["action"] = "update" if (push or pull or sd or extra) else ("linked" if how != "key" else "unchanged")
            counts["pushed"] += bool(push or extra)
            counts["pulled"] += bool(pull) or sd == "pull"
            counts["status"] += bool(sd)
            counts["linked"] += how != "key"
            if not dry_run:
                if pw_pull:
                    e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(pw_pull), now, False
                elif pw_clear:
                    e.site_password_enc, e.site_password_at, e.site_password_dirty = None, None, False
                if push or extra:
                    fields = {**{k: v[1] for k, v in push.items()}, **extra}
                    try:
                        try:
                            await run_in_threadpool(port.update, custname, addr, fields)
                        except PriorityError:
                            if "NAME" not in fields or len(fields) == 1:
                                raise
                            fields.pop("NAME")             # a rename refused: the rest goes through
                            await run_in_threadpool(port.update, custname, addr, fields)
                            new_snap["NAME"] = canon("NAME", c.get("NAME"))
                            row["warnings"].append("השם לא עודכן ב-Priority")
                        if "NAME" in fields:
                            key = {"NAME": str(fields["NAME"]).strip(), "FIRM": key["FIRM"]}
                            addr = {"NAME": str(fields["NAME"]), "FIRM": addr["FIRM"]}
                        if PASSWORD in extra:
                            e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(extra[PASSWORD]), now, False
                    except PriorityError as err:
                        row["action"], row["error"] = "error", str(err)[:300]
                        counts["errors"] += 1
                        new_snap = snap               # nothing was written: compare again next time
                if props and row.get("action") != "error":
                    for col in props:                       # sent (or Priority had it already): the field shows it now
                        if col in push or canon(col, props[col]["new"]) == canon(col, c.get(col)):
                            set_portal(e, fmap[col], props[col]["new"])
                        elif col not in pull:
                            row["warnings"].append(f"{COLUMNS[col][0]}: לא נשלח — העמודה לא נכתבת מהפורטל")
                    prop.drop(e, set(props))
                for col, (_old, new) in pull.items():
                    set_portal(e, fmap[col], new)
                if sd == "pull":
                    e.terminated_date = now if qs else None
                e.priority_key = {"custname": custname, **key, **({"addr": addr} if addr != key else {})}
                e.priority_fields = {**(e.priority_fields or {}), SNAP: new_snap, "_kept": new_kept}
                e.priority_synced_at = now
                if str(e.id) in approve and row["action"] != "error":
                    e.m365_pending = None
                if pull and "NAME" not in pull and settings["display_name_fields"] != ["full_name"]:   # Priority's NAME stays as it is
                    vals = {k: getattr(e, k) for k in ef.BUILTIN_KEYS} | dict(e.extra_data or {})
                    e.full_name = ef.display_name(settings, vals) or e.full_name
            rows.append(row)

        if created and not dry_run:           # the keys of the new contacts (FIRM is Priority's)
            try:
                fresh = await run_in_threadpool(port.read, custname)
            except PriorityError:
                fresh = []
            for e, fields in created:
                hit = next((x for x in fresh if fields.get("EMAIL") and (x.get("EMAIL") or "").lower() == str(fields["EMAIL"]).lower()), None) \
                    or next((x for x in fresh if (x.get("NAME") or "").strip() == str(fields["NAME"]).strip()), None)
                if hit:
                    e.priority_key = key_of(custname, hit)
                    e.priority_fields = {**(e.priority_fields or {}), SNAP: {**{col: canon(col, hit.get(col)) for col in cols}, STATUS: ""}}
                    e.priority_synced_at = now

        # contacts that no employee has → new employees
        if only is None and opts["create_on_portal"] and opts["direction"] in ("both", "from_priority"):
            for c in contacts:
                if id(c) in used or not (c.get("NAME") or "").strip():
                    continue
                inactive = (c.get(STATUS) or "") == "Y"
                if inactive and not opts["import_inactive"]:
                    continue
                row = {"employee_id": None, "name": (c.get("NAME") or "").strip(), "match": "", "action": "create_portal",
                       "push": {}, "pull": {col: ["", to_portal(col, c.get(col))] for col in cols if pulls(opts, col) and canon(col, c.get(col))},
                       "warnings": ["לא פעיל ב-Priority — נוסף כלא פעיל"] if inactive else []}
                counts["created_portal"] += 1
                if not dry_run:
                    e = Employee(company_id=company.id, full_name=row["name"], extra_data={}, source="priority")
                    for col in cols:
                        if pulls(opts, col):
                            set_portal(e, fmap[col], to_portal(col, c.get(col)))
                    e.terminated_date = now if inactive else None
                    e.priority_key = key_of(custname, c)
                    e.priority_fields = {SNAP: {**{col: canon(col, c.get(col)) for col in cols}, STATUS: "Y" if inactive else ""}}
                    e.priority_synced_at = now
                    db.add(e)
                rows.append(row)

        if not dry_run and (counts["pushed"] or counts["created_priority"] or counts["status"]):
            await run_in_threadpool(port.done)
        status, error = ("partial" if counts["errors"] else "ok"), None
        if added:
            rows.insert(0, {"employee_id": None, "name": "שדות חדשים", "action": "fields", "push": {}, "pull": {}, "warnings": added})
    except SyncError as e:
        await db.rollback()
        status, error = "error", str(e)
    except Exception as e:           # never leave the run «running»
        await db.rollback()
        log.exception("priority sync %s", company_id)    # company is expired after the rollback
        status, error = "error", f"{type(e).__name__}: {e}"[:500]
    rec = await db.get(PrioritySyncRun, run_id)
    rec.custname, rec.status, rec.error, rec.counts, rec.rows = custname, status, error, counts, rows[:3000]
    rec.finished_at = datetime.now(timezone.utc)
    if not dry_run:
        state = await db.get(PrioritySyncCompany, company_id)
        if state is None:                # a manual run does not turn the automatic sync on
            state = PrioritySyncCompany(company_id=company_id, enabled=False)
            db.add(state)
        state.last_run_at, state.last_status, state.last_error = rec.finished_at, status, error
    await db.commit()
    return rec
