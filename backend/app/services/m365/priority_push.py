"""
The company's employees → its contacts in Priority (CUSTOMERS('<custname>')/CUSTPERSONNEL_SUBFORM), docs/m365/README.md § Priority.

The customer number comes from the company's «דף הבית» (field «מספר לקוח ב-Priority», portfolio_home.custname_of).
`plan` reads Priority (GET only) and compares: for every employee of the company — create / update (which fields,
old → new) / deactivate (left) / reactivate / unchanged; contacts of the customer that match no employee are listed.
`execute` writes only the rows a person approved (owner's rule 2026-10-05), re-planning first so nothing stale is sent.
`auto_deactivate` (nightly, tenant option, default on): employees who left and whose contact was found by its stored
key or e-mail get INACTIVE='Y' without an approval.

Matching an employee to a contact: the stored key (NAME, FIRM), then the e-mail, then a phone, then the exact name.
Which Priority field gets which employee value, and when ("always" = the portal wins, "empty" = only an empty field,
"never"), is in m365_settings.options["priority_fields"]; the manual fields (portal password, flags, status) are never
touched. Values are cut to the lengths of Priority's $metadata. Uses the Mail2Priority client (its logic unchanged):
create without retries (no duplicates), update by key, caches reset so the WhatsApp bot and Mail2Priority see the change.
"""
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.m365 import M365PushRun, M365Tenant
from app.services import employee_fields as ef
from app.services import portfolio_home as ph
from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError, phone_keys
from app.services.m365.employees_sync import il_phone

log = logging.getLogger(__name__)

# Priority contact fields the push may fill: field → (label, max length from $metadata)
PRIORITY_FIELDS = {
    "NAME": ("שם (NAME)", 37), "FIRSTNAME": ("שם פרטי", 16), "LASTNAME": ("שם משפחה", 20), "ENAME": ("שם באנגלית", 32),
    "EMAIL": ("דוא\"ל", 68), "CELLPHONE": ("טלפון נייד", 20), "PHONENUM": ("טלפון", 20), "OFFICEPHONE": ("טלפון משרד", 20),
    "HOMEPHONE": ("טלפון בבית", 20), "FAX": ("פקס", 20), "POSITIONDES": ("תפקיד", 32), "DEPARTMENT": ("מחלקה", 16),
    "PROFESSION": ("מקצוע", 16), "MANAGERNAME": ("שם המנהל", 24), "ASSISTANTNAME": ("שם העוזר/ת", 24),
}
# Employee values the push can send
SOURCES = {
    "full_name": "שם מלא", "first_name": "שם פרטי", "last_name": "שם משפחה", "english_name": "שם באנגלית (כשהשם בלועזית)",
    "email": "אימייל", "mobile_phone": "טלפון נייד", "work_phone": "טלפון עבודה", "position": "תפקיד", "department": "מחלקה",
    "manager": "מנהל/ת", "office": "מיקום משרד", "employee_no": "מספר עובד",
}
DEFAULT_MAPPING = [
    {"field": "NAME", "source": "full_name", "mode": "always"},
    {"field": "FIRSTNAME", "source": "first_name", "mode": "always"},
    {"field": "LASTNAME", "source": "last_name", "mode": "always"},
    {"field": "ENAME", "source": "english_name", "mode": "empty"},
    {"field": "EMAIL", "source": "email", "mode": "always"},
    {"field": "CELLPHONE", "source": "mobile_phone", "mode": "always"},
    {"field": "PHONENUM", "source": "work_phone", "mode": "always"},
    {"field": "POSITIONDES", "source": "position", "mode": "always"},
    {"field": "DEPARTMENT", "source": "department", "mode": "always"},
    {"field": "MANAGERNAME", "source": "manager", "mode": "always"},
]
MODES = ("always", "empty", "never")
READ_FIELDS = ["NAME", "FIRM", "EMAIL", "INACTIVE", "PHONE"] + [f for f in PRIORITY_FIELDS if f not in ("NAME", "EMAIL")]
EXTRA_SOURCE = {"first_name": "שם פרטי", "last_name": "שם משפחה", "department": "מחלקה", "manager": "מנהל/ת",
                "office": "מיקום משרד", "employee_no": "מספר עובד"}


class PushError(Exception):
    """Cannot plan / push (Hebrew text for the user)."""


