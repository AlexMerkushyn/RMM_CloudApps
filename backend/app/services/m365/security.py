"""
Security signals of a tenant (docs/m365/SECURITY.md) — read-only, every part on its own: a missing permission or
licence (Entra ID P1 / P2, Defender, Intune) is noted in the sync run and the part's capability is False; the rest goes on.

  secure_score     /security/secureScores + secureScoreControlProfiles      SecurityEvents.Read.All
  risky_users      /identityProtection/riskyUsers                          IdentityRiskyUser.Read.All (P2 for details)
  risk_detections  /identityProtection/riskDetections                      IdentityRiskEvent.Read.All (P2)
  sign_ins         /auditLogs/signIns (last N days): foreign countries, impossible travel, failures, password spray,
                   legacy authentication, risky sign-ins                   AuditLog.Read.All + P1
  audit            /auditLogs/directoryAudits: admin roles, consents, CA changes, credentials, federation
  defender         /security/alerts_v2                                     SecurityAlert.Read.All
  mail_rules       inbox rules of each mailbox: forwarding outside, hiding rules   MailboxSettings.Read
  app_consents     /oauth2PermissionGrants of non-Microsoft apps with risky scopes  Directory.Read.All
  service_health   /admin/serviceAnnouncement/issues (open)                ServiceHealth.Read.All
  devices          /deviceManagement/managedDevices                        DeviceManagementManagedDevices.Read.All

`collect` returns the `security` additions and the events (`m365_events` rows, deduped by key) of this sync.
"""
import logging
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.services.m365.graph import GraphError

log = logging.getLogger(__name__)

MS_TENANT = "f8cdef31-a31e-4b4a-93e4-5f571e91255a"      # apps published by Microsoft itself
LEGACY_CLIENTS = {"Exchange ActiveSync", "IMAP4", "POP3", "Authenticated SMTP", "SMTP", "MAPI Over HTTP", "Exchange Web Services",
                  "AutoDiscover", "Offline Address Book", "Outlook Anywhere (RPC over HTTP)", "Other clients", "Exchange Online PowerShell",
                  "Reporting Web Services", "Universal Outlook"}
# sign-in "errors" that are only interrupts (MFA prompt, keep me signed in…), not failures
INTERRUPTS = {50058, 50140, 50074, 50076, 50079, 50072, 50097, 50125, 50129, 50133, 50173, 81010, 81012, 70044, 700082, 16000, 16001, 50199, 9002341}
RISKY_SCOPES = {"Mail.Read", "Mail.ReadWrite", "Mail.Send", "Mail.ReadBasic", "MailboxSettings.ReadWrite", "Files.Read.All", "Files.ReadWrite.All",
                "Sites.Read.All", "Sites.ReadWrite.All", "Contacts.ReadWrite", "Directory.ReadWrite.All", "User.ReadWrite.All",
                "full_access_as_user", "EWS.AccessAsUser.All", "Calendars.ReadWrite", "Notes.ReadWrite.All", "Directory.AccessAsUser.All"}
NOTABLE_AUDIT = {   # activityDisplayName → severity
    "Add member to role": "high", "Add eligible member to role": "high", "Add scoped member to role": "high",
    "Set domain authentication": "high", "Set federation settings on domain": "high", "Add unverified domain": "low",
    "Consent to application": "medium", "Add delegated permission grant": "medium", "Add app role assignment to service principal": "medium",
    "Add service principal credentials": "medium", "Update application – Certificates and secrets management ": "medium",
    "Add owner to application": "medium", "Add owner to service principal": "medium",
    "Add conditional access policy": "medium", "Update conditional access policy": "medium", "Delete conditional access policy": "high",
    "Update authorization policy": "medium", "Update policy": "low", "Disable Strong Authentication": "high",
    "Reset user password": "low", "Delete user": "low", "Add user": "info", "Restore user": "info", "Disable account": "info",
    "Add partner to company": "high", "Remove member from role": "low",
}
SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1, "info": 0}
EVENT_KINDS = {
    "signin_foreign": "כניסה מוצלחת ממדינה חריגה", "signin_travel": "נסיעה בלתי אפשרית", "signin_failed": "הרבה כניסות כושלות",
    "signin_spray": "ניסיון לנחש סיסמאות (Password spray)", "signin_legacy": "כניסה בפרוטוקול ישן (בלי 2FA)",
    "signin_risky": "כניסה מסוכנת לפי Microsoft", "risky_user": "משתמש בסיכון", "risk_detection": "זיהוי סיכון",
    "defender_alert": "התראת Microsoft Defender", "admin_added": "נוסף מנהל", "audit": "שינוי חשוב בהגדרות",
    "mail_forward": "העברת דואר החוצה", "mail_hide_rule": "כלל דואר שמסתיר הודעות", "app_consent": "אפליקציה עם גישה רחבה",
}


