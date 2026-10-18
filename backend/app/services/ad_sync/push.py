"""
A push of a company's AD (POST /api/integrations/ad/sync, the script of script.py) → ad_users → «עובדים».

Security: the token (Authorization: Bearer, or «sync_token» in the body for hand-made scripts) is looked up by its SHA-256;
one push a minute per company; the domain of the first push is pinned (another domain is refused — a leaked token is useless
elsewhere); every push records ip / host / domain / script version; nothing in the body is trusted beyond the user fields.

Employees (one field model with Priority — the same fields and the same approval as Microsoft 365, m365/employees_sync.py):
values go into the Priority-linked fields; what AD brings waits in employees.m365_pending until approved (the leaver's
status goes alone with auto_deactivate). With Microsoft 365 connected too, `primary` decides who owns an employee: the
secondary source only fills empty fields of the other's employees and adds none of its own (unless create_when_secondary).
"""
import hashlib
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ad_sync import AdSyncSource, AdUser
from app.models.company import Company
from app.models.employee import Employee
from app.services import employee_fields as ef
from app.services import home_autofill
from app.services.ad_sync.settings import excluded, normalize
from app.services.m365 import employees_sync as m365e

log = logging.getLogger(__name__)
MAX_USERS = 50000
FIELDS = ("sam", "upn", "display_name", "given_name", "surname", "mail", "mobile", "phone", "title", "department", "company",
          "office", "city", "employee_id", "manager", "dn")
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class PushError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def token_hash(token: str) -> str:
    return hashlib.sha256(token.strip().encode()).hexdigest()


def _dt(v) -> Optional[datetime]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _s(v, n: int = 255) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s[:n] or None


async def source_for(db: AsyncSession, token: str) -> AdSyncSource:
    if not token or len(token) < 20:
        raise PushError(401, "invalid token")
    src = (await db.execute(select(AdSyncSource).where(AdSyncSource.token_hash == token_hash(token)))).scalars().first()
    if src is None or not src.enabled:
        raise PushError(401, "invalid token")
    return src


async def store_users(db: AsyncSession, company_id, users: list, full: bool) -> dict:
    now = datetime.now(timezone.utc)
    existing = {u.object_guid: u for u in (await db.execute(select(AdUser).where(AdUser.company_id == company_id))).scalars().all()}
    seen, bad = set(), 0
    for raw in users:
        if not isinstance(raw, dict) or not GUID.match(str(raw.get("guid") or "")):
            bad += 1
            continue
        g = str(raw["guid"]).lower()
        if g in seen:
            continue
        seen.add(g)
        u = existing.get(g)
        if u is None:
            u = AdUser(company_id=company_id, object_guid=g)
            db.add(u)
        for f in FIELDS:
            setattr(u, "company_name" if f == "company" else f, _s(raw.get(f), 2000 if f == "dn" else 255))
        u.mobile, u.phone = _s(raw.get("mobile"), 80), _s(raw.get("phone"), 80)
        u.employee_id = _s(raw.get("employee_id"), 80)
        u.enabled = raw.get("enabled") is not False
        u.when_changed, u.last_logon = _dt(raw.get("when_changed")), _dt(raw.get("last_logon"))
        u.seen_at, u.deleted_at = now, None
    removed = 0
    if full:
        for g, u in existing.items():
            if g not in seen and u.deleted_at is None:
                u.deleted_at = now
                removed += 1
    await db.flush()
    return {"received": len(users), "users": len(seen), "invalid": bad, "removed": removed}


def values_of(u: AdUser) -> dict:
    """The employee values of an AD user (the built-in fields + the labels of m365.employees_sync.EXTRA)."""
    name = (u.display_name or " ".join(x for x in (u.given_name, u.surname) if x) or u.sam or "").strip()
    out = {"full_name": name, "email": (u.mail or "").strip().lower(), "mobile_phone": m365e.il_phone(u.mobile),
           "work_phone": m365e.il_phone(u.phone), "position": (u.title or "").strip(), "username": (u.upn or u.sam or "").strip(),
           "שם פרטי": (u.given_name or "").strip(), "שם משפחה": (u.surname or "").strip(), "מחלקה": (u.department or "").strip(),
           "מיקום משרד": (u.office or "").strip(), "מנהל/ת": (u.manager or "").strip(), "מספר עובד": (u.employee_id or "").strip(),
           "עיר": (u.city or "").strip()}
    out["שם באנגלית"] = name if re.fullmatch(r"[A-Za-z][A-Za-z .'\-]*", name or "") else ""
    return out