def mapping_of(options: dict) -> list[dict]:
    """The field rules: known fields / sources / modes only, each field once; NAME is always sent."""
    raw = options.get("priority_fields")
    rules, seen = [], set()
    for r in (raw if isinstance(raw, list) else DEFAULT_MAPPING):
        if not isinstance(r, dict) or r.get("field") not in PRIORITY_FIELDS or r.get("source") not in SOURCES or r["field"] in seen:
            continue
        seen.add(r["field"])
        rules.append({"field": r["field"], "source": r["source"], "mode": r.get("mode") if r.get("mode") in MODES else "always"})
    if "NAME" not in seen:
        rules.insert(0, {"field": "NAME", "source": "full_name", "mode": "always"})
    return rules


def _client(snapshot: dict) -> PriorityAPIClient:
    if not snapshot.get("is_mock_mode") and not snapshot.get("priority_base_url"):
        raise PushError("חיבור Priority לא הוגדר (ניהול ← מודולים ← חיבור ל-Priority)")
    return PriorityAPIClient(snapshot.get("priority_base_url") or "http://mock", snapshot.get("priority_api_user") or "",
                             snapshot.get("priority_api_pass") or "", is_mock=bool(snapshot.get("is_mock_mode")))


async def priority_client(db: AsyncSession) -> PriorityAPIClient:
    from app.services.mail2priority.settings_store import get_settings, snapshot_of
    row = await get_settings(db)
    if row is None:
        raise PushError("חיבור Priority לא הוגדר (ניהול ← מודולים ← חיבור ל-Priority)")
    return _client(snapshot_of(row))


def read_contacts(client: PriorityAPIClient, custname: str) -> list[dict]:
    """All contacts of the customer with the fields the push compares (GET; $select keeps the portal password out)."""
    if client.is_mock:
        return []
    data = client._request("GET", f"CUSTOMERS({client._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
                           params={"$select": ",".join(READ_FIELDS)})
    return data.get("value", [])


def employee_values(e: Employee, settings: dict) -> dict:
    """The values an employee offers to Priority (built-in fields, the M365 own fields by their label)."""
    extra = e.extra_data or {}
    by_label = {ef._norm(f["label"]): f["key"] for f in settings["fields"] if not f["builtin"]}
    out = {"full_name": (e.full_name or "").strip(), "email": (e.email or "").strip().lower(),
           "mobile_phone": il_phone(e.mobile_phone), "work_phone": il_phone(e.work_phone), "position": (e.position or "").strip()}
    for m in ("email", "mobile_phone", "work_phone"):       # the company may keep them in own fields
        key = ef.meaning_field(settings, m)
        if not out[m] and key and extra.get(key):
            out[m] = il_phone(str(extra[key])) if m != "email" else str(extra[key]).strip().lower()
    for src, label in EXTRA_SOURCE.items():
        key = by_label.get(ef._norm(label))
        out[src] = str(extra.get(key) or "").strip() if key else ""
    if not out["first_name"] and not out["last_name"] and " " in out["full_name"]:
        out["first_name"], out["last_name"] = out["full_name"].split(" ", 1)
    out["english_name"] = out["full_name"] if re.fullmatch(r"[A-Za-z][A-Za-z .'\-]*", out["full_name"] or "") else ""
    return out


def _desired(values: dict, rules: list[dict]) -> dict:
    out = {}
    for r in rules:
        if r["mode"] == "never":
            continue
        v = (values.get(r["source"]) or "").strip()
        if v:
            out[r["field"]] = v[: PRIORITY_FIELDS[r["field"]][1]]
    return out


def _same(a: str, b: str, field: str) -> bool:
    if field in ("CELLPHONE", "PHONENUM", "OFFICEPHONE", "HOMEPHONE", "FAX"):
        ka, kb = phone_keys(a), phone_keys(b)
        return (ka == kb) if (ka or kb) else (a or "").strip() == (b or "").strip()
    if field == "EMAIL":
        return (a or "").strip().lower() == (b or "").strip().lower()
    return (a or "").strip() == (b or "").strip()