def _ts(v: Any) -> Optional[datetime]:
    from app.services.m365.sync import ts
    return ts(v)


def _note(notes: list, part: str, e: Exception) -> None:
    from app.services.m365.sync import _note as n
    n(notes, part, e)


def ev(kind: str, key: str, severity: str, title: str, user: Optional[str] = None, when: Optional[datetime] = None, **details) -> dict:
    return {"kind": kind, "key": key[:255], "severity": severity, "title": title[:2000], "user_upn": (user or None) and user[:255],
            "occurred_at": when, "details": {k: v for k, v in details.items() if v not in (None, "", [], {})}}


async def collect(graph, tenant, users: list[dict], admins: dict, domains: list[str], opts: dict, notes: list, caps: dict,
                  now: datetime) -> tuple[dict, list[dict], Optional[list[dict]]]:
    """→ (security additions, events, devices or None when not read)."""
    sec: dict = {}
    events: list[dict] = []
    devices: Optional[list[dict]] = None
    days = int(opts.get("signin_days") or 7)
    since = now - timedelta(days=days)
    since_s = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    allowed = {c.upper() for c in (opts.get("allowed_countries") or ["IL"]) if c}
    admin_ids = {uid for uid, roles in admins.items() if roles}
    upn_admin = {(u.get("userPrincipalName") or "").lower() for u in users if u.get("id") in admin_ids}
    by_id = {u["id"]: u for u in users}

    # ---- Secure Score ----
    try:
        scores = (await graph.get("/v1.0/security/secureScores", {"$top": "60"}) or {}).get("value") or []
        scores.sort(key=lambda s: s.get("createdDateTime") or "", reverse=True)
        if scores:
            cur = scores[0]
            mx = float(cur.get("maxScore") or 0) or 1
            avg = next((c.get("averageScore") for c in cur.get("averageComparativeScores") or [] if c.get("basis") == "AllTenants"), None)
            hist, seen_days = [], set()
            for s in scores:
                d = (s.get("createdDateTime") or "")[:10]
                if d and d not in seen_days:
                    seen_days.add(d)
                    hist.append({"date": d, "score": round(float(s.get("currentScore") or 0), 1), "max": round(float(s.get("maxScore") or 0), 1)})
            actions = []
            try:
                profiles = {p.get("id"): p for p in await graph.get_all("/v1.0/security/secureScoreControlProfiles", limit=500)}
                for c in cur.get("controlScores") or []:
                    p = profiles.get(c.get("controlName")) or {}
                    if p.get("deprecated"):
                        continue
                    gain = float(p.get("maxScore") or 0) - float(c.get("score") or 0)
                    if gain > 0.05:
                        actions.append({"id": c.get("controlName"), "title": p.get("title") or c.get("controlName"), "gain": round(gain, 1),
                                        "category": p.get("controlCategory") or c.get("controlCategory"), "url": p.get("actionUrl"),
                                        "cost": p.get("implementationCost"), "impact": p.get("userImpact"), "tier": p.get("tier"),
                                        "threats": (p.get("threats") or [])[:4]})
                actions.sort(key=lambda a: -a["gain"])
            except GraphError as e:
                _note(notes, "secure_score_actions", e)
            sec["secure_score"] = {"score": round(float(cur.get("currentScore") or 0), 1), "max": round(mx, 1),
                                   "pct": round(100 * float(cur.get("currentScore") or 0) / mx), "avg_all": round(float(avg), 1) if avg else None,
                                   "date": (cur.get("createdDateTime") or "")[:10], "history": list(reversed(hist[:30])), "actions": actions[:20]}
        caps["secure_score"] = True
    except GraphError as e:
        caps["secure_score"] = False
        _note(notes, "secure_score", e)

    # ---- Identity Protection ----
    try:
        risky = await graph.get_all("/v1.0/identityProtection/riskyUsers", limit=500)
        at_risk = [r for r in risky if r.get("riskState") in ("atRisk", "confirmedCompromised")]
        sec["risky_users"] = [{"upn": r.get("userPrincipalName"), "name": r.get("userDisplayName"), "level": r.get("riskLevel"),
                               "state": r.get("riskState"), "detail": r.get("riskDetail"), "updated": r.get("riskLastUpdatedDateTime")} for r in at_risk]
        for r in at_risk:
            lvl = r.get("riskLevel") or "hidden"
            sev = "high" if lvl == "high" or r.get("riskState") == "confirmedCompromised" else "medium" if lvl in ("medium", "hidden") else "low"
            events.append(ev("risky_user", f"risky:{r.get('id')}:{(r.get('riskLastUpdatedDateTime') or '')[:10]}", sev,
                             f"{r.get('userDisplayName') or r.get('userPrincipalName')}: משתמש בסיכון ({lvl})", r.get("userPrincipalName"),
                             _ts(r.get("riskLastUpdatedDateTime")), level=lvl, state=r.get("riskState"), detail=r.get("riskDetail")))
        caps["risky_users"] = True
    except GraphError as e:
        caps["risky_users"] = False
        _note(notes, "risky_users", e)
    try:
        dets = await graph.get_all("/v1.0/identityProtection/riskDetections", {"$filter": f"detectedDateTime ge {since_s}"}, limit=1000)
        for d in dets:
            loc = d.get("location") or {}
            lvl = d.get("riskLevel") or "hidden"
            events.append(ev("risk_detection", f"det:{d.get('id')}", "high" if lvl == "high" else "medium" if lvl in ("medium", "hidden") else "low",
                             f"{d.get('userPrincipalName')}: {d.get('riskEventType')}", d.get("userPrincipalName"), _ts(d.get("detectedDateTime")),
                             type=d.get("riskEventType"), level=lvl, ip=d.get("ipAddress"), country=loc.get("countryOrRegion"), city=loc.get("city"),
                             state=d.get("riskState"), source=d.get("source")))
        caps["risk_detections"] = True
    except GraphError as e:
        caps["risk_detections"] = False
        _note(notes, "risk_detections", e)

    # ---- sign-ins ----
    try:
        rows = await graph.get_all("/v1.0/auditLogs/signIns", {"$filter": f"createdDateTime ge {since_s}", "$top": "1000"}, limit=int(opts.get("signin_max") or 20000))
        sec["signins"], evs = analyze_signins(rows, days, allowed, upn_admin, opts)
        events += evs
        caps["sign_ins"] = True
    except GraphError as e:
        caps["sign_ins"] = False
        _note(notes, "sign_ins", e)

    # ---- directory audit ----
    try:
        audits = await graph.get_all("/v1.0/auditLogs/directoryAudits", {"$filter": f"activityDateTime ge {since_s}", "$top": "500"}, limit=5000)
        notable = []
        for a in audits:
            act = a.get("activityDisplayName") or ""
            sev = NOTABLE_AUDIT.get(act) or NOTABLE_AUDIT.get(act.strip())
            if sev is None:
                continue
            init = a.get("initiatedBy") or {}
            actor = ((init.get("user") or {}).get("userPrincipalName") or (init.get("app") or {}).get("displayName") or "—")
            targets = a.get("targetResources") or []
            target = ", ".join(filter(None, [(t.get("userPrincipalName") or t.get("displayName")) for t in targets]))[:300]
            role = next((str(p.get("newValue") or "").strip('"') for t in targets for p in t.get("modifiedProperties") or []
                         if p.get("displayName") in ("Role.DisplayName", "Role.WellKnownObjectName")), None)
            item = {"date": a.get("activityDateTime"), "activity": act, "actor": actor, "target": target, "role": role,
                    "result": a.get("result"), "severity": sev, "category": a.get("category")}
            notable.append(item)
            if SEVERITY_RANK[sev] >= SEVERITY_RANK["medium"]:
                kind = "admin_added" if "member to role" in act else "audit"
                title = (f"{target} קיבל/ה תפקיד ניהול {role or ''}" if kind == "admin_added" else f"{act}: {target or '—'}").strip()
                events.append(ev(kind, f"audit:{a.get('id')}", sev, f"{title} (ע״י {actor})", target or None, _ts(a.get("activityDateTime")),
                                 activity=act, actor=actor, role=role, result=a.get("result")))
        notable.sort(key=lambda x: x["date"] or "", reverse=True)
        sec["audit"] = notable[:100]
        caps["audit"] = True
    except GraphError as e:
        caps["audit"] = False
        _note(notes, "audit", e)

    # ---- Microsoft Defender alerts ----
    try:
        alerts = await graph.get_all("/v1.0/security/alerts_v2", {"$filter": f"createdDateTime ge {(now - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%SZ')}"}, limit=500)
        out = []
        for a in alerts:
            sev = {"high": "high", "medium": "medium", "low": "low"}.get((a.get("severity") or "").lower(), "info")
            users_ev = [e.get("userAccount", {}).get("userPrincipalName") or e.get("userAccount", {}).get("accountName")
                        for e in a.get("evidence") or [] if (e.get("@odata.type") or "").endswith("userEvidence")]
            item = {"id": a.get("id"), "title": a.get("title"), "severity": sev, "status": a.get("status"), "category": a.get("category"),
                    "source": a.get("serviceSource"), "created": a.get("createdDateTime"), "users": [u for u in users_ev if u][:5],
                    "url": a.get("alertWebUrl"), "description": (a.get("description") or "")[:500]}
            out.append(item)
            if a.get("status") != "resolved":
                events.append(ev("defender_alert", f"alert:{a.get('id')}", sev, a.get("title") or "התראת Defender", (item["users"] or [None])[0],
                                 _ts(a.get("createdDateTime")), status=a.get("status"), category=a.get("category"), source=a.get("serviceSource"),
                                 url=a.get("alertWebUrl"), description=item["description"]))
        out.sort(key=lambda x: x["created"] or "", reverse=True)
        sec["defender"] = {"alerts": out[:100], "open": len([a for a in out if a["status"] != "resolved"]),
                           "by_severity": dict(Counter(a["severity"] for a in out if a["status"] != "resolved"))}
        caps["defender"] = True
    except GraphError as e:
        caps["defender"] = False
        _note(notes, "defender", e)

    # ---- inbox rules: forwarding outside / hiding mail ----
    mailbox_users = [u for u in users if u.get("accountEnabled") and u.get("userType") != "Guest" and u.get("assignedLicenses")][:int(opts.get("rules_max_users") or 500)]
    if mailbox_users:
        try:
            res = await graph.batch_get([f"/users/{u['id']}/mailFolders/inbox/messageRules" for u in mailbox_users])
            ok = [p for p, (st, _b) in res.items() if st == 200]
            denied = [p for p, (st, _b) in res.items() if st == 403]
            rules_out = []
            own = {d.lower() for d in domains}
            for path, (st, body) in res.items():
                if st != 200:
                    continue
                u = by_id.get(path.split("/")[2]) or {}
                upn = u.get("userPrincipalName")
                for r in (body or {}).get("value") or []:
                    if not r.get("isEnabled", True):
                        continue
                    act = r.get("actions") or {}
                    targets = [((x.get("emailAddress") or {}).get("address") or "") for k in ("forwardTo", "forwardAsAttachmentTo", "redirectTo")
                               for x in act.get(k) or []]
                    external = [t for t in targets if t and t.split("@")[-1].lower() not in own]
                    hides = bool(act.get("delete") or act.get("permanentDelete")) or (act.get("markAsRead") and act.get("moveToFolder"))
                    if external:
                        rules_out.append({"upn": upn, "rule": r.get("displayName"), "to": external, "kind": "forward"})
                        events.append(ev("mail_forward", f"rule:{u.get('id')}:{r.get('id')}", "high",
                                         f"{upn}: כלל שמעביר דואר אל {', '.join(external[:3])}", upn, None, rule=r.get("displayName"), to=external))
                    elif hides and not targets:
                        rules_out.append({"upn": upn, "rule": r.get("displayName"), "to": [], "kind": "hide"})
                        events.append(ev("mail_hide_rule", f"rule:{u.get('id')}:{r.get('id')}", "medium",
                                         f"{upn}: כלל שמוחק / מסתיר הודעות («{r.get('displayName')}»)", upn, None, rule=r.get("displayName")))
            sec["mail_rules"] = rules_out
            caps["mail_rules"] = bool(ok) or not denied
            if denied and not ok:
                notes.append({"part": "mail_rules", "message": "אין הרשאה MailboxSettings.Read — כללי העברת דואר לא נבדקו"})
        except GraphError as e:
            caps["mail_rules"] = False
            _note(notes, "mail_rules", e)

    # ---- app consents ----
    try:
        grants = await graph.get_all("/v1.0/oauth2PermissionGrants", limit=5000)
        risky_g = [g for g in grants if set((g.get("scope") or "").split()) & RISKY_SCOPES]
        sps = {}
        if risky_g:
            res = await graph.batch_get([f"/servicePrincipals/{cid}?$select=id,displayName,appOwnerOrganizationId,publisherName,verifiedPublisher,appId"
                                         for cid in {g["clientId"] for g in risky_g}][:200])
            for p, (st, body) in res.items():
                if st == 200 and body:
                    sps[body.get("id")] = body
        apps: dict = {}
        for g in risky_g:
            sp = sps.get(g.get("clientId")) or {}
            if sp.get("appOwnerOrganizationId") == MS_TENANT:
                continue
            a = apps.setdefault(g.get("clientId"), {"id": g.get("clientId"), "name": sp.get("displayName") or g.get("clientId"),
                                                    "publisher": (sp.get("verifiedPublisher") or {}).get("displayName") or sp.get("publisherName"),
                                                    "verified": bool((sp.get("verifiedPublisher") or {}).get("verifiedPublisherId")),
                                                    "scopes": set(), "all_users": False, "users": 0})
            a["scopes"] |= set((g.get("scope") or "").split()) & RISKY_SCOPES
            if g.get("consentType") == "AllPrincipals":
                a["all_users"] = True
            else:
                a["users"] += 1
        out = []
        for a in apps.values():
            a["scopes"] = sorted(a["scopes"])
            out.append(a)
            sev = "high" if not a["verified"] and ({"Mail.Read", "Mail.ReadWrite", "full_access_as_user", "Files.ReadWrite.All"} & set(a["scopes"])) else "medium"
            events.append(ev("app_consent", f"app:{a['id']}:{','.join(a['scopes'])}", sev,
                             f"«{a['name']}» קיבלה גישה ל-{', '.join(a['scopes'][:4])}" + (" (כל המשתמשים)" if a["all_users"] else f" ({a['users']} משתמשים)"),
                             None, None, publisher=a["publisher"], verified=a["verified"], scopes=a["scopes"]))
        sec["apps"] = sorted(out, key=lambda a: (a["verified"], a["name"] or ""))
        caps["app_consents"] = True
    except GraphError as e:
        caps["app_consents"] = False
        _note(notes, "app_consents", e)

    # ---- Microsoft service health ----
    try:
        issues = await graph.get_all("/v1.0/admin/serviceAnnouncement/issues", {"$filter": "isResolved eq false"}, limit=200)
        sec["service_issues"] = [{"id": i.get("id"), "title": i.get("title"), "service": i.get("service"), "classification": i.get("classification"),
                                  "status": i.get("status"), "start": i.get("startDateTime"), "impact": (i.get("impactDescription") or "")[:400]}
                                 for i in issues][:50]
        caps["service_health"] = True
    except GraphError as e:
        caps["service_health"] = False
        _note(notes, "service_health", e)

    # ---- Intune devices ----
    try:
        rows = await graph.get_all("/v1.0/deviceManagement/managedDevices", {
            "$select": "id,deviceName,operatingSystem,osVersion,complianceState,userPrincipalName,managedDeviceOwnerType,model,manufacturer,"
                       "serialNumber,isEncrypted,jailBroken,lastSyncDateTime,enrolledDateTime"}, limit=10000)
        devices = [{"device_id": d.get("id"), "name": d.get("deviceName"), "os": d.get("operatingSystem"), "os_version": d.get("osVersion"),
                    "compliance": d.get("complianceState"), "owner_upn": d.get("userPrincipalName"), "owner_type": d.get("managedDeviceOwnerType"),
                    "model": d.get("model"), "manufacturer": d.get("manufacturer"), "serial": d.get("serialNumber"), "encrypted": d.get("isEncrypted"),
                    "jailbroken": d.get("jailBroken"), "last_sync": _ts(d.get("lastSyncDateTime")), "enrolled": _ts(d.get("enrolledDateTime"))}
                   for d in rows if d.get("id")]
        caps["devices"] = True
    except GraphError as e:
        caps["devices"] = False
        _note(notes, "devices", e)
    return sec, events, devices


