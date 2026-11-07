"""
Portal companies ↔ customers in Priority (CUSTOMERS, key CUSTNAME) — docs/PRIORITY_SYNC.md § Компании.

- The link of a company is its «מספר לקוח ב-Priority» on «דף הבית» (portfolio_home.custname_of), set here by `set_custname`.
- `match`: every Priority customer with the portal company it belongs to — linked (the number), the same name, or a similar
  name (a suggestion) — and the companies no customer matched; the import wizard lets a person decide row by row.
- `apply`: link / create the companies a person chose, then a first sync of their data (`first`: fill_empty — an empty side
  is filled, else the conflict rule; priority — Priority's values win; portal — the portal's values win).
- `sync_company` / `sync_all`: the mapped columns (settings «customers.mapping»: column → company name / description / a field
  of «דף הבית», direction per column) are compared with the values of the last run (priority_customer_links.snapshot) like the
  employees sync: only one side changed → it wins, both → `conflict`. Pushes are one PATCH CUSTOMERS('<c>').
"""
import difflib
import logging
import re
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.models.company import Company
from app.models.priority_sync import PriorityCustomerLink, PrioritySyncRun
from app.services import employee_fields as ef
from app.services import portfolio_home as ph
from app.services.mail2priority.priority_client import PriorityError, phone_keys
from app.services.priority_sync.columns import DIRECTIONS
from app.services.priority_sync.customer_columns import CUSTOMER_COLUMNS, KEY

log = logging.getLogger(__name__)
SEP = "\x1f"
GENERAL = "מידע כללי"


def field_target(section: str, label: str) -> str:
    return f"field:{section}{SEP}{label}"


DEFAULT_MAPPING = [
    {"column": "CUSTDES", "target": "name", "direction": "both"},
    {"column": "PHONE", "target": field_target(GENERAL, "טלפון"), "direction": "both"},
    {"column": "FAX", "target": field_target(GENERAL, "פקס"), "direction": "both"},
    {"column": "EMAIL", "target": field_target(GENERAL, "אימייל מרכזי"), "direction": "both"},
    {"column": "HOSTNAME", "target": field_target(GENERAL, "אתר"), "direction": "both"},
    {"column": "ADDRESS", "target": field_target(GENERAL, "כתובת"), "direction": "both"},
    {"column": "STATE", "target": field_target(GENERAL, "עיר"), "direction": "both"},
    {"column": "ZIP", "target": field_target(GENERAL, "מיקוד"), "direction": "both"},
    {"column": "VATNUM", "target": field_target(GENERAL, "ח.פ / עוסק מורשה"), "direction": "both"},
    {"column": "STATDES", "target": field_target(GENERAL, "סטטוס ב-Priority"), "direction": "from_priority"},
]


def _valid_target(t) -> bool:
    if t in ("name", "about"):
        return True
    if isinstance(t, str) and t.startswith("field:") and SEP in t:
        sec, lab = t[6:].split(SEP, 1)
        return bool(sec.strip()) and bool(lab.strip()) and len(sec) <= 120 and len(lab) <= 120
    return False


def normalize_mapping(raw) -> list:
    rows = raw if isinstance(raw, list) else DEFAULT_MAPPING
    out, cols, targets = [], set(), set()
    for m in rows[:150]:
        if not isinstance(m, dict):
            continue
        col, target = m.get("column"), m.get("target")
        if col not in CUSTOMER_COLUMNS or col == KEY or col in cols or not _valid_target(target):
            continue
        if target == ph.PRIORITY_LABEL or (target.startswith("field:") and ef._norm(target.split(SEP, 1)[1]) == ef._norm(ph.PRIORITY_LABEL)):
            continue                              # the customer number is the link itself
        if target in targets:
            continue
        d = m.get("direction") if m.get("direction") in DIRECTIONS else "both"
        if not CUSTOMER_COLUMNS[col][3] and d in ("both", "to_priority"):
            d = "from_priority"
        cols.add(col)
        targets.add(target)
        out.append({"column": col, "target": target, "direction": d})
    return out


# ---------- values ----------