async def plan(db: AsyncSession, company: Company, client: PriorityAPIClient, options: dict, tenant: Optional[M365Tenant] = None) -> dict:
    custname = ph.custname_of(company.portfolio_data)
    if not custname:
        raise PushError("לחברה לא הוגדר מספר לקוח ב-Priority — מלאו אותו בדף הבית (מידע כללי ← «מספר לקוח ב-Priority»)")
    from fastapi.concurrency import run_in_threadpool
    try:
        customer = await run_in_threadpool(client.get_customer, custname)
        if not customer:
            raise PushError(f"הלקוח {custname} לא נמצא ב-Priority — בדקו את המספר בדף הבית")
        contacts = await run_in_threadpool(read_contacts, client, custname)
    except PriorityError as e:
        raise PushError(f"Priority: {e}")
    rules = mapping_of(options)
    settings = ef.normalize_settings(company.employee_settings)
    employees = (await db.execute(select(Employee).where(Employee.company_id == company.id).order_by(Employee.full_name))).scalars().all()

    by_key = {((c.get("NAME") or "").strip(), (c.get("FIRM") or "").strip()): c for c in contacts}
    by_email: dict = {}
    by_phone: dict = {}
    by_name: dict = {}
    for c in contacts:
        if c.get("EMAIL"):
            by_email.setdefault(c["EMAIL"].strip().lower(), c)
        for f in ("CELLPHONE", "PHONENUM", "OFFICEPHONE"):
            for k in phone_keys(c.get(f)):
                by_phone.setdefault(k, c)
        by_name.setdefault((c.get("NAME") or "").strip(), c)
    used: set = set()
    rows = []
    for e in employees:
        v = employee_values(e, settings)
        contact, how = None, ""
        pk = e.priority_key or {}
        if pk.get("custname") == custname and (pk.get("NAME"), pk.get("FIRM")) in by_key:
            contact, how = by_key[(pk["NAME"], pk["FIRM"])], "key"
        if contact is None and v["email"] and v["email"] in by_email:
            contact, how = by_email[v["email"]], "email"
        if contact is None:
            for k in phone_keys(v["mobile_phone"]) | phone_keys(v["work_phone"]):
                if k in by_phone:
                    contact, how = by_phone[k], "phone"
                    break
        if contact is None and v["full_name"] in by_name:
            contact, how = by_name[v["full_name"]], "name"
        if contact is not None and id(contact) in used:
            contact, how = None, ""           # two employees on one contact: the second one is created
        if contact is not None:
            used.add(id(contact))
        left = e.terminated_date is not None
        row = {"employee_id": str(e.id), "name": v["full_name"] or "—", "email": v["email"], "source": e.source or "manual",
               "match": how, "changes": [], "warnings": [], "terminated": left,
               "key": {"NAME": (contact.get("NAME") or "").strip(), "FIRM": (contact.get("FIRM") or "").strip()} if contact else None}
        desired = _desired(v, rules)
        if left:
            if contact and (contact.get("INACTIVE") or "") != "Y":
                row["action"] = "deactivate"
                row["changes"] = [{"field": "INACTIVE", "label": "לא פעיל", "old": "", "new": "Y"}]
            else:
                row["action"] = "none"
        elif contact is None:
            row["action"] = "create"
            row["changes"] = [{"field": f, "label": PRIORITY_FIELDS[f][0], "old": "", "new": val} for f, val in desired.items()]
            if not desired.get("EMAIL"):
                row["warnings"].append("אין דוא\"ל — לא ניתן יהיה לזהות את הפונה לפי מייל")
        else:
            modes = {r["field"]: r["mode"] for r in rules}
            for f, val in desired.items():
                cur = (contact.get(f) or "")
                cur = cur.strip() if isinstance(cur, str) else str(cur)
                if modes.get(f) == "empty" and cur:
                    continue
                if not _same(cur, val, f):
                    row["changes"].append({"field": f, "label": PRIORITY_FIELDS[f][0], "old": cur, "new": val})
            if (contact.get("INACTIVE") or "") == "Y":
                row["changes"].append({"field": "INACTIVE", "label": "לא פעיל", "old": "Y", "new": ""})
            row["action"] = "update" if row["changes"] else "unchanged"
            if how in ("phone", "name"):
                row["warnings"].append("זוהה לפי " + ("טלפון" if how == "phone" else "שם") + " — ודאו שזה אותו אדם")
        rows.append(row)
    only_priority = [{"NAME": c.get("NAME"), "EMAIL": c.get("EMAIL"), "CELLPHONE": c.get("CELLPHONE"), "inactive": c.get("INACTIVE") == "Y"}
                     for c in contacts if id(c) not in used]
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ("create", "update", "deactivate", "unchanged", "none")}
    return {"custname": custname, "customer": customer, "rows": rows, "only_in_priority": only_priority, "counts": counts,
            "rules": rules, "mock": client.is_mock, "demo": bool(tenant and tenant.mode == "demo")}


