"""
Sync of one tenant into the local copy (m365_users / m365_skus / m365_subscriptions), docs/m365/README.md.

Parts (each can fail on its own — a missing permission or a tenant without Entra ID P1 — and is then noted, the rest goes on):
  organization   name, verified domains
  licenses       /subscribedSkus (bought / used per product) + /directory/subscriptions (renewal / end date, trial)
  users          /users with manager, licenses, phones, job…; users gone from the tenant get deleted_at
  sign-in        /users?$select=signInActivity                     (AuditLog.Read.All + Entra ID P1)
  mfa            /reports/authenticationMethods/userRegistrationDetails, or the methods of each user ($batch)
  per-user mfa   beta /users/{id}/authentication/requirements      (legacy per-user MFA state)
  admins         /directoryRoles with members
  security       security defaults, Conditional Access policies that require MFA (Policy.Read.All, P1)
  reports        activity per service, mailbox and OneDrive usage   (Reports.Read.All; names may be concealed)
Then the users go to the company's employees (employees_sync) and the tenant summary is computed.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.m365 import M365Daily, M365Device, M365Event, M365Sku, M365Subscription, M365SyncRun, M365Tenant, M365User
from app.services import home_autofill
from app.services.m365 import security as security_mod
from app.services.m365 import skus as sk
from app.services.m365.graph import GraphError

log = logging.getLogger(__name__)

USER_SELECT = ("id,displayName,givenName,surname,mail,userPrincipalName,mobilePhone,businessPhones,faxNumber,jobTitle,department,"
               "officeLocation,companyName,employeeId,city,country,streetAddress,usageLocation,preferredLanguage,accountEnabled,"
               "userType,createdDateTime,lastPasswordChangeDateTime,onPremisesSyncEnabled,onPremisesImmutableId,assignedLicenses")
METHOD_KIND = {
    "microsoftAuthenticatorAuthenticationMethod": "authenticator", "phoneAuthenticationMethod": "phone",
    "fido2AuthenticationMethod": "fido2", "windowsHelloForBusinessAuthenticationMethod": "hello",
    "softwareOathAuthenticationMethod": "otp", "platformCredentialAuthenticationMethod": "passkey",
    "temporaryAccessPassAuthenticationMethod": "tap", "emailAuthenticationMethod": "email",
}
REPORT_METHOD = {  # userRegistrationDetails.methodsRegistered → our kinds
    "microsoftAuthenticatorPush": "authenticator", "microsoftAuthenticatorPasswordless": "authenticator", "softwareOneTimePasscode": "otp",
    "hardwareOneTimePasscode": "otp", "mobilePhone": "phone", "alternateMobilePhone": "phone", "officePhone": "phone",
    "fido2SecurityKey": "fido2", "windowsHelloForBusiness": "hello", "passKeyDeviceBound": "passkey",
    "passKeyDeviceBoundAuthenticator": "passkey", "email": "email", "temporaryAccessPass": "tap",
}
MFA_KINDS = {"authenticator", "phone", "fido2", "hello", "otp", "passkey"}
ACTIVE_SUB = ("Enabled", "Warning")
ORG_SELECT = ("id,displayName,verifiedDomains,createdDateTime,countryLetterCode,street,city,state,postalCode,businessPhones,"
              "technicalNotificationMails,onPremisesSyncEnabled,onPremisesLastSyncDateTime")


def ts(v: Any) -> Optional[datetime]:
    """Graph / report date → aware UTC datetime (fractions of up to 7 digits, Z or ±hh:mm, or a bare date)."""
    if not v:
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})?", s)
    if not m:
        return None
    d = datetime.fromisoformat(m.group(1))
    if m.group(2):
        d = d.replace(microsecond=int((m.group(2) + "000000")[:6]))
    zone = m.group(3)
    if zone and zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        d = d.replace(tzinfo=timezone(sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6]))))
    else:
        d = d.replace(tzinfo=timezone.utc)
    if d.year < 1950:          # Graph / reports use 0001-01-01 for "never"
        return None
    return d.astimezone(timezone.utc)


def _int(v: Any) -> int:
    try:
        return int(float(str(v).strip() or 0))
    except (TypeError, ValueError):
        return 0


def _note(notes: list, part: str, e: Exception) -> None:
    msg = str(e)
    if isinstance(e, GraphError) and e.status == 403:
        msg = f"אין הרשאה או שהטננט ללא רישוי מתאים ({msg[:160]})"
    notes.append({"part": part, "message": msg[:300]})


def concealed(rows: list[dict], key: str) -> bool:
    """Usage reports with hidden user names (Microsoft 365 admin center → Settings → Org settings → Reports)."""
    vals = [r.get(key) or "" for r in rows if r.get(key)]
    return bool(vals) and not any("@" in v for v in vals)


async def run(db: AsyncSession, tenant: M365Tenant, graph, trigger: str, options: dict) -> M365SyncRun:
    rec = M365SyncRun(tenant_ref=tenant.id, trigger=trigger, status="running", counts={}, notes=[])
    db.add(rec)
    await db.commit()
    notes: list = []
    caps: dict = {}
    now = datetime.now(timezone.utc)
    try:
        await graph.token()
        tenant.granted_roles = list(getattr(graph, "roles", []) or [])

        # organization
        try:
            org = ((await graph.get("/v1.0/organization", {"$select": ORG_SELECT})) or {}).get("value") or [{}]
            org = org[0]
            tenant.display_name = org.get("displayName") or tenant.display_name
            doms = [d.get("name") for d in org.get("verifiedDomains") or [] if d.get("name")]
            tenant.domains = doms
            tenant.default_domain = next((d.get("name") for d in org.get("verifiedDomains") or [] if d.get("isDefault")), doms[0] if doms else None)
            tenant.organization = home_autofill.clean_org(org)
        except GraphError as e:
            _note(notes, "organization", e)

        # licenses
        sku_rows: dict = {}
        try:
            skus = await graph.get_all("/v1.0/subscribedSkus")
            existing = {s.sku_id: s for s in (await db.execute(select(M365Sku).where(M365Sku.tenant_ref == tenant.id))).scalars().all()}
            for s in skus:
                row = existing.pop(s["skuId"], None) or M365Sku(tenant_ref=tenant.id, sku_id=s["skuId"])
                pre = s.get("prepaidUnits") or {}
                row.part_number = s.get("skuPartNumber")
                row.name = sk.name_of(row.part_number)
                row.free = sk.is_free(row.part_number)
                row.status = s.get("capabilityStatus")
                row.enabled_units, row.warning_units = _int(pre.get("enabled")), _int(pre.get("warning"))
                row.suspended_units, row.consumed_units = _int(pre.get("suspended")), _int(s.get("consumedUnits"))
                row.applies_to = s.get("appliesTo")
                db.add(row)
                sku_rows[row.sku_id] = row
            for gone in existing.values():
                await db.delete(gone)
            caps["licenses"] = True
        except GraphError as e:
            caps["licenses"] = False
            _note(notes, "licenses", e)
        for sr in sku_rows.values():          # recomputed from the subscriptions below (a renewal can move later)
            sr.next_date = None
        try:
            subs = await graph.get_all("/v1.0/directory/subscriptions")
            existing = {s.sub_id: s for s in (await db.execute(select(M365Subscription).where(M365Subscription.tenant_ref == tenant.id))).scalars().all()}
            for s in subs:
                row = existing.pop(s["id"], None) or M365Subscription(tenant_ref=tenant.id, sub_id=s["id"])
                row.sku_id, row.part_number = s.get("skuId"), s.get("skuPartNumber")
                row.name = sk.name_of(row.part_number)
                row.commerce_id = (s.get("commerceSubscriptionId") or "").lower() or None     # C-Data reconcile tries it first (cdata/reconcile.py)
                row.status, row.total, row.trial = s.get("status"), _int(s.get("totalLicenses")), bool(s.get("isTrial"))
                row.created, row.next_date = ts(s.get("createdDateTime")), ts(s.get("nextLifecycleDateTime"))
                db.add(row)
                sr = sku_rows.get(row.sku_id)
                if sr and row.next_date and row.status in ACTIVE_SUB and (sr.next_date is None or row.next_date < sr.next_date):
                    sr.next_date = row.next_date
            for gone in existing.values():
                await db.delete(gone)
            caps["subscriptions"] = True
        except GraphError as e:
            caps["subscriptions"] = False
            _note(notes, "subscriptions", e)

        # users
        try:
            users = await graph.get_all("/v1.0/users", {"$select": USER_SELECT, "$expand": "manager($select=displayName)", "$top": "100"})
        except GraphError as e:
            if e.status != 400:
                raise
            users = await graph.get_all("/v1.0/users", {"$select": USER_SELECT, "$top": "999"})
            _note(notes, "managers", e)

        sign_in: dict = {}
        try:
            for u in await graph.get_all("/v1.0/users", {"$select": "id,signInActivity", "$top": "500"}):
                a = u.get("signInActivity") or {}
                sign_in[u["id"]] = ts(a.get("lastSignInDateTime")) or ts(a.get("lastNonInteractiveSignInDateTime"))
            caps["sign_in"] = True
        except GraphError as e:
            caps["sign_in"] = False
            _note(notes, "sign_in", e)

        reg: dict = {}
        try:
            for r in await graph.get_all("/v1.0/reports/authenticationMethods/userRegistrationDetails"):
                reg[r["id"]] = r
            caps["mfa_report"] = True
        except GraphError as e:
            caps["mfa_report"] = False
            _note(notes, "mfa_report", e)
        people = [u for u in users if u.get("userType") != "Guest" and u.get("accountEnabled")]
        methods: dict = {}
        if not caps["mfa_report"]:
            try:
                res = await graph.batch_get([f"/users/{u['id']}/authentication/methods" for u in people[:2000]])
                for path, (status, body) in res.items():
                    if status == 200:
                        uid = path.split("/")[2]
                        methods[uid] = sorted({METHOD_KIND.get((m.get("@odata.type") or "").split(".")[-1], "") for m in (body or {}).get("value", [])} - {""})
                caps["mfa_methods"] = bool(methods)
                if not methods and res:
                    notes.append({"part": "mfa_methods", "message": "אין הרשאה UserAuthenticationMethod.Read.All"})
            except GraphError as e:
                caps["mfa_methods"] = False
                _note(notes, "mfa_methods", e)
        per_user: dict = {}
        try:
            res = await graph.batch_get([f"/users/{u['id']}/authentication/requirements" for u in people[:2000]], version="beta")
            for path, (status, body) in res.items():
                if status == 200:
                    per_user[path.split("/")[2]] = (body or {}).get("perUserMfaState")
            caps["per_user_mfa"] = bool(per_user)
        except GraphError as e:
            caps["per_user_mfa"] = False
            _note(notes, "per_user_mfa", e)

        roles: dict = {}
        try:
            for r in await graph.get_all("/v1.0/directoryRoles", {"$expand": "members($select=id)"}):
                for m in r.get("members") or []:
                    roles.setdefault(m.get("id"), []).append(r.get("displayName"))
            caps["admins"] = True
        except GraphError as e:
            caps["admins"] = False
            _note(notes, "admins", e)

        security: dict = {"security_defaults": None, "ca_policies": [], "ca_mfa_all": False}
        try:
            security["security_defaults"] = bool((await graph.get("/v1.0/policies/identitySecurityDefaultsEnforcementPolicy") or {}).get("isEnabled"))
            caps["security_defaults"] = True
        except GraphError as e:
            caps["security_defaults"] = False
            _note(notes, "security_defaults", e)
        try:
            for p in await graph.get_all("/v1.0/identity/conditionalAccess/policies"):
                controls = ((p.get("grantControls") or {}).get("builtInControls") or [])
                inc = ((p.get("conditions") or {}).get("users") or {}).get("includeUsers") or []
                item = {"name": p.get("displayName"), "state": p.get("state"), "mfa": "mfa" in controls or bool((p.get("grantControls") or {}).get("authenticationStrength")),
                        "all_users": "All" in inc}
                security["ca_policies"].append(item)
                if item["mfa"] and item["all_users"] and item["state"] == "enabled":
                    security["ca_mfa_all"] = True
            caps["ca"] = True
        except GraphError as e:
            caps["ca"] = False
            _note(notes, "conditional_access", e)

        activity, mailbox, onedrive = {}, {}, {}
        try:
            rows = await graph.report_csv("getOffice365ActiveUserDetail", "D30")
            caps["reports_concealed"] = concealed(rows, "User Principal Name")
            for r in rows:
                activity[(r.get("User Principal Name") or "").lower()] = {
                    k: (ts(r.get(f"{v} Last Activity Date")) or None) for k, v in
                    (("exchange", "Exchange"), ("onedrive", "OneDrive"), ("sharepoint", "SharePoint"), ("teams", "Teams"))}
            for r in await graph.report_csv("getMailboxUsageDetail", "D7"):
                mailbox[(r.get("User Principal Name") or "").lower()] = {
                    "used": _int(r.get("Storage Used (Byte)")), "quota": _int(r.get("Prohibit Send/Receive Quota (Byte)")),
                    "items": _int(r.get("Item Count")), "type": r.get("Recipient Type") or "", "last": r.get("Last Activity Date") or ""}
            for r in await graph.report_csv("getOneDriveUsageAccountDetail", "D7"):
                onedrive[(r.get("Owner Principal Name") or "").lower()] = {
                    "used": _int(r.get("Storage Used (Byte)")), "allocated": _int(r.get("Storage Allocated (Byte)")),
                    "files": _int(r.get("File Count")), "last": r.get("Last Activity Date") or ""}
            caps["reports"] = True
            if caps["reports_concealed"]:
                notes.append({"part": "reports", "message": "שמות המשתמשים בדוחות מוסתרים — בטלו את ההסתרה במרכז הניהול של Microsoft 365 (Settings → Org settings → Reports)"})
        except GraphError as e:
            caps["reports"] = False
            _note(notes, "reports", e)

        paid = {s.sku_id for s in sku_rows.values() if not s.free}
        existing_users = {u.object_id: u for u in (await db.execute(select(M365User).where(M365User.tenant_ref == tenant.id))).scalars().all()}
        seen = set()
        events: list = []
        for u in users:
            uid = u["id"]
            seen.add(uid)
            row = existing_users.get(uid) or M365User(tenant_ref=tenant.id, object_id=uid)
            if tenant.last_sync_at and uid in existing_users and u.get("accountEnabled"):    # a role added since the last sync
                for role in sorted(set(roles.get(uid, [])) - set(row.admin_roles or [])):
                    events.append(security_mod.ev("admin_added", f"role:{uid}:{role}:{now.date()}", "high",
                                                  f"{u.get('displayName') or u.get('userPrincipalName')} קיבל/ה תפקיד ניהול: {role}",
                                                  u.get("userPrincipalName"), now, role=role))
            upn = (u.get("userPrincipalName") or "")
            row.upn, row.mail = upn, u.get("mail")
            row.display_name, row.given_name, row.surname = u.get("displayName"), u.get("givenName"), u.get("surname")
            row.job_title, row.department, row.office = u.get("jobTitle"), u.get("department"), u.get("officeLocation")
            row.company_name, row.employee_no = u.get("companyName"), u.get("employeeId")
            row.mobile_phone, row.business_phones, row.fax = u.get("mobilePhone"), list(u.get("businessPhones") or []), u.get("faxNumber")
            row.city, row.country, row.street = u.get("city"), u.get("country"), u.get("streetAddress")
            row.usage_location, row.language = u.get("usageLocation"), u.get("preferredLanguage")
            row.manager = (u.get("manager") or {}).get("displayName")
            row.enabled, row.user_type = u.get("accountEnabled"), u.get("userType")
            row.created, row.password_changed = ts(u.get("createdDateTime")), ts(u.get("lastPasswordChangeDateTime"))
            row.on_prem_sync = u.get("onPremisesSyncEnabled")
            from app.services.employee_identity import guid_from_immutable
            row.on_prem_guid = guid_from_immutable(u.get("onPremisesImmutableId"))   # the same person in the company's AD
            row.licenses = [l.get("skuId") for l in u.get("assignedLicenses") or [] if l.get("skuId")]
            row.admin_roles = sorted(set(roles.get(uid, [])))
            if caps.get("sign_in"):
                row.last_sign_in = sign_in.get(uid)
            key = upn.lower()
            if caps.get("reports") and not caps.get("reports_concealed"):
                row.last_activity = {k: v.isoformat() if v else None for k, v in (activity.get(key) or {}).items()}
                row.mailbox, row.onedrive = mailbox.get(key) or {}, onedrive.get(key) or {}
            mtype = (row.mailbox or {}).get("type", "").lower()
            if row.user_type == "Guest" or "#ext#" in key:
                row.kind = "guest"
            elif "shared" in mtype:
                row.kind = "shared"
            elif "room" in mtype or "equipment" in mtype:
                row.kind = "room"
            elif not caps.get("licenses"):        # the licences could not be read: never turn everyone into "unlicensed"
                row.kind = row.kind if row.kind in ("person", "unlicensed") else ("person" if row.licenses else "unlicensed")
            elif any(l in paid for l in row.licenses):
                row.kind = "person"
            else:
                row.kind = "unlicensed"
            r = reg.get(uid)
            if r:
                kinds = sorted({REPORT_METHOD.get(m, m) for m in r.get("methodsRegistered") or []})
                mfa = {"registered": bool(r.get("isMfaRegistered")), "capable": bool(r.get("isMfaCapable")), "methods": kinds,
                       "default": r.get("defaultMfaMethod") or r.get("userPreferredMethodForSecondaryAuthentication"), "source": "report"}
            elif uid in methods:
                kinds = methods[uid]
                mfa = {"registered": bool(set(kinds) & MFA_KINDS), "methods": kinds, "source": "methods"}
            else:
                mfa = {"registered": None, "methods": [], "source": "none"}
            mfa["per_user"] = per_user.get(uid)
            enforced = bool(security["security_defaults"]) or security["ca_mfa_all"] or per_user.get(uid) in ("enforced", "enabled")
            mfa["enforced"] = enforced
            mfa["status"] = ("unknown" if mfa["registered"] is None else "protected" if mfa["registered"] and enforced
                             else "registered" if mfa["registered"] else "missing")
            row.mfa = mfa
            row.deleted_at = None
            db.add(row)
        for uid, row in existing_users.items():
            if uid not in seen and row.deleted_at is None:
                row.deleted_at = now
                row.enabled = False
        await db.flush()

        allowed = (tenant.options or {}).get("allowed_countries") or options.get("allowed_countries")
        extra, sec_events, devices = await security_mod.collect(graph, tenant, users, roles, tenant.domains or [],
                                                                {**options, "allowed_countries": allowed}, notes, caps, now)
        security.update(extra)
        tenant.security = security
        tenant.capabilities = caps
        await save_events(db, tenant, events + sec_events, now)
        if devices is not None:
            await save_devices(db, tenant, devices)
        all_users = (await db.execute(select(M365User).where(M365User.tenant_ref == tenant.id))).scalars().all()
        subs_all = (await db.execute(select(M365Subscription).where(M365Subscription.tenant_ref == tenant.id))).scalars().all()
        dev_all = (await db.execute(select(M365Device).where(M365Device.tenant_ref == tenant.id))).scalars().all()
        ev_recent = (await db.execute(select(M365Event).where(M365Event.tenant_ref == tenant.id,
                                                              M365Event.last_seen >= now - timedelta(days=30)))).scalars().all()
        summ = summarize(all_users, list(sku_rows.values()), subs_all, caps)
        summ.update(security_counts(security, dev_all, ev_recent, now))
        tenant.summary = summ
        tenant.status = "ok"
        from app.services.m365 import findings as fnd
        found = fnd.compute(tenant, all_users, list(sku_rows.values()), subs_all, dev_all, ev_recent, now)
        tenant.summary = {**summ, "health": fnd.health(found)}
        await save_daily(db, tenant, now)

        from app.services.m365 import employees_sync
        if caps.get("licenses"):
            emp = await employees_sync.sync_company(db, tenant, options)
        else:       # without the licences every member would look like "left" — the employees wait for the next good sync
            emp = {"skipped": "הרישיונות לא נקראו — העובדים לא עודכנו בסנכרון הזה"}
            notes.append({"part": "employees", "message": emp["skipped"]})

        rec.counts = {"users": len(users), "skus": len(sku_rows), "employees": emp}
        if options.get("fill_home", True) and tenant.mode != "demo":       # «דף הבית»: domains, address, licenses…
            from app.models.company import Company
            try:
                company = await db.get(Company, tenant.company_id)
                async with db.begin_nested():
                    home = await home_autofill.run(db, company, ("m365",))
                rec.counts = {**rec.counts, "home": home}
            except Exception as e:      # the page is a bonus — never fail the sync for it
                log.exception("m365 home autofill failed")
                _note(notes, "home", e)
        rec.notes = notes
        rec.status = "partial" if notes else "ok"
        tenant.status = "ok"
        tenant.last_error = None
    except GraphError as e:
        await db.rollback()
        rec = await db.get(M365SyncRun, rec.id)
        tenant = await db.get(M365Tenant, tenant.id)
        rec.status, rec.error, rec.notes = "error", str(e), notes
        tenant.status = "revoked" if e.state == "revoked" else "error"
        tenant.last_error = str(e)
    except Exception as e:      # never leave the run "running"
        log.exception("m365 sync failed")
        await db.rollback()
        rec = await db.get(M365SyncRun, rec.id)
        tenant = await db.get(M365Tenant, tenant.id)
        rec.status, rec.error = "error", f"{type(e).__name__}: {e}"[:500]
        tenant.status, tenant.last_error = "error", rec.error
    rec.finished_at = datetime.now(timezone.utc)
    tenant.last_sync_at = rec.finished_at
    tenant.last_sync_status = rec.status
    await db.commit()
    return rec


def last_seen(u: M365User) -> Optional[datetime]:
    """The latest of the last sign-in and the last activity in any service."""
    dates = [u.last_sign_in] + [ts(v) for v in (u.last_activity or {}).values() if v]
    dates = [d for d in dates if d]
    return max(dates) if dates else None


def summarize(users: list, skus: list, subs: list, caps: dict) -> dict:
    now = datetime.now(timezone.utc)
    live = [u for u in users if u.deleted_at is None]
    people = [u for u in live if u.kind == "person"]
    active_people = [u for u in people if u.enabled]
    paid = [s for s in skus if not s.free]
    known_activity = caps.get("sign_in") or (caps.get("reports") and not caps.get("reports_concealed"))
    inactive = [u for u in active_people if known_activity and ((last_seen(u) or datetime(2000, 1, 1, tzinfo=timezone.utc)) < now - timedelta(days=30))]
    no_mfa = [u for u in active_people if (u.mfa or {}).get("status") == "missing"]
    admins = [u for u in live if u.admin_roles and u.enabled]
    near_quota = [u for u in live if (u.mailbox or {}).get("quota") and u.mailbox.get("used", 0) >= 0.9 * u.mailbox["quota"]]
    exp30 = [s for s in subs if s.next_date and s.status in ACTIVE_SUB and s.next_date <= now + timedelta(days=30)]
    next_renewal = min((s.next_date for s in subs if s.next_date and s.status in ACTIVE_SUB), default=None)
    return {
        "users": len([u for u in live if u.kind != "guest"]), "people": len(people), "enabled": len(active_people),
        "disabled_licensed": len([u for u in people if not u.enabled]),
        "unlicensed": len([u for u in live if u.kind == "unlicensed"]), "shared": len([u for u in live if u.kind == "shared"]),
        "rooms": len([u for u in live if u.kind == "room"]), "guests": len([u for u in live if u.kind == "guest"]),
        "mfa_missing": len(no_mfa), "mfa_protected": len([u for u in active_people if (u.mfa or {}).get("status") == "protected"]),
        "mfa_known": any((u.mfa or {}).get("status") != "unknown" for u in active_people),
        "mfa_unknown": len([u for u in active_people if (u.mfa or {}).get("status", "unknown") == "unknown"]),
        "admins": len(admins), "admins_no_mfa": len([u for u in admins if (u.mfa or {}).get("status") in ("missing",)]),
        "inactive_30": len(inactive) if known_activity else None,
        "licenses_total": sum(s.enabled_units for s in paid), "licenses_used": sum(s.consumed_units for s in paid),
        "licenses_free": sum(max(0, s.enabled_units - s.consumed_units) for s in paid),
        "licenses_warning": sum(s.warning_units + s.suspended_units for s in paid),
        "expiring_30": len(exp30), "next_renewal": next_renewal.isoformat() if next_renewal else None,
        "expired": len([s for s in subs if s.status in ("Suspended", "LockedOut")]),
        "in_grace": len([s for s in subs if s.status == "Warning"]),
        "mailbox_near_quota": len(near_quota),
        "deleted": len([u for u in users if u.deleted_at is not None]),
    }


EVENT_KEEP_DAYS = 180


async def save_events(db: AsyncSession, tenant: M365Tenant, events: list[dict], now: datetime) -> int:
    """Upsert by key (first_seen stays, last_seen / details refresh); events older than EVENT_KEEP_DAYS are removed."""
    from sqlalchemy import delete
    existing = {e.key: e for e in (await db.execute(select(M365Event).where(M365Event.tenant_ref == tenant.id))).scalars().all()}
    new = 0
    for e in {x["key"]: x for x in events}.values():
        row = existing.get(e["key"])
        if row is None:
            row = M365Event(tenant_ref=tenant.id, key=e["key"], first_seen=now)
            db.add(row)
            new += 1
        row.kind, row.severity, row.title, row.user_upn = e["kind"], e["severity"], e["title"], e.get("user_upn")
        row.details, row.occurred_at, row.last_seen = e.get("details") or {}, e.get("occurred_at") or row.occurred_at, now
    await db.execute(delete(M365Event).where(M365Event.tenant_ref == tenant.id, M365Event.last_seen < now - timedelta(days=EVENT_KEEP_DAYS)))
    await db.flush()
    return new


async def save_devices(db: AsyncSession, tenant: M365Tenant, devices: list[dict]) -> None:
    existing = {d.device_id: d for d in (await db.execute(select(M365Device).where(M365Device.tenant_ref == tenant.id))).scalars().all()}
    seen = set()
    for d in devices:
        seen.add(d["device_id"])
        row = existing.get(d["device_id"]) or M365Device(tenant_ref=tenant.id, device_id=d["device_id"])
        for k, v in d.items():
            if k != "device_id":
                setattr(row, k, (v[:250] if isinstance(v, str) else v))
        db.add(row)
    for did, row in existing.items():
        if did not in seen:
            await db.delete(row)
    await db.flush()


def security_counts(security: dict, devices: list, events: list, now: datetime) -> dict:
    week = [e for e in events if (e.occurred_at or e.first_seen) and (e.occurred_at or e.first_seen) >= now - timedelta(days=7)]
    ss = security.get("secure_score") or {}
    si = security.get("signins") or {}
    return {
        "secure_pct": ss.get("pct"), "risky_users": len(security.get("risky_users") or []),
        "defender_open": (security.get("defender") or {}).get("open", 0) if security.get("defender") else None,
        "events_7d": len(week), "events_high_7d": len([e for e in week if e.severity == "high"]),
        "signins_failed": si.get("failed"), "signins_foreign": si.get("foreign_success"), "legacy_signins": si.get("legacy"),
        "forward_rules": len([r for r in security.get("mail_rules") or [] if r.get("kind") == "forward"]),
        "risky_apps": len([a for a in security.get("apps") or [] if not a.get("verified")]),
        "devices": len(devices), "devices_noncompliant": len([d for d in devices if d.compliance == "noncompliant"]),
        "service_issues": len(security.get("service_issues") or []),
    }


async def save_daily(db: AsyncSession, tenant: M365Tenant, now: datetime) -> None:
    """One snapshot per Israel date (the last sync of the day wins) — the trends of the customer's page."""
    from zoneinfo import ZoneInfo
    s = tenant.summary or {}
    local = now.astimezone(ZoneInfo("Asia/Jerusalem")).date()
    day = datetime(local.year, local.month, local.day, tzinfo=timezone.utc)
    enabled = s.get("enabled") or 0
    metrics = {k: s.get(k) for k in ("users", "enabled", "mfa_missing", "mfa_protected", "admins", "admins_no_mfa", "licenses_total",
                                      "licenses_used", "licenses_free", "inactive_30", "secure_pct", "events_7d", "events_high_7d",
                                      "signins_failed", "signins_foreign", "devices", "devices_noncompliant", "guests")}
    metrics["mfa_pct"] = round(100 * (enabled - (s.get("mfa_missing") or 0)) / enabled) if enabled and s.get("mfa_known") else None
    metrics["health"] = (s.get("health") or {}).get("score")
    row = (await db.execute(select(M365Daily).where(M365Daily.tenant_ref == tenant.id, M365Daily.day == day))).scalars().first()
    if row is None:
        row = M365Daily(tenant_ref=tenant.id, day=day)
        db.add(row)
    row.metrics = metrics
    await db.flush()