def is_person(u: AdUser, opts: dict) -> bool:
    if excluded(u.sam or "", opts):
        return False
    if opts["require_name"] and not (u.given_name or u.surname):
        return False
    if opts["require_mail"] and not u.mail:
        return False
    return True


async def apply_employees(db: AsyncSession, company: Company, opts: dict) -> dict:
    from app.models.m365 import M365Tenant
    from app.services.priority_sync.settings import load as load_priority
    primary = opts["primary"]
    if primary == "auto":
        has_m365 = (await db.execute(select(M365Tenant.id).where(M365Tenant.company_id == company.id).limit(1))).first() is not None
        primary = "m365" if has_m365 else "ad"
    settings = ef.normalize_settings(company.employee_settings)
    _row, popts = await load_priority(db)
    settings, extra_keys, schema_changed = m365e._ensure_fields(settings, {c: v["label"] for c, v in popts["fields"].items()})
    meaning = {m: ef.meaning_field(settings, m) for m in ("email", "mobile_phone", "work_phone")}
    from app.services import employee_proposals as prop
    pctx = prop.context(settings, popts)       # a Priority-linked employee: changes become proposals (Priority = main list)
    users = (await db.execute(select(AdUser).where(AdUser.company_id == company.id))).scalars().all()
    employees = (await db.execute(select(Employee).where(Employee.company_id == company.id))).scalars().all()
    # one person = one row (services/employee_identity.py): the AD id, then the M365 row of the same person (M365 keeps
    # the objectGUID of a user synced from AD), then e-mail / UPN / name of a row AD does not know yet
    from app.models.m365 import M365User
    by_ext = {e.ad_guid: e for e in employees if e.ad_guid}
    by_ext.update({e.external_id.lower(): e for e in employees if e.source == "ad" and e.external_id and e.external_id.lower() not in by_ext})
    by_m365 = {e.m365_id: e for e in employees if e.m365_id}
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company.id))).scalars().first()
    guid_to_m365 = {}
    if tenant:
        guid_to_m365 = {g: oid for oid, g in (await db.execute(select(M365User.object_id, M365User.on_prem_guid).where(
            M365User.tenant_ref == tenant.id, M365User.on_prem_guid.isnot(None)))).all()}
    by_email, by_user, by_name = {}, {}, {}
    for e in employees:
        if e.email:
            by_email.setdefault(e.email.strip().lower(), e)
        if e.username:
            by_user.setdefault(e.username.strip().lower(), e)
        if not e.external_id:
            by_name.setdefault((e.full_name or "").strip(), e)
    now = datetime.now(timezone.utc)
    from app.services import employee_identity as ident
    uses_priority = await ident.uses_priority(db, company)
    counts = {"created": 0, "updated": 0, "terminated": 0, "restored": 0, "unchanged": 0, "skipped": 0, "secondary": 0,
              "fields_added": int(schema_changed), "primary": primary}
    for u in users:
        person = is_person(u, opts)
        wanted = person and u.enabled and u.deleted_at is None
        v = values_of(u)
        guid = (u.object_guid or "").lower()
        emp = by_ext.get(guid) or by_m365.get(guid_to_m365.get(guid, ""))
        if emp is None and person:
            emp = (by_email.get(v["email"]) if v["email"] else None) or (by_user.get((u.upn or "").lower()) if u.upn else None) \
                or (by_email.get((u.upn or "").lower()) if u.upn else None) or by_name.get(v["full_name"])
            if emp is not None and emp.ad_guid and emp.ad_guid != guid:
                emp = None
        if not person:                               # service accounts, excluded names: never employees
            counts["skipped"] += 1
            continue
        # Microsoft 365 owns its people; a person already in Priority under another source (typed, Excel, from Priority) keeps
        # its values too — AD only fills empty fields (owner 2026-10-13)
        secondary = emp is not None and ((emp.source == "m365" and primary == "m365") or (emp.priority_linked and emp.source not in ("m365", "ad")))
        if emp is None:
            if not wanted or (primary == "m365" and not opts["create_when_secondary"]):
                continue
            emp = Employee(company_id=company.id, full_name=v["full_name"] or "—", extra_data={})
            db.add(emp)
            counts["created"] += 1
            created = True
        else:
            created = False
        before = (emp.full_name, emp.email, emp.mobile_phone, emp.work_phone, emp.position, emp.username, dict(emp.extra_data or {}),
                  emp.terminated_date)
        linked_before = {} if created else m365e._linked(emp, settings)
        shown = {} if created else prop.before(emp, pctx)
        was_core = not created and ident.is_core(emp, uses_priority)       # already on «עובדים»
        extra = dict(emp.extra_data or {})
        for k in ("full_name", "email", "mobile_phone", "work_phone", "position", "username"):
            if v[k] and (not secondary or not getattr(emp, k)):
                setattr(emp, k, v[k])
        for m, key in meaning.items():
            if key and key not in ef.BUILTIN_KEYS and v.get(m) and (not secondary or not extra.get(key)):
                extra[key] = v[m]
        for label, key in extra_keys.items():
            if v.get(label) and (not secondary or not extra.get(key)):
                extra[key] = v[label]
        emp.extra_data = extra
        diverted = prop.divert(emp, pctx, shown, "ad") if not created else []
        emp.ad_guid = guid
        if secondary:
            counts["secondary"] += 1                 # Microsoft 365 owns it: AD only filled empty fields
        else:
            emp.source, emp.external_id, emp.synced_at = "ad", u.object_guid, now
            if wanted and emp.terminated_date is not None:
                emp.terminated_date = None
                counts["restored"] += 1
            elif not wanted and person and emp.terminated_date is None:
                emp.terminated_date = u.deleted_at or now
                counts["terminated"] += 1
        after = (emp.full_name, emp.email, emp.mobile_phone, emp.work_phone, emp.position, emp.username, dict(emp.extra_data or {}),
                 emp.terminated_date)
        if created:
            m365e._pend(emp, new=True)
        else:
            changed_cols = [c for c, val in m365e._linked(emp, settings).items() if linked_before.get(c, "") != val]
            status_changed = before[7] != emp.terminated_date
            if m365e.settle(emp, was_core, "ad", changed_cols, status_changed, bool(opts["auto_deactivate"]), diverted):
                counts["waiting_priority"] = counts.get("waiting_priority", 0) + 1
            counts["unchanged" if after == before else "updated"] += 1
    if schema_changed:
        company.employee_settings = settings
    await db.flush()
    from app.services.employee_identity import merge_duplicates
    counts.update(await merge_duplicates(db, company))      # pairs from before 2026-10-13
    return counts