async def execute(db: AsyncSession, company: Company, client: PriorityAPIClient, options: dict, employee_ids: set,
                  user_name: str, trigger: str = "approved", tenant: Optional[M365Tenant] = None,
                  actions: tuple = ("create", "update", "deactivate")) -> M365PushRun:
    if tenant is not None and tenant.mode == "demo" and not client.is_mock:
        raise PushError("נתוני הדגמה לא נשלחים ל-Priority אמיתי")
    p = await plan(db, company, client, options, tenant)
    custname = p["custname"]
    from fastapi.concurrency import run_in_threadpool
    results, now = [], datetime.now(timezone.utc)
    created_names = []
    for row in p["rows"]:
        if row["employee_id"] not in employee_ids or row["action"] not in actions:
            continue
        fields = {c["field"]: c["new"] for c in row["changes"]}
        res = {"employee_id": row["employee_id"], "name": row["name"], "action": row["action"], "status": "ok", "message": ""}
        try:
            if row["action"] == "create":
                await run_in_threadpool(client.create_company_contact, custname, fields)
                created_names.append((row["employee_id"], fields.get("NAME"), fields.get("EMAIL")))
            else:
                try:
                    await run_in_threadpool(client.update_company_contact, custname, row["key"], fields)
                except PriorityError:
                    if "NAME" not in fields or len(fields) == 1:
                        raise
                    rest = {k: v for k, v in fields.items() if k != "NAME"}     # a rename refused: send the rest
                    await run_in_threadpool(client.update_company_contact, custname, row["key"], rest)
                    fields = rest
                    res["status"], res["message"] = "partial", "השם לא עודכן ב-Priority"
                emp = await db.get(Employee, row["employee_id"])
                if emp:
                    emp.priority_key = {"custname": custname, "NAME": fields.get("NAME") or row["key"]["NAME"], "FIRM": row["key"]["FIRM"]}
                    emp.priority_fields = {**(emp.priority_fields or {}), **fields}
                    emp.priority_synced_at = now
        except PriorityError as e:
            res["status"], res["message"] = "error", str(e)[:300]
        results.append(res)
    if created_names:            # the key of a new contact: read it back (FIRM is set by Priority)
        try:
            fresh = await run_in_threadpool(read_contacts, client, custname)
        except PriorityError:
            fresh = []
        for emp_id, name, email in created_names:
            c = next((c for c in fresh if email and (c.get("EMAIL") or "").lower() == (email or "").lower()), None) \
                or next((c for c in fresh if (c.get("NAME") or "").strip() == (name or "").strip()), None)
            emp = await db.get(Employee, emp_id)
            if emp:
                emp.priority_synced_at = now
                emp.priority_fields = {"NAME": name, "EMAIL": email}
                if c:
                    emp.priority_key = {"custname": custname, "NAME": (c.get("NAME") or "").strip(), "FIRM": (c.get("FIRM") or "").strip()}
    if any(r["status"] != "error" for r in results):
        try:
            client.invalidate_contacts_cache()
            from app.services.mail2priority import state
            state.bump_phonebook()
        except Exception:
            log.warning("m365 push: cache reset failed", exc_info=True)
    counts = {a: sum(1 for r in results if r["action"] == a and r["status"] != "error") for a in ("create", "update", "deactivate")}
    counts["error"] = sum(1 for r in results if r["status"] == "error")
    run = M365PushRun(company_id=company.id, custname=custname, trigger=trigger, user_name=user_name, counts=counts, rows=results)
    db.add(run)
    await db.commit()
    return run


async def auto_deactivate(db: AsyncSession, tenant: M365Tenant, client: PriorityAPIClient, options: dict) -> Optional[M365PushRun]:
    """Employees who left Microsoft 365 → INACTIVE in Priority, only when their contact was found by its key or e-mail
    (a termination typed by hand on the portal waits for an approval)."""
    if tenant.mode == "demo" and not client.is_mock:
        return None
    company = await db.get(Company, tenant.company_id)
    if not company or not ph.custname_of(company.portfolio_data):
        return None
    p = await plan(db, company, client, options, tenant)
    ids = {r["employee_id"] for r in p["rows"] if r["action"] == "deactivate" and r["match"] in ("key", "email") and r["source"] == "m365"}
    if not ids:
        return None
    return await execute(db, company, client, options, ids, "מערכת", trigger="auto-deactivate", tenant=tenant, actions=("deactivate",))