def canon(col: str, v) -> str:
    if v is None:
        return ""
    t = CUSTOMER_COLUMNS[col][1] if col in CUSTOMER_COLUMNS else "text"
    if t == "yesno":
        return "Y" if (v is True or str(v).strip().upper() in ("Y", "TRUE", "1") or str(v).strip() == "כן") else ""
    if t == "date":
        return ef.parse_date(v) or ""
    if t == "number":
        try:
            f = float(str(v).replace(",", ""))
            return str(int(f)) if f.is_integer() else str(round(f, 4))
        except ValueError:
            return str(v).strip()
    s = str(v).strip()
    if t == "email":
        return s.lower()
    if t == "phone":
        k = phone_keys(s)
        return min(k) if k else re.sub(r"\D", "", s)
    return s


def to_priority(col: str, v):
    t, maxlen = CUSTOMER_COLUMNS[col][1], CUSTOMER_COLUMNS[col][2]
    if t == "yesno":
        return "Y" if canon(col, v) == "Y" else ""
    if t == "date":
        d = canon(col, v)
        return f"{d}T00:00:00Z" if d else None
    if t == "number":
        c = canon(col, v)
        try:
            return (int(c) if c.lstrip("-").isdigit() else float(c)) if c else None
        except ValueError:
            return None
    s = "" if v is None else str(v).strip()
    return s[:maxlen] if maxlen else s


def to_page(col: str, v) -> str:
    t = CUSTOMER_COLUMNS[col][1]
    if t == "yesno":
        return "כן" if canon(col, v) == "Y" else ""
    if t in ("date", "number"):
        return canon(col, v)
    return "" if v is None else str(v).strip()


def decide_pair(p: str, q: str, last, can_push: bool, can_pull: bool, conflict: str, first: str) -> Optional[str]:
    """push | pull | None. `last` = [portal, Priority] after the previous run (None = never linked): a difference both
    sides already had stays as it is until one side changes; a one-way column always follows its source."""
    if p == q or not (can_push or can_pull):
        return None
    if not can_pull:
        return "push"
    if not can_push:
        return "pull"
    if not isinstance(last, list) or len(last) != 2:          # the first run of this link
        if first == "priority":
            return "pull"
        if first == "portal":
            return "push"
        return "pull" if not p else "push" if not q else None   # fill_empty: only an empty side is filled
    pc, qc = p != last[0], q != last[1]
    if pc and not qc:
        return "push"
    if qc and not pc:
        return "pull"
    if pc and qc:
        return "push" if conflict == "portal" else "pull"
    return None


def page_of(company: Company, template: Optional[dict]) -> dict:
    """The company's page; an empty one starts from the default template (as the page itself would show)."""
    if ph.is_empty(company.portfolio_data) and template:
        return ph.normalize(ph.from_template(template))
    return ph.normalize(company.portfolio_data)


def _find(page: dict, section: str, label: str, create: bool, type_: str = "text"):
    s = next((x for x in page["sections"] if x["kind"] == "fields" and ef._norm(x["title"]) == ef._norm(section)), None)
    if s is None:
        if not create:
            return None
        s = {"id": ph._id(), "title": section, "kind": "fields", "width": "third", "fields": []}
        page["sections"].append(s)
    f = next((x for x in s["fields"] if ef._norm(x["label"]) == ef._norm(label)), None)
    if f is None and create:
        f = {"id": ph._id(), "label": label, "value": "", "type": type_ if type_ in ph.FIELD_TYPES else "text"}
        s["fields"].append(f)
    return f


def get_value(company: Company, page: dict, target: str) -> str:
    if target == "name":
        return company.name or ""
    if target == "about":
        return page.get("about") or ""
    sec, lab = target[6:].split(SEP, 1)
    f = _find(page, sec, lab, False)
    return (f or {}).get("value") or ""


def set_value(company: Company, page: dict, target: str, value: str, col: str) -> None:
    if target == "name":
        if value:
            company.name = value[:255]
        return
    if target == "about":
        page["about"] = value
        return
    sec, lab = target[6:].split(SEP, 1)
    _find(page, sec, lab, True, CUSTOMER_COLUMNS[col][1])["value"] = value


async def company_of(db: AsyncSession, custname: str, exclude=None) -> Optional[Company]:
    """The company linked to a Priority customer (its «מספר לקוח ב-Priority»)."""
    cn = (custname or "").strip().upper()
    for c in (await db.execute(select(Company))).scalars().all():
        if c.id != exclude and (ph.custname_of(c.portfolio_data) or "").upper() == cn:
            return c
    return None