async def handle(db: AsyncSession, src: AdSyncSource, payload: dict, ip: Optional[str]) -> dict:
    opts = normalize(src.options)
    users = payload.get("users")
    if not isinstance(users, list):
        raise PushError(422, "users must be a list")
    if len(users) > MAX_USERS:
        raise PushError(413, f"too many users (max {MAX_USERS})")
    domain = _s(payload.get("domain"), 255)
    now = datetime.now(timezone.utc)
    src.last_ip, src.last_host, src.last_domain = _s(ip, 64), _s(payload.get("host"), 255), domain
    src.script_version = _s(payload.get("version"), 20)
    if opts["pin_domain"] and domain:
        if src.pinned_domain and src.pinned_domain.lower() != domain.lower():
            src.last_error, src.last_error_at = f"נדחה: הדומיין {domain} שונה מהדומיין המוצמד {src.pinned_domain}", now
            await db.commit()
            raise PushError(409, f"this token belongs to the domain {src.pinned_domain}")
        if not src.pinned_domain:
            src.pinned_domain = domain
    company = await db.get(Company, src.company_id)
    env = home_autofill.clean_env(payload.get("environment"))
    if env is not None:                          # the script sends it on the first push and then only when it changed
        src.environment, src.environment_at = env, now
    stored = await store_users(db, src.company_id, users, payload.get("full") is not False)
    emp = await apply_employees(db, company, opts)
    src.last_push_at, src.last_counts, src.last_error = now, {**stored, "employees": emp}, None
    want_env, counts = src.environment is None or src.environment_at is None, src.last_counts
    if opts["fill_home"]:
        try:
            async with db.begin_nested():
                home = await home_autofill.run(db, company, ("ad",))
            src.last_counts = {**counts, "home": home}
        except Exception:                        # the page is a bonus — never fail the push for it
            log.exception("ad home autofill failed")
    await db.commit()
    return {"ok": True, "users": stored["users"], "removed": stored["removed"], "invalid": stored["invalid"],
            "employees": {k: emp[k] for k in ("created", "updated", "terminated", "restored")},
            "want_environment": want_env}
