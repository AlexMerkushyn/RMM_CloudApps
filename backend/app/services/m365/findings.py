"""
Findings of one tenant (docs/m365/SECURITY.md): what is wrong or worth attention, from the local copy only — security
(2FA, admins, risky users, suspicious sign-ins, Defender, mail forwarding, apps, Secure Score, legacy protocols),
licences (renewals, grace, shortage, waste) and usage (inactive, quota, devices, sync). Each finding has a severity,
a Hebrew title / explanation / what to do, the affected items and a link to the right Microsoft admin page.
`health` turns them into a score 0–100 and a grade.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

SEV_WEIGHT = {"critical": 25, "high": 12, "medium": 5, "low": 2, "info": 0}
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
LINK = {
    "users": "https://admin.microsoft.com/#/users", "licenses": "https://admin.microsoft.com/#/licenses",
    "billing": "https://admin.microsoft.com/#/subscriptions", "mfa": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/AuthenticationMethodsMenuBlade/~/UserRegistrationDetails",
    "ca": "https://entra.microsoft.com/#view/Microsoft_AAD_ConditionalAccess/ConditionalAccessBlade/~/Policies",
    "defaults": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/TenantOverview.ReactView",
    "roles": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/RolesManagementMenuBlade/~/AllRoles",
    "risky": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/SecurityMenuBlade/~/RiskyUsers",
    "signins": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/SignInEventsV3Blade",
    "defender": "https://security.microsoft.com/alerts", "score": "https://security.microsoft.com/securescore",
    "apps": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/StartboardApplicationsMenuBlade/~/AppAppsPreview",
    "exchange": "https://admin.exchange.microsoft.com/#/mailboxes", "intune": "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesMenu/~/allDevices",
    "health": "https://admin.microsoft.com/#/servicehealth", "audit": "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/AuditLogList.ReactView",
    "shared": "https://admin.microsoft.com/#/SharedMailbox", "guests": "https://admin.microsoft.com/#/guestusers",
}


def _f(key, severity, category, title, detail="", advice="", items=None, link=None, count=None) -> dict:
    items = items or []
    return {"key": key, "severity": severity, "category": category, "title": title, "detail": detail, "advice": advice,
            "items": items[:50], "count": count if count is not None else len(items), "link": LINK.get(link) if link else None}


def _u(u) -> dict:
    return {"name": u.display_name or u.upn, "upn": u.upn}


def _aware(d: Optional[datetime]) -> Optional[datetime]:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def compute(tenant, users: list, skus: list, subs: list, devices: list, events: list, now: Optional[datetime] = None) -> list[dict]:
    from app.services.m365.sync import ACTIVE_SUB, last_seen
    now = now or datetime.now(timezone.utc)
    sec, caps, summ = tenant.security or {}, tenant.capabilities or {}, tenant.summary or {}
    live = [u for u in users if u.deleted_at is None]
    people = [u for u in live if u.kind == "person" and u.enabled]
    out: list[dict] = []

    # --- connection ---
    if tenant.status in ("error", "revoked"):
        out.append(_f("sync", "critical", "sync", "החיבור ל-Microsoft 365 לא עובד", tenant.last_error or "",
                      "חברו מחדש באישור מנהל (כפתור «חיבור מחדש»)" if tenant.status == "revoked" else "בדקו את השגיאה בלשונית «סנכרון»"))
    elif tenant.last_sync_at and _aware(tenant.last_sync_at) < now - timedelta(days=3):
        out.append(_f("sync_old", "medium", "sync", "הנתונים לא עודכנו יותר מ-3 ימים", "", "בדקו שהסנכרון האוטומטי פעיל"))

    # --- identity / 2FA ---
    admins = [u for u in live if u.admin_roles and u.enabled]
    no_mfa_admins = [u for u in admins if (u.mfa or {}).get("status") == "missing"]
    if no_mfa_admins:
        out.append(_f("admins_no_mfa", "critical", "security", "מנהלים בלי אימות דו-שלבי",
                      "חשבון מנהל בלי 2FA הוא הדרך הקלה ביותר להשתלט על כל הארגון.", "לרשום 2FA למנהלים האלה היום, ולאכוף אותו במדיניות.",
                      [{**_u(u), "extra": ", ".join(u.admin_roles)} for u in no_mfa_admins], "mfa"))
    no_mfa = [u for u in people if (u.mfa or {}).get("status") == "missing"]
    if no_mfa:
        pct = round(100 * len(no_mfa) / max(1, len(people)))
        out.append(_f("users_no_mfa", "high" if pct >= 20 else "medium", "security", f"{len(no_mfa)} משתמשים בלי 2FA ({pct}%)",
                      "בלי 2FA גניבת סיסמה אחת מספיקה כדי להיכנס לתיבת הדואר.", "לבקש מהמשתמשים לרשום Microsoft Authenticator (aka.ms/mfasetup).",
                      [_u(u) for u in no_mfa], "mfa"))
    enforced = bool(sec.get("security_defaults")) or bool(sec.get("ca_mfa_all"))
    if people and not enforced and summ.get("mfa_known"):
        per_user = [u for u in people if (u.mfa or {}).get("per_user") in ("enforced", "enabled")]
        out.append(_f("mfa_not_enforced", "high", "security", "2FA לא נאכף לכל הארגון",
                      "לא פעילים Security defaults ולא מדיניות גישה מותנית שדורשת MFA מכל המשתמשים"
                      + (f" (MFA אישי פעיל ל-{len(per_user)} משתמשים)." if per_user else "."),
                      "להפעיל Security defaults, או — עם Entra ID P1 — מדיניות Conditional Access «Require MFA for all users».",
                      link="ca" if caps.get("ca") else "defaults"))
    if len([u for u in admins if any("Global" in r for r in u.admin_roles)]) > 4:
        g = [u for u in admins if any("Global" in r for r in u.admin_roles)]
        out.append(_f("too_many_ga", "medium", "security", f"{len(g)} מנהלים גלובליים", "Microsoft ממליצה על 2–4 מנהלים גלובליים לכל היותר.",
                      "להוריד הרשאות למי שלא צריך, ולתת תפקידים מצומצמים (User / Exchange Administrator).", [_u(u) for u in g], "roles"))
    elif caps.get("admins") and admins and len([u for u in admins if any("Global" in r for r in u.admin_roles)]) == 1:
        out.append(_f("one_ga", "low", "security", "מנהל גלובלי אחד בלבד", "אם החשבון יינעל — אין מי שיכול לשחזר גישה.",
                      "להגדיר חשבון חירום (Break-glass) שני עם 2FA חזק.", link="roles"))
    shared_signin = [u for u in live if u.kind in ("shared", "room") and u.enabled]
    if shared_signin:
        out.append(_f("shared_signin", "medium", "security", "תיבות משותפות שאפשר להיכנס אליהן ישירות",
                      "לתיבה משותפת לא צריכה להיות כניסה עם סיסמה — זו דלת אחורית בלי 2FA.", "לחסום כניסה (Block sign-in) לחשבונות האלה.",
                      [_u(u) for u in shared_signin], "shared"))
    risky = sec.get("risky_users") or []
    if risky:
        out.append(_f("risky_users", "critical" if any(r.get("level") == "high" or r.get("state") == "confirmedCompromised" for r in risky) else "high",
                      "security", f"{len(risky)} משתמשים בסיכון לפי Microsoft", "Microsoft זיהתה סימנים שהחשבון נפרץ (סיסמה שדלפה, כניסה חריגה…).",
                      "להחליף סיסמה, לבטל את כל הכניסות (Revoke sessions) ולבדוק את הכניסות האחרונות.",
                      [{"name": r.get("name") or r.get("upn"), "upn": r.get("upn"), "extra": r.get("level")} for r in risky], "risky"))

    # --- recent suspicious events (7 days) ---
    week = [e for e in events if (_aware(e.occurred_at) or _aware(e.first_seen) or now) >= now - timedelta(days=7)]

    def evf(kinds, key, title, detail, advice, link, sev_default="high"):
        lst = [e for e in week if e.kind in kinds]
        if not lst:
            return
        sev = "critical" if any(e.severity == "high" for e in lst) and sev_default == "critical" else (
            "high" if any(e.severity == "high" for e in lst) else "medium")
        out.append(_f(key, sev, "security", title.format(n=len(lst)), detail, advice,
                      [{"name": e.title, "upn": e.user_upn, "extra": (e.occurred_at.isoformat() if e.occurred_at else "")} for e in lst], link))
    evf(("signin_travel",), "travel", "{n} כניסות «נסיעה בלתי אפשרית»", "אותו משתמש נכנס בהצלחה משתי מדינות בהפרש קצר — סימן חזק לפריצה.",
        "לבדוק עם המשתמש; אם זה לא הוא — להחליף סיסמה ולבטל כניסות.", "signins", "critical")
    evf(("signin_foreign",), "foreign", "{n} כניסות מוצלחות ממדינות חריגות", "כניסות ממדינות שלא ברשימת המדינות המותרות.",
        "לוודא עם המשתמשים; אם אין סיבה — לחסום כניסות מחו״ל ב-Conditional Access.", "signins")
    evf(("signin_spray", "signin_failed"), "brute", "{n} ניסיונות לנחש סיסמאות", "הרבה כניסות כושלות למשתמש או מכתובת אחת.",
        "לוודא שלמשתמשים יש 2FA ולחסום את הכתובות האלה.", "signins")
    evf(("signin_risky", "risk_detection"), "risk_det", "{n} זיהויי סיכון של Microsoft", "", "לבדוק את הזיהויים ב-Entra ID ← Risky sign-ins.", "risky")
    evf(("signin_legacy",), "legacy", "{n} כניסות בפרוטוקולים ישנים", "IMAP / POP / SMTP AUTH / ActiveSync ישן עוקפים את ה-2FA.",
        "לחסום Legacy authentication (Security defaults עושה זאת), ולעבור לאפליקציות מודרניות.", "signins", "medium")
    evf(("mail_forward",), "forward", "{n} כללי דואר שמעבירים החוצה", "מעבירים דואר אוטומטית לכתובת מחוץ לארגון — שיטה נפוצה לגניבת מידע אחרי פריצה.",
        "לבדוק עם המשתמש ולמחוק את הכלל אם אינו לגיטימי; לשקול חסימת העברה החוצה ב-Exchange.", "exchange", "critical")
    evf(("mail_hide_rule",), "hide_rules", "{n} כללי דואר שמוחקים / מסתירים הודעות", "תוקפים יוצרים כללים כאלה כדי שהמשתמש לא יראה תשובות.",
        "לבדוק את הכללים עם המשתמש.", "exchange")
    evf(("admin_added",), "admin_added", "{n} תפקידי ניהול חדשים השבוע", "", "לוודא שהשינוי מוכר ומאושר.", "roles")
    defender = (sec.get("defender") or {})
    if defender.get("open"):
        bs = defender.get("by_severity") or {}
        out.append(_f("defender", "critical" if bs.get("high") else "high" if bs.get("medium") else "medium", "security",
                      f"{defender['open']} התראות פתוחות ב-Microsoft Defender", ", ".join(f"{k}: {v}" for k, v in bs.items()),
                      "לטפל בהתראות בפורטל Defender.",
                      [{"name": a.get("title"), "upn": ", ".join(a.get("users") or []), "extra": a.get("severity")} for a in defender.get("alerts") or [] if a.get("status") != "resolved"],
                      "defender"))
    apps = [a for a in sec.get("apps") or [] if not a.get("verified")]
    if apps:
        out.append(_f("apps", "medium", "security", f"{len(apps)} אפליקציות לא מאומתות עם גישה לדואר / קבצים",
                      "אפליקציות צד שלישי שקיבלו הרשאה לקרוא דואר או קבצים — שיטת פריצה נפוצה (Consent phishing).",
                      "להסיר אפליקציות לא מוכרות ולהגביל הסכמת משתמשים לאפליקציות.",
                      [{"name": a.get("name"), "upn": None, "extra": ", ".join(a.get("scopes") or [])} for a in apps], "apps"))
    ss = sec.get("secure_score") or {}
    if ss.get("pct") is not None:
        if ss["pct"] < 40:
            out.append(_f("score_low", "high", "security", f"Secure Score נמוך: {ss['pct']}%", f"{ss.get('score')} מתוך {ss.get('max')}"
                          + (f"; ממוצע הארגונים: {ss.get('avg_all')}" if ss.get("avg_all") else ""),
                          "לבצע את הפעולות המומלצות בלשונית «אבטחה» — הן מדורגות לפי התרומה לציון.", link="score"))
        hist = ss.get("history") or []
        if len(hist) >= 8 and hist[-1]["score"] < hist[-8]["score"] - 5:
            out.append(_f("score_drop", "medium", "security", "Secure Score ירד בשבוע האחרון", f"מ-{hist[-8]['score']} ל-{hist[-1]['score']}",
                          "לבדוק אילו הגדרות שונו לאחרונה.", link="score"))

    # --- licences ---
    act_subs = [s for s in subs if s.status in ACTIVE_SUB and s.next_date]
    soon = [s for s in act_subs if _aware(s.next_date) <= now + timedelta(days=30)]
    if soon:
        days_min = min((_aware(s.next_date) - now).days for s in soon)
        out.append(_f("renewals", "high" if days_min <= 7 else "medium", "licenses", f"{len(soon)} מנויים מתחדשים / מסתיימים בחודש הקרוב",
                      "הקרוב בעוד " + (f"{days_min} ימים" if days_min > 0 else "היום"), "לוודא חידוש / תשלום, או להחליט על ביטול לפני המועד.",
                      [{"name": s.name, "upn": None, "extra": f"{s.next_date.date().isoformat()} · {s.total} רישיונות{' · ניסיון' if s.trial else ''}"} for s in soon], "billing"))
    grace = [s for s in subs if s.status == "Warning"]
    if grace:
        out.append(_f("grace", "critical", "licenses", f"{len(grace)} מנויים בתקופת חסד", "המנוי פג — השירות ייחסם בסוף תקופת החסד.",
                      "לחדש את המנוי מיד.", [{"name": s.name, "upn": None, "extra": f"{s.total} רישיונות"} for s in grace], "billing"))
    suspended = [s for s in subs if s.status in ("Suspended", "LockedOut")]
    if suspended:
        out.append(_f("suspended", "critical", "licenses", f"{len(suspended)} מנויים מושעים", "המשתמשים כבר לא יכולים להשתמש בשירותים של המנויים האלה.",
                      "לחדש או לבטל ולהעביר את המשתמשים למנוי אחר.", [{"name": s.name, "upn": None, "extra": s.status} for s in suspended], "billing"))
    paid = [s for s in skus if not s.free and s.enabled_units > 0]
    over = [s for s in paid if s.consumed_units > s.enabled_units]
    if over:
        out.append(_f("overused", "high", "licenses", "רישיונות בשימוש יותר מהנרכש", "", "לרכוש רישיונות או להסיר רישיונות ממשתמשים.",
                      [{"name": s.name, "upn": None, "extra": f"{s.consumed_units}/{s.enabled_units}"} for s in over], "licenses"))
    full = [s for s in paid if s.consumed_units == s.enabled_units]
    if full:
        out.append(_f("no_free", "low", "licenses", "אין רישיונות פנויים", "עובד חדש לא יקבל רישיון בלי רכישה.", "",
                      [{"name": s.name, "upn": None, "extra": f"{s.consumed_units}/{s.enabled_units}"} for s in full], "licenses"))
    unused = [s for s in paid if s.enabled_units - s.consumed_units >= 2]
    if unused:
        n = sum(s.enabled_units - s.consumed_units for s in unused)
        out.append(_f("unused", "low", "licenses", f"{n} רישיונות בתשלום לא בשימוש", "כסף שמשולם על רישיונות שלא הוקצו.",
                      "להקטין את כמות הרישיונות בחידוש הבא.", [{"name": s.name, "upn": None, "extra": f"{s.enabled_units - s.consumed_units} פנויים"} for s in unused], "licenses",
                      count=n))
    disabled_lic = [u for u in live if u.kind == "person" and not u.enabled]
    if disabled_lic:
        out.append(_f("disabled_licensed", "low", "licenses", f"{len(disabled_lic)} משתמשים חסומים שעדיין מחזיקים רישיון", "",
                      "להסיר את הרישיון (או להמיר לתיבה משותפת) ולחסוך.", [_u(u) for u in disabled_lic], "users"))
    known = caps.get("sign_in") or (caps.get("reports") and not caps.get("reports_concealed"))
    if known:
        inactive = [u for u in people if (last_seen(u) or datetime(2000, 1, 1, tzinfo=timezone.utc)) < now - timedelta(days=60)]
        if inactive:
            out.append(_f("inactive", "low", "licenses", f"{len(inactive)} משתמשים עם רישיון בלי פעילות 60 יום", "ייתכן שעזבו ועדיין מחזיקים רישיון וגישה.",
                          "לבדוק עם הלקוח; לחסום ולשחרר רישיון למי שעזב.",
                          [{**_u(u), "extra": (last_seen(u).date().isoformat() if last_seen(u) else "אף פעם")} for u in inactive], "users"))

    # --- usage / devices ---
    near = [u for u in live if (u.mailbox or {}).get("quota") and u.mailbox.get("used", 0) >= 0.9 * u.mailbox["quota"]]
    if near:
        out.append(_f("quota", "medium", "usage", f"{len(near)} תיבות דואר מעל 90% מהנפח", "כשהתיבה מתמלאת — לא מתקבל ולא נשלח דואר.",
                      "ארכיון (Online Archive), ניקוי, או רישיון עם תיבה גדולה יותר.",
                      [{**_u(u), "extra": f"{round(100 * u.mailbox['used'] / u.mailbox['quota'])}%"} for u in near], "exchange"))
    if devices:
        nc = [d for d in devices if d.compliance == "noncompliant"]
        if nc:
            out.append(_f("devices_nc", "medium", "devices", f"{len(nc)} מכשירים לא תואמים למדיניות", "", "לבדוק את הסיבות ב-Intune.",
                          [{"name": d.name, "upn": d.owner_upn, "extra": f"{d.os} {d.os_version or ''}"} for d in nc], "intune"))
        unenc = [d for d in devices if d.encrypted is False and (d.os or "").lower() in ("windows", "macos")]
        if unenc:
            out.append(_f("devices_unenc", "medium", "devices", f"{len(unenc)} מחשבים בלי הצפנת דיסק", "מחשב נייד שנגנב בלי BitLocker / FileVault = דליפת מידע.",
                          "להפעיל הצפנה במדיניות Intune.", [{"name": d.name, "upn": d.owner_upn, "extra": d.os} for d in unenc], "intune"))
        stale = [d for d in devices if d.last_sync and _aware(d.last_sync) < now - timedelta(days=30)]
        if stale:
            out.append(_f("devices_stale", "low", "devices", f"{len(stale)} מכשירים לא סונכרנו 30 יום", "", "לנקות מכשירים ישנים מ-Intune.",
                          [{"name": d.name, "upn": d.owner_upn, "extra": d.last_sync.date().isoformat()} for d in stale], "intune"))
    org = tenant.organization or {}
    if org.get("on_prem_sync") and org.get("on_prem_last_sync"):
        from app.services.m365.sync import ts
        last = ts(org["on_prem_last_sync"])
        if last and last < now - timedelta(days=1):
            out.append(_f("adsync", "high", "sync", "הסנכרון מה-AD המקומי (Entra Connect) נעצר", f"סנכרון אחרון: {last.date().isoformat()}",
                          "לבדוק את שירות Entra Connect בשרת של הלקוח."))
    issues = sec.get("service_issues") or []
    incidents = [i for i in issues if i.get("classification") == "incident"]
    if incidents:
        out.append(_f("ms_incidents", "info", "usage", f"{len(incidents)} תקלות פתוחות אצל Microsoft", "תקלות בשירותי Microsoft שמשפיעות על הארגון.", "",
                      [{"name": i.get("title"), "upn": None, "extra": i.get("service")} for i in incidents], "health"))
    out.sort(key=lambda f: (SEV_ORDER[f["severity"]], f["category"]))
    return out


def health(findings: list[dict]) -> dict:
    """100 · e^(−weights/80): one critical finding ≈ 73, one high ≈ 86, one medium ≈ 94 — a smooth scale, never negative."""
    import math
    lost = sum(SEV_WEIGHT[f["severity"]] for f in findings)
    score = round(100 * math.exp(-lost / 80))
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 55 else "D" if score >= 35 else "F"
    counts = {s: len([f for f in findings if f["severity"] == s]) for s in SEV_WEIGHT}
    return {"score": score, "grade": grade, "counts": counts}