async def forget_employee_links(db: AsyncSession, company_id) -> int:
    """The company left its Priority customer: its employees are not contacts of it any more — their links and sync
    snapshots go (else the next sync would mark them all «לא פעיל» as missing). They are matched again by the next sync."""
    from app.models.employee import Employee
    n = 0
    for e in (await db.execute(select(Employee).where(Employee.company_id == company_id, Employee.priority_key.isnot(None)))).scalars().all():
        e.priority_key, e.priority_fields, e.priority_synced_at, e.proposed = None, None, None, None
        n += 1
    return n


def set_custname(page: dict, custname: Optional[str]) -> dict:
    """Writes «מספר לקוח ב-Priority» (the field of type priority wherever it is, else a new one in «מידע כללי»)."""
    value = (custname or "").strip().upper()[:16]
    f = next((f for s in page["sections"] if s["kind"] == "fields" for f in s["fields"] if f["type"] == "priority"), None) \
        or next((f for s in page["sections"] if s["kind"] == "fields" for f in s["fields"] if ef._norm(f["label"]) in ph.PRIORITY_ALIASES), None)
    if f is None:
        if not value:
            return page
        f = _find(page, GENERAL, ph.PRIORITY_LABEL, True, "priority")
    f["value"], f["type"] = value, "priority"
    return page


# ---------- our copy of the customers (priority_customers): the API is paid per call ----------

BASICS = ["CUSTNAME", "CUSTDES", "STATDES", "INACTIVEFLAG", "MCUSTNAME", "PCUSTNAME"]


async def refresh(db: AsyncSession, port, opts: dict) -> int:
    """ONE call: every customer with the basics and the mapped columns → priority_customers (replaced)."""
    from sqlalchemy import delete
    from sqlalchemy.dialects.postgresql import insert
    from app.models.priority_sync import PriorityCustomer
    cols = list(dict.fromkeys(BASICS + _columns(opts)))
    rows = await run_in_threadpool(port.customers, cols)
    now = datetime.now(timezone.utc)
    vals, seen = [], set()
    for r in rows:
        cn = (r.get("CUSTNAME") or "").strip()
        if not cn or cn in seen:
            continue
        seen.add(cn)
        vals.append({"custname": cn, "custdes": (r.get("CUSTDES") or "").strip()[:255], "statdes": (r.get("STATDES") or "").strip()[:60] or None,
                     "inactive": (r.get("INACTIVEFLAG") or "") == "Y", "mcustname": (r.get("MCUSTNAME") or "").strip() or None,
                     "data": {k: v for k, v in r.items() if k in cols}, "fetched_at": now})
    if not vals and not getattr(port, "mock", False):
        return 0                                   # an empty answer never wipes the copy
    for i in range(0, len(vals), 500):
        stmt = insert(PriorityCustomer).values(vals[i:i + 500])
        await db.execute(stmt.on_conflict_do_update(index_elements=["custname"], set_={
            c: getattr(stmt.excluded, c) for c in ("custdes", "statdes", "inactive", "mcustname", "data", "fetched_at")}))
    await db.execute(delete(PriorityCustomer).where(PriorityCustomer.custname.not_in(seen or {""})))
    await db.commit()
    return len(vals)


async def copy_age(db: AsyncSession) -> Optional[datetime]:
    from sqlalchemy import func
    from app.models.priority_sync import PriorityCustomer
    return (await db.execute(select(func.min(PriorityCustomer.fetched_at)))).scalar()


async def refresh_wait(db: AsyncSession, opts: dict) -> int:
    """Seconds before a person may make another paid refresh call (0 = allowed now, also when the limit is off or the copy is empty).
    Security audit 2026-11-06 (2-L7): a read-level user could burn the paid API; the scheduled sync is never held back."""
    mins = int(opts["customers"].get("refresh_min_minutes") or 0)
    at = await copy_age(db)
    if not mins or at is None:
        return 0
    return max(0, int(mins * 60 - (datetime.now(timezone.utc) - at).total_seconds()))