def analyze_signins(rows: list[dict], days: int, allowed: set, admins: set, opts: dict) -> tuple[dict, list[dict]]:
    """Sign-ins of the last days → statistics and suspicious events."""
    events: list[dict] = []
    total = len(rows)
    ok_rows, failed = [], []
    countries: dict = defaultdict(lambda: {"success": 0, "failed": 0})
    apps = Counter()
    legacy = []
    for r in rows:
        code = int(((r.get("status") or {}).get("errorCode")) or 0)
        cc = ((r.get("location") or {}).get("countryOrRegion") or "").upper() or "??"
        if code == 0:
            ok_rows.append(r)
            countries[cc]["success"] += 1
            apps[r.get("appDisplayName") or "—"] += 1
            if r.get("clientAppUsed") in LEGACY_CLIENTS:
                legacy.append(r)
        elif code not in INTERRUPTS:
            failed.append(r)
            countries[cc]["failed"] += 1
    fail_per_user = Counter((r.get("userPrincipalName") or "").lower() for r in failed)
    fail_ip_users: dict = defaultdict(set)
    for r in failed:
        if r.get("ipAddress"):
            fail_ip_users[r["ipAddress"]].add((r.get("userPrincipalName") or "").lower())

    def day(r):
        return (r.get("createdDateTime") or "")[:10]

    def loc(r):
        l = r.get("location") or {}
        return {"country": l.get("countryOrRegion"), "city": l.get("city"), "ip": r.get("ipAddress"), "app": r.get("appDisplayName"),
                "client": r.get("clientAppUsed"), "time": r.get("createdDateTime")}

    # successful sign-ins from countries outside the allowed list (one event per user / country / day)
    foreign = []
    for r in ok_rows:
        cc = ((r.get("location") or {}).get("countryOrRegion") or "").upper()
        if cc and allowed and cc not in allowed:
            upn = (r.get("userPrincipalName") or "").lower()
            foreign.append({**loc(r), "upn": upn})
            sev = "high" if upn in admins else "medium"
            events.append(ev("signin_foreign", f"foreign:{upn}:{cc}:{day(r)}", sev,
                             f"{upn}: כניסה מוצלחת מ-{cc}{' / ' + (r.get('location') or {}).get('city') if (r.get('location') or {}).get('city') else ''}",
                             upn, _ts(r.get("createdDateTime")), **loc(r)))
    # impossible travel: two successful sign-ins of a user from different countries within N hours
    hours = int(opts.get("travel_hours") or 3)
    by_user: dict = defaultdict(list)
    for r in ok_rows:
        cc = ((r.get("location") or {}).get("countryOrRegion") or "").upper()
        t = _ts(r.get("createdDateTime"))
        if cc and t:
            by_user[(r.get("userPrincipalName") or "").lower()].append((t, cc, r))
    for upn, lst in by_user.items():
        lst.sort(key=lambda x: x[0])
        for (t1, c1, _r1), (t2, c2, r2) in zip(lst, lst[1:]):
            if c1 != c2 and t2 - t1 <= timedelta(hours=hours):
                events.append(ev("signin_travel", f"travel:{upn}:{c1}-{c2}:{t2.date()}", "high",
                                 f"{upn}: כניסות מ-{c1} ומ-{c2} בהפרש של {int((t2 - t1).total_seconds() // 60)} דקות", upn, t2,
                                 **loc(r2), previous_country=c1))
                break
    # many failures of one user; failures of many users from one IP (password spray)
    per_user_min = int(opts.get("failed_per_user") or 10)
    for upn, n in fail_per_user.items():
        if n >= per_user_min:
            last = max((r for r in failed if (r.get("userPrincipalName") or "").lower() == upn), key=lambda r: r.get("createdDateTime") or "")
            events.append(ev("signin_failed", f"failed:{upn}:{day(last)}", "high" if upn in admins else "medium",
                             f"{upn}: {n} כניסות כושלות ב-{days} ימים", upn, _ts(last.get("createdDateTime")), count=n, **loc(last),
                             reason=(last.get("status") or {}).get("failureReason")))
    spray_min = int(opts.get("spray_users") or 5)
    for ip, us in fail_ip_users.items():
        if len(us) >= spray_min:
            last = max((r for r in failed if r.get("ipAddress") == ip), key=lambda r: r.get("createdDateTime") or "")
            events.append(ev("signin_spray", f"spray:{ip}:{day(last)}", "high", f"כתובת {ip} ניסתה להיכנס ל-{len(us)} משתמשים שונים",
                             None, _ts(last.get("createdDateTime")), users=sorted(us)[:20], **loc(last)))
    for r in legacy:
        upn = (r.get("userPrincipalName") or "").lower()
        events.append(ev("signin_legacy", f"legacy:{upn}:{r.get('clientAppUsed')}:{day(r)}", "medium",
                         f"{upn}: כניסה ב-{r.get('clientAppUsed')} (פרוטוקול ישן שעוקף 2FA)", upn, _ts(r.get("createdDateTime")), **loc(r)))
    for r in rows:
        lvl = r.get("riskLevelDuringSignIn") or r.get("riskLevelAggregated")
        if lvl in ("medium", "high"):
            upn = (r.get("userPrincipalName") or "").lower()
            events.append(ev("signin_risky", f"risky_signin:{r.get('id')}", "high" if lvl == "high" else "medium",
                             f"{upn}: כניסה בסיכון {lvl} לפי Microsoft", upn, _ts(r.get("createdDateTime")), **loc(r),
                             risk=r.get("riskEventTypes_v2") or r.get("riskEventTypes")))
    stats = {
        "days": days, "total": total, "success": len(ok_rows), "failed": len(failed), "truncated": total >= int(opts.get("signin_max") or 20000),
        "countries": sorted([{"country": c, **v, "allowed": c in allowed} for c, v in countries.items()], key=lambda x: -(x["success"] + x["failed"])),
        "foreign_success": len(foreign), "foreign": sorted(foreign, key=lambda x: x["time"] or "", reverse=True)[:50],
        "legacy": len(legacy), "legacy_users": sorted({(r.get("userPrincipalName") or "").lower() for r in legacy})[:50],
        "top_failed": [{"upn": u, "count": n} for u, n in fail_per_user.most_common(10)],
        "spray_ips": [{"ip": ip, "users": len(us)} for ip, us in sorted(fail_ip_users.items(), key=lambda x: -len(x[1]))[:10] if len(us) > 1],
        "apps": [{"app": a, "count": n} for a, n in apps.most_common(10)], "allowed": sorted(allowed),
    }
    return stats, events