async def ensure_fresh(db: AsyncSession, port, opts: dict, force: bool = False) -> Optional[datetime]:
    """Refresh our copy when asked, when it is empty, or older than customers.cache_hours (default 24).
    `force` is a person's request: held back while the copy is younger than customers.refresh_min_minutes."""
    at = await copy_age(db)
    if force and await refresh_wait(db, opts):
        force = False
    if force or at is None or (datetime.now(timezone.utc) - at).total_seconds() > opts["customers"]["cache_hours"] * 3600:
        await refresh(db, port, opts)
        at = await copy_age(db)
    return at


async def customer_list(db: AsyncSession) -> list:
    from app.models.priority_sync import PriorityCustomer
    return [{"custname": c.custname, "custdes": c.custdes, "status": c.statdes or "", "inactive": c.inactive, "mcustname": c.mcustname}
            for c in (await db.execute(select(PriorityCustomer).order_by(PriorityCustomer.custname))).scalars().all()]


async def local_records(db: AsyncSession, custnames: list) -> dict:
    """custname → the customer's columns from our copy (instead of a GET)."""
    from app.models.priority_sync import PriorityCustomer
    if not custnames:
        return {}
    rows = (await db.execute(select(PriorityCustomer).where(PriorityCustomer.custname.in_(custnames)))).scalars().all()
    return {r.custname: {**(r.data or {}), "CUSTNAME": r.custname} for r in rows}


_NOISE = re.compile(r"\b(בע\"?מ|בעמ|ltd|inc|llc|limited|co)\b|[\"'׳״.,()\-_/\\]", re.I)


def norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", _NOISE.sub(" ", (s or "").lower())).strip()


async def match(db: AsyncSession, port, opts: dict, include_inactive: bool, force: bool = False) -> dict:
    at = await ensure_fresh(db, port, opts, force)
    customers = await customer_list(db)
    companies = (await db.execute(select(Company).order_by(Company.name))).scalars().all()
    by_cust = {}
    for c in companies:
        cn = ph.custname_of(c.portfolio_data)
        if cn:
            by_cust.setdefault(cn, c)
    linked_ids = {c.id for c in by_cust.values()}
    free = [c for c in companies if c.id not in linked_ids]
    by_norm: dict = {}
    for c in free:
        by_norm.setdefault(norm_name(c.name), c)
    used = set()
    rows = []
    for cu in customers:
        if cu["inactive"] and not include_inactive and cu["custname"] not in by_cust:
            continue
        row = {**cu, "company_id": None, "company": None, "match": "none", "score": 0, "parent_custname": None,
               "parent_custdes": None, "parent_company_id": None, "parent_company": None, "name_differs": False}
        c = by_cust.get(cu["custname"])
        if c is not None:
            row.update(company_id=str(c.id), company=c.name, match="linked", score=100)
        else:
            n = norm_name(cu["custdes"])
            c = by_norm.get(n) if n else None
            if c is not None and c.id not in used:
                used.add(c.id)
                row.update(company_id=str(c.id), company=c.name, match="name", score=100)
        rows.append(row)
    # similar names for what is left (a suggestion — a person confirms)
    for row in rows:
        if row["company"] is not None:
            row["name_differs"] = row["company"].strip() != row["custdes"].strip() and bool(row["custdes"])
    left = [c for c in free if c.id not in used]
    names = {norm_name(c.name): c for c in left if norm_name(c.name)}
    for row in rows:
        if row["match"] != "none" or not row["custdes"]:
            continue
        n = norm_name(row["custdes"])
        best = difflib.get_close_matches(n, list(names), n=1, cutoff=0.8)
        if best:
            c = names[best[0]]
            row.update(company_id=str(c.id), company=c.name, match="similar",
                       score=int(difflib.SequenceMatcher(None, n, best[0]).ratio() * 100))
            continue
        # every word of a (shorter) portal name is in the customer's name: «פסגות» ↔ «פסגות ניהול נכסים בע"מ»
        words = set(n.split())
        cands = [(k, c) for k, c in names.items() if len(k) >= 3 and set(k.split()) <= words]
        if len(cands) == 1:
            k, c = cands[0]
            row.update(company_id=str(c.id), company=c.name, match="similar", score=60 + int(30 * len(k) / max(len(n), 1)))
    for row in rows:
        if row["company"] is not None:
            row["name_differs"] = row["company"].strip() != row["custdes"].strip() and bool(row["custdes"])
    # the parent from Priority's hierarchy («לקוח מרכז», MCUSTNAME): a suggestion for «חברת אם»
    names = {c["custname"]: c["custdes"] for c in customers}
    for row in rows:
        m = row.get("mcustname")
        if m and m != row["custname"]:
            p = by_cust.get(m)
            row.update(parent_custname=m, parent_custdes=names.get(m, ""),
                       parent_company_id=str(p.id) if p else None, parent_company=p.name if p else None)
    taken = {r["company_id"] for r in rows if r["company_id"]}
    return {"customers": rows, "loaded_at": at.isoformat() if at else None,
            "companies": [{"company_id": str(c.id), "name": c.name, "custname": ph.custname_of(c.portfolio_data) or None,
                           "matched": str(c.id) in taken} for c in companies]}


# ---------- syncing one company ----------

async def sync_company(db: AsyncSession, port, opts: dict, company: Company, rec: Optional[dict], template: Optional[dict],
                       first: Optional[str] = None, dry_run: bool = False) -> dict:
    """One company against its customer record. Returns {company, custname, push, pull, error}; writes unless dry_run."""
    co = opts["customers"]
    custname = ph.custname_of(company.portfolio_data)
    out = {"company_id": str(company.id), "name": company.name, "custname": custname, "push": {}, "pull": {}, "warnings": [], "action": "unchanged"}
    if rec is None:
        out.update(action="error", error=f"הלקוח {custname} לא נמצא ב-Priority")
        return out
    link = await db.get(PriorityCustomerLink, company.id) if company.id else None
    snap = dict(link.snapshot or {}) if link and link.custname == custname else {}
    page = page_of(company, template)
    conflict = {"priority": "priority", "portal": "portal"}.get(first or "", co["conflict"])
    push, pull, new_snap = {}, {}, {}
    for m in co["mapping"]:
        col, target, d = m["column"], m["target"], m["direction"]
        if d == "off":
            continue
        cur = get_value(company, page, target)
        p, q = canon(col, cur), canon(col, rec.get(col))
        can_push = d in ("both", "to_priority") and CUSTOMER_COLUMNS[col][3]
        can_pull = d in ("both", "from_priority")
        how = decide_pair(p, q, snap.get(col), can_push, can_pull, conflict, first or "fill_empty")
        if target == "name" and ((how == "push" and not p) or (how == "pull" and not q)):
            how = None                                   # a company / customer is never left without a name
        if how == "push":
            push[col] = [rec.get(col), to_priority(col, cur)]
            new_snap[col] = [p, p]
        elif how == "pull":
            pull[col] = [cur, to_page(col, rec.get(col))]
            new_snap[col] = [q, q]
        else:
            new_snap[col] = [p, q]
            if p != q and snap.get(col) is None and can_push and can_pull:
                out["warnings"].append(f"{CUSTOMER_COLUMNS[col][0]}: שונה בשני הצדדים — נשאר כמו שהוא")
    out["push"], out["pull"] = push, pull
    if push or pull:
        out["action"] = "update"
    if dry_run:
        return out
    if push:
        try:
            await run_in_threadpool(port.update_customer, custname, {c: v[1] for c, v in push.items()})
        except PriorityError as e:
            out.update(action="error", error=f"Priority: {str(e)[:300]}")
            for c in push:                               # nothing was written: compare again next time
                if c in snap:
                    new_snap[c] = snap[c]
                else:
                    new_snap.pop(c, None)
    for col, (_old, new) in pull.items():
        target = next(m["target"] for m in co["mapping"] if m["column"] == col)
        set_value(company, page, target, new, col)
    if pull or ph.is_empty(company.portfolio_data):
        company.portfolio_data = ph.normalize(page)
        flag_modified(company, "portfolio_data")
    now = datetime.now(timezone.utc)
    if link is None:
        link = PriorityCustomerLink(company_id=company.id, custname=custname, snapshot={})
        db.add(link)
    link.custname, link.snapshot, link.last_sync_at = custname, new_snap, now
    link.last_status, link.last_error = ("error", out.get("error")) if out["action"] == "error" else ("ok", None)
    return out


async def _template(db: AsyncSession) -> Optional[dict]:
    from app.routers.portfolio_home import default_template
    _t, data = await default_template(db)
    return data


def _columns(opts: dict) -> list:
    return [m["column"] for m in opts["customers"]["mapping"] if m["direction"] != "off"]


async def sync_all(db: AsyncSession, port, opts: dict, trigger: str, user_name: str, company_ids: Optional[list] = None,
                   dry_run: bool = False, only_due: bool = False, refresh_copy: bool = True) -> list:
    """`refresh_copy` False: compare with our copy as it is (the later batches of a run the UI drives — one refresh per run)."""
    """Every linked company (or the given ones). The log keeps the companies where something changed or failed."""
    companies = [c for c in (await db.execute(select(Company))).scalars().all() if ph.custname_of(c.portfolio_data)]
    if company_ids is not None:
        ids = {str(i) for i in company_ids}
        companies = [c for c in companies if str(c.id) in ids]
    if only_due:
        links = {l.company_id: l for l in (await db.execute(select(PriorityCustomerLink))).scalars().all()}
        every = opts["customers"]["interval_hours"] * 3600
        now = time.time()
        companies = [c for c in companies if c.id not in links or not links[c.id].last_sync_at
                     or now - links[c.id].last_sync_at.timestamp() >= every]
    if not companies:
        return []
    try:
        if refresh_copy and (only_due or not await refresh_wait(db, opts)):     # a person's run reuses a copy younger than refresh_min_minutes
            await refresh(db, port, opts)        # ONE call for every customer (also keeps our copy fresh)
    except PriorityError as e:
        return [{"company_id": None, "name": "Priority", "action": "error", "error": str(e)[:300], "push": {}, "pull": {}, "warnings": []}]
    by = await local_records(db, [ph.custname_of(c.portfolio_data) for c in companies])
    template = await _template(db)
    out = []
    for c in companies:
        res = await sync_company(db, port, opts, c, by.get(ph.custname_of(c.portfolio_data)), template, dry_run=dry_run)
        out.append(res)
        if not dry_run and res["action"] != "unchanged":
            db.add(PrioritySyncRun(company_id=c.id, custname=res["custname"], trigger=f"company_{trigger}", user_name=user_name,
                                   status="error" if res["action"] == "error" else "ok", error=res.get("error"),
                                   counts={"pushed": int(bool(res["push"])), "pulled": int(bool(res["pull"]))}, rows=[res],
                                   finished_at=datetime.now(timezone.utc)))
    if not dry_run:
        await db.commit()
    return out


async def apply(db: AsyncSession, port, opts: dict, rows: list, first: str, user_name: str, dry_run: bool) -> list:
    """The wizard's decisions: link (set the number on the company's page) or create a company, then the first sync."""
    from app.routers.companies import unique_slug
    want_names = [(r.get("custname") or "").strip().upper() for r in rows if r.get("action") in ("link", "create")]
    recs = await local_records(db, want_names)
    if len(recs) < len(set(want_names)):         # something missing from our copy: refresh it once
        try:
            await refresh(db, port, opts)
        except PriorityError as e:
            return [{"custname": None, "action": "error", "error": f"Priority: {str(e)[:300]}"}]
        recs = await local_records(db, want_names)
    customers = {c["custname"]: c for c in await customer_list(db) if c["custname"] in recs}
    linked = {}
    for c in (await db.execute(select(Company))).scalars().all():
        cn = ph.custname_of(c.portfolio_data)
        if cn:
            linked[cn] = c
    template = await _template(db)
    want = [r for r in rows if r.get("action") in ("link", "create")]
    out, taken, used_companies = [], set(), set()
    for r in want:
        cn = (r.get("custname") or "").strip().upper()
        res = {"custname": cn, "action": r["action"], "company_id": r.get("company_id"), "push": {}, "pull": {}, "warnings": []}
        if cn not in customers or cn in taken:
            res.update(action="error", error="מספר לקוח לא קיים ב-Priority" if cn not in customers else "מספר הלקוח נבחר פעמיים")
            out.append(res)
            continue
        taken.add(cn)
        if r["action"] == "link":
            company = await db.get(Company, __import__("uuid").UUID(str(r.get("company_id")))) if r.get("company_id") else None
            if company is None:
                res.update(action="error", error="החברה לא נמצאה")
                out.append(res)
                continue
            other = linked.get(cn)
            if other is not None and other.id != company.id:
                res.update(action="error", error=f"הלקוח כבר משויך לחברה «{other.name}»")
                out.append(res)
                continue
            if company.id in used_companies or any(c.id == company.id for k, c in linked.items() if k != cn):
                res.update(action="error", error=f"החברה «{company.name}» כבר משויכת ללקוח אחר")
                out.append(res)
                continue
            used_companies.add(company.id)
        else:
            company = Company(name=customers[cn]["custdes"] or cn, slug="x", portfolio_data={}, employee_settings={})
            if not dry_run:
                company.slug = await unique_slug(db, f"{cn}-{customers[cn]['custdes']}")
                db.add(company)
                await db.flush()
        if r.get("rename") and r["action"] == "link" and customers[cn]["custdes"] and company.name != customers[cn]["custdes"]:
            res["warnings"].append(f"השם הוחלף: «{company.name}» ← «{customers[cn]['custdes']}»")
            if not dry_run:
                company.name = customers[cn]["custdes"][:255]
        page = page_of(company, template)
        set_custname(page, cn)
        if dry_run:
            shadow = Company(id=company.id, name=customers[cn]["custdes"] if r.get("rename") and customers[cn]["custdes"] else company.name, portfolio_data=page)
            sync = await sync_company(db, port, opts, shadow, recs.get(cn), template, first=first, dry_run=True)
        else:
            company.portfolio_data = ph.normalize(page)
            flag_modified(company, "portfolio_data")
            await db.flush()
            sync = await sync_company(db, port, opts, company, recs.get(cn), template, first=first)
            if sync["action"] != "error":
                db.add(PrioritySyncRun(company_id=company.id, custname=cn, trigger="company_import", user_name=user_name, status="ok",
                                       counts={"pushed": int(bool(sync["push"])), "pulled": int(bool(sync["pull"]))}, rows=[sync],
                                       finished_at=datetime.now(timezone.utc)))
        res.update(company_id=str(company.id) if company.id else None, name=company.name, push=sync["push"], pull=sync["pull"], warnings=res["warnings"] + sync["warnings"],
                   error=sync.get("error"))
        out.append(res)
    if not dry_run:
        await db.commit()
    return out


async def set_parents(db: AsyncSession, rows: list, dry_run: bool = False) -> list:
    """«חברת אם» after an import: rows [{custname, parent_company_id | parent_custname}] — the company of the customer and its parent
    (a portal company or the company linked to another customer); a cycle is refused like in «חברות»."""
    from fastapi import HTTPException
    from app.routers.companies import _check_parent
    import uuid as _uuid
    by_cust = {}
    for c in (await db.execute(select(Company))).scalars().all():
        cn = ph.custname_of(c.portfolio_data)
        if cn:
            by_cust.setdefault(cn, c)
    out = []
    for r in rows:
        cn = (r.get("custname") or "").strip().upper()
        res = {"custname": cn, "action": "parent", "push": {}, "pull": {}, "warnings": []}
        child = by_cust.get(cn)
        parent = None
        if r.get("parent_company_id"):
            try:
                parent = await db.get(Company, _uuid.UUID(str(r["parent_company_id"])))
            except ValueError:
                parent = None
        elif r.get("parent_custname"):
            parent = by_cust.get(str(r["parent_custname"]).strip().upper())
        if dry_run and (child is None or parent is None) and (child is not None or cn) and (parent is not None or r.get("parent_custname")):
            res.update(name=child.name if child else cn, warnings=[f"חברת אם: {parent.name if parent else r.get('parent_custname')} — תשויך אחרי יצירת החברות בייבוא"])
            out.append(res)
            continue
        if child is None or parent is None:
            res.update(action="error", error="החברה או חברת האם לא נמצאו (חברת האם צריכה להיות משויכת ללקוח שלה)")
            out.append(res)
            continue
        try:
            await _check_parent(db, child.id, parent.id)
        except HTTPException as e:
            res.update(action="error", error=str(e.detail))
            out.append(res)
            continue
        res.update(name=child.name, warnings=[f"חברת אם: {parent.name}"])
        out.append(res)
        if not dry_run:
            child.parent_id = parent.id
            await db.flush()
    if not dry_run:                 # a check changed nothing (no rollback: it would expire the caller's objects)
        await db.commit()
    return out
