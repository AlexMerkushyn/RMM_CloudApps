"""
E-mail alerts of Microsoft 365 (docs/m365/SECURITY.md «התראות»). A rule (m365_alert_rules) = a kind of KINDS with its
parameters, the tenants it watches (null = all) and the recipients (empty = the default recipients in m365_settings).

Rules are checked after every sync of a tenant (tasks/m365_tasks.py) — only the local copy is read, never Microsoft.
Every item has a stable key; m365_alert_log keeps what was sent, so an item is sent once, or again only after
`repeat_days` (null = the kind's default, 0 = never again). One e-mail per rule and tenant, through the system SMTP.
Demo tenants never send (they are in the preview). The portal app's secret is a global rule, checked once a day.
"""
import html
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.m365 import (M365AlertLog, M365AlertRule, M365AlertSend, M365Device, M365Event, M365Settings, M365Sku,
                             M365Subscription, M365Tenant, M365User)

log = logging.getLogger(__name__)
SEV_RANK = {"high": 3, "medium": 2, "low": 1, "info": 0}
SEV_HE = {"high": "גבוהה", "medium": "בינונית", "low": "נמוכה", "info": "מידע"}
P_SEVERITY = {"key": "min_severity", "label": "חומרה מינימלית", "type": "select", "default": "medium",
              "options": [["high", "גבוהה בלבד"], ["medium", "בינונית ומעלה"], ["low", "הכול"]]}
P_AGE = {"key": "max_age_days", "label": "רק אירועים מהימים האחרונים", "type": "int", "default": 3, "min": 1, "max": 60}


def _aware(d: Optional[datetime]) -> Optional[datetime]:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _item(key: str, title: str, detail: str = "", severity: str = "") -> dict:
    return {"key": str(key)[:255], "title": title, "detail": detail, "severity": severity}


# ---------- evaluators: ctx = {tenant, users, skus, subs, events, devices, now} ----------

def _license_expiring(c, p):
    days, trial = int(p.get("days", 30)), p.get("include_trial", True)
    out = []
    for s in c["subs"]:
        d = _aware(s.next_date)
        if d and s.status in ("Enabled", "Warning") and c["now"] - timedelta(days=1) <= d <= c["now"] + timedelta(days=days) and (trial or not s.trial):
            left = (d - c["now"]).days
            out.append(_item(f"{s.sub_id}:{d.date()}", f"{s.name}: {s.total} רישיונות{' (ניסיון)' if s.trial else ''}",
                             f"מתחדש / מסתיים ב-{d.date().strftime('%d/%m/%Y')} — {'היום' if left <= 0 else f'בעוד {left} ימים'}",
                             "high" if left <= 7 else "medium"))
    return out


def _trial_ending(c, p):
    return [i for i in _license_expiring(c, {"days": p.get("days", 7), "include_trial": True})
            if any(s.trial and i["key"].startswith(s.sub_id + ":") for s in c["subs"])]


def _license_grace(c, p):
    he = {"Warning": "בתקופת חסד — יש לחדש", "Suspended": "מושעה", "LockedOut": "נעול"}
    return [_item(f"{s.sub_id}:{s.status}", f"{s.name}: {s.total} רישיונות", he.get(s.status, s.status), "high")
            for s in c["subs"] if s.status in he]


def _licenses_low(c, p):
    mx = int(p.get("free_max", 0))
    return [_item(f"{s.sku_id}:{s.consumed_units}/{s.enabled_units}", s.name,
                  f"בשימוש {s.consumed_units} מתוך {s.enabled_units}" + (" — חריגה!" if s.consumed_units > s.enabled_units else ""),
                  "high" if s.consumed_units > s.enabled_units else "medium")
            for s in c["skus"] if not s.free and s.enabled_units > 0 and s.enabled_units - s.consumed_units <= mx]


def _licenses_unused(c, p):
    mn = int(p.get("free_min", 3))
    return [_item(f"{s.sku_id}:{s.enabled_units - s.consumed_units}", s.name, f"{s.enabled_units - s.consumed_units} רישיונות בתשלום לא בשימוש", "low")
            for s in c["skus"] if not s.free and s.enabled_units - s.consumed_units >= mn]


def _admin_no_mfa(c, p):
    return [_item(u.upn, f"{u.display_name} ({u.upn})", ", ".join(u.admin_roles or []), "high")
            for u in c["users"] if u.deleted_at is None and u.enabled and u.admin_roles and (u.mfa or {}).get("status") == "missing"]


def _users_no_mfa(c, p):
    lst = [u for u in c["users"] if u.deleted_at is None and u.enabled and u.kind == "person" and (u.mfa or {}).get("status") == "missing"]
    return [_item(u.upn, f"{u.display_name} ({u.upn})", "", "medium") for u in lst] if len(lst) >= int(p.get("min", 1)) else []


def _events(kinds: tuple) -> Callable:
    def ev(c, p):
        mn = SEV_RANK.get(p.get("min_severity", "low"), 1)
        since = c["now"] - timedelta(days=int(p.get("max_age_days", 3)))
        return [_item(e.key, e.title, _event_detail(e), e.severity) for e in c["events"]
                if e.kind in kinds and SEV_RANK.get(e.severity, 0) >= mn and (_aware(e.first_seen) or c["now"]) >= since]
    return ev


def _event_detail(e: M365Event) -> str:
    d = e.details or {}
    parts = [f"{d.get('country') or ''} {d.get('city') or ''}".strip(), d.get("ip"), d.get("app"), d.get("client"),
             f"{d['count']} ניסיונות" if d.get("count") else None, d.get("role"), d.get("status"), ", ".join(d.get("to") or []) or None,
             _aware(e.occurred_at).astimezone().strftime("%d/%m %H:%M") if e.occurred_at else None]
    return " · ".join(str(x) for x in parts if x)


def _score_drop(c, p):
    hist = ((c["tenant"].security or {}).get("secure_score") or {}).get("history") or []
    if len(hist) < 2:
        return []
    last, week = hist[-1], hist[max(0, len(hist) - 8)]
    if week["score"] - last["score"] >= float(p.get("points", 5)):
        return [_item(f"score:{last['date']}", f"Secure Score ירד מ-{week['score']} ל-{last['score']}", f"נכון ל-{last['date']}", "medium")]
    return []


def _sync_problem(c, p):
    t = c["tenant"]
    if t.status in ("error", "revoked"):
        return [_item(f"{t.status}:{(t.last_error or '')[:60]}", "החיבור ל-Microsoft 365 נכשל" if t.status == "error" else "האישור של האפליקציה בוטל אצל הלקוח",
                      t.last_error or "", "high")]
    return []


def _mailbox_quota(c, p):
    pct = int(p.get("pct", 90))
    out = []
    for u in c["users"]:
        mb = u.mailbox or {}
        if u.deleted_at is None and mb.get("quota") and mb.get("used", 0) >= pct / 100 * mb["quota"]:
            v = round(100 * mb["used"] / mb["quota"])
            out.append(_item(f"{u.upn}:{v // 5}", f"{u.display_name} ({u.upn})", f"התיבה מלאה ב-{v}%", "high" if v >= 98 else "medium"))
    return out


def _inactive(c, p):
    from app.services.m365.sync import last_seen
    caps = c["tenant"].capabilities or {}
    if not (caps.get("sign_in") or (caps.get("reports") and not caps.get("reports_concealed"))):
        return []
    days = int(p.get("days", 60))
    old = datetime(2000, 1, 1, tzinfo=timezone.utc)
    return [_item(u.upn, f"{u.display_name} ({u.upn})", f"פעילות אחרונה: {last_seen(u).date().strftime('%d/%m/%Y') if last_seen(u) else 'אף פעם'}", "low")
            for u in c["users"] if u.deleted_at is None and u.enabled and u.kind == "person" and (last_seen(u) or old) < c["now"] - timedelta(days=days)]


def _devices(c, p):
    return [_item(f"{d.device_id}:{d.compliance}", f"{d.name} ({d.owner_upn or '—'})", f"{d.os} {d.os_version or ''} — לא תואם למדיניות", "medium")
            for d in c["devices"] if d.compliance == "noncompliant"]


def _incidents(c, p):
    return [_item(i.get("id"), f"{i.get('service')}: {i.get('title')}", i.get("impact") or "", "low")
            for i in ((c["tenant"].security or {}).get("service_issues") or []) if i.get("classification") == "incident"]


KINDS: dict = {
    "license_expiring": {"label": "מנוי מתחדש / מסתיים בקרוב", "category": "licenses", "repeat": 7, "fn": _license_expiring,
                         "description": "מנויים שמועד החידוש או הסיום שלהם בעוד N ימים",
                         "params": [{"key": "days", "label": "ימים לפני", "type": "int", "default": 30, "min": 1, "max": 365},
                                    {"key": "include_trial", "label": "כולל מנויי ניסיון", "type": "bool", "default": True}]},
    "trial_ending": {"label": "מנוי ניסיון מסתיים", "category": "licenses", "repeat": 3, "fn": _trial_ending, "description": "",
                     "params": [{"key": "days", "label": "ימים לפני", "type": "int", "default": 7, "min": 1, "max": 60}]},
    "license_grace": {"label": "מנוי בתקופת חסד / מושעה", "category": "licenses", "repeat": 3, "fn": _license_grace,
                      "description": "המנוי פג ועומד להיחסם, או כבר נחסם", "params": []},
    "licenses_low": {"label": "נגמרים הרישיונות", "category": "licenses", "repeat": 7, "fn": _licenses_low,
                     "description": "מוצר שנשארו בו מעט רישיונות פנויים (או שיש חריגה)",
                     "params": [{"key": "free_max", "label": "פנויים לכל היותר", "type": "int", "default": 0, "min": 0, "max": 100}]},
    "licenses_unused": {"label": "רישיונות בתשלום לא בשימוש", "category": "licenses", "repeat": 30, "fn": _licenses_unused, "description": "בזבוז כסף",
                        "params": [{"key": "free_min", "label": "לפחות פנויים", "type": "int", "default": 3, "min": 1, "max": 1000}]},
    "admin_no_mfa": {"label": "מנהל בלי 2FA", "category": "security", "repeat": 7, "fn": _admin_no_mfa, "description": "חשבון עם תפקיד ניהול בלי אימות דו-שלבי", "params": []},
    "users_no_mfa": {"label": "משתמשים בלי 2FA", "category": "security", "repeat": 30, "fn": _users_no_mfa, "description": "",
                     "params": [{"key": "min", "label": "רק כשיש לפחות", "type": "int", "default": 1, "min": 1, "max": 1000}]},
    "admin_added": {"label": "נוסף מנהל", "category": "security", "repeat": 0, "fn": _events(("admin_added",)),
                    "description": "משתמש קיבל תפקיד ניהול (מזוהה בכל סנכרון, ומיומן הביקורת אם יש הרשאה)", "params": [P_AGE]},
    "suspicious_signins": {"label": "כניסות חשודות", "category": "security", "repeat": 0,
                           "fn": _events(("signin_foreign", "signin_travel", "signin_failed", "signin_spray", "signin_risky", "risk_detection", "risky_user")),
                           "description": "כניסה ממדינה חריגה, נסיעה בלתי אפשרית, ניחוש סיסמאות, כניסה / משתמש בסיכון לפי Microsoft",
                           "params": [P_SEVERITY, P_AGE]},
    "legacy_auth": {"label": "כניסה בפרוטוקול ישן", "category": "security", "repeat": 0, "fn": _events(("signin_legacy",)),
                    "description": "IMAP / POP / SMTP AUTH — עוקפים 2FA", "params": [P_AGE]},
    "defender_alerts": {"label": "התראות Microsoft Defender", "category": "security", "repeat": 0, "fn": _events(("defender_alert",)),
                        "description": "", "params": [P_SEVERITY, P_AGE]},
    "mail_forwarding": {"label": "העברת דואר החוצה / כללים חשודים", "category": "security", "repeat": 0,
                        "fn": _events(("mail_forward", "mail_hide_rule")), "description": "כלל שמעביר דואר לכתובת חיצונית או מוחק / מסתיר הודעות",
                        "params": [P_AGE]},
    "risky_apps": {"label": "אפליקציה קיבלה גישה רחבה", "category": "security", "repeat": 0, "fn": _events(("app_consent",)),
                   "description": "אפליקציית צד שלישי עם גישה לדואר / קבצים", "params": [P_SEVERITY, P_AGE]},
    "audit_changes": {"label": "שינויים חשובים בהגדרות", "category": "security", "repeat": 0, "fn": _events(("audit",)),
                      "description": "מדיניות גישה מותנית, הסכמות לאפליקציות, אישורים לאפליקציות, דומיינים", "params": [P_SEVERITY, P_AGE]},
    "secure_score_drop": {"label": "Secure Score ירד", "category": "security", "repeat": 7, "fn": _score_drop, "description": "בהשוואה לשבוע שעבר",
                          "params": [{"key": "points", "label": "ירידה של לפחות (נקודות)", "type": "int", "default": 5, "min": 1, "max": 100}]},
    "mailbox_quota": {"label": "תיבת דואר כמעט מלאה", "category": "usage", "repeat": 14, "fn": _mailbox_quota, "description": "",
                      "params": [{"key": "pct", "label": "אחוז מלא", "type": "int", "default": 90, "min": 50, "max": 100}]},
    "inactive_users": {"label": "משתמשים עם רישיון בלי פעילות", "category": "usage", "repeat": 30, "fn": _inactive, "description": "",
                       "params": [{"key": "days", "label": "ימים בלי פעילות", "type": "int", "default": 60, "min": 7, "max": 365}]},
    "devices_noncompliant": {"label": "מכשירים לא תואמים (Intune)", "category": "usage", "repeat": 14, "fn": _devices, "description": "", "params": []},
    "service_incident": {"label": "תקלה בשירותי Microsoft", "category": "usage", "repeat": 0, "fn": _incidents, "description": "תקלה פתוחה שמשפיעה על הארגון", "params": []},
    "sync_problem": {"label": "החיבור ל-Microsoft 365 נכשל", "category": "sync", "repeat": 1, "fn": _sync_problem, "description": "הסנכרון נכשל או שהאישור בוטל", "params": []},
    "app_secret": {"label": "הסוד של אפליקציית הפורטל עומד לפוג", "category": "sync", "repeat": 7, "fn": None, "global": True,
                   "description": "Client secret של אפליקציית Entra של הפורטל (בדיקה יומית)",
                   "params": [{"key": "days", "label": "ימים לפני", "type": "int", "default": 30, "min": 1, "max": 365}]},
}
CATEGORY_HE = {"licenses": "רישיונות", "security": "אבטחה", "usage": "שימוש ומכשירים", "sync": "חיבור"}


def normalize_params(kind: str, params: dict) -> dict:
    out = {}
    for spec in KINDS[kind]["params"]:
        v = (params or {}).get(spec["key"], spec["default"])
        if spec["type"] == "int":
            try:
                v = max(spec.get("min", 0), min(int(v), spec.get("max", 10 ** 6)))
            except (TypeError, ValueError):
                v = spec["default"]
        elif spec["type"] == "bool":
            v = bool(v)
        elif spec["type"] == "select" and v not in [o[0] for o in spec["options"]]:
            v = spec["default"]
        out[spec["key"]] = v
    return out


def catalog() -> list[dict]:
    return [{"kind": k, "label": v["label"], "description": v["description"], "category": v["category"], "category_he": CATEGORY_HE[v["category"]],
             "repeat": v["repeat"], "global": bool(v.get("global")), "params": v["params"]} for k, v in KINDS.items()]


async def context(db: AsyncSession, tenant: M365Tenant, now: datetime) -> dict:
    q = lambda m: select(m).where(m.tenant_ref == tenant.id)  # noqa: E731
    return {"tenant": tenant, "now": now,
            "users": (await db.execute(q(M365User))).scalars().all(), "skus": (await db.execute(q(M365Sku))).scalars().all(),
            "subs": (await db.execute(q(M365Subscription))).scalars().all(), "devices": (await db.execute(q(M365Device))).scalars().all(),
            "events": (await db.execute(q(M365Event).where(M365Event.last_seen >= now - timedelta(days=60)))).scalars().all()}


def applies(rule: M365AlertRule, tenant: M365Tenant) -> bool:
    return rule.enabled and not KINDS.get(rule.kind, {}).get("global") and rule.kind in KINDS and (rule.tenants is None or tenant.id in (rule.tenants or []))


def evaluate(rule: M365AlertRule, ctx: dict) -> list[dict]:
    return KINDS[rule.kind]["fn"](ctx, normalize_params(rule.kind, rule.params or {}))


async def fresh(db: AsyncSession, rule: M365AlertRule, tenant_ref: Optional[int], items: list[dict], now: datetime) -> list[dict]:
    """Items not sent yet, or sent longer ago than the rule's repeat period."""
    repeat = rule.repeat_days if rule.repeat_days is not None else KINDS[rule.kind]["repeat"]
    sent = {r.item_key: r for r in (await db.execute(select(M365AlertLog).where(
        M365AlertLog.rule_id == rule.id, M365AlertLog.tenant_ref.is_(None) if tenant_ref is None else M365AlertLog.tenant_ref == tenant_ref))).scalars()}
    out = []
    for i in items:
        r = sent.get(i["key"])
        if r is None or (repeat and _aware(r.last_sent_at) <= now - timedelta(days=repeat)):
            out.append(i)
    return out


async def recipients_of(db: AsyncSession, rule: M365AlertRule) -> list[str]:
    from app.services.m365.store import get_or_create, options
    from app.services.system_mail import split_recipients
    return split_recipients(rule.recipients) or split_recipients(options(await get_or_create(db)).get("alert_recipients"))


def render(rule: M365AlertRule, company: str, items: list[dict], link: Optional[str], test: bool = False) -> tuple[str, str]:
    label = KINDS[rule.kind]["label"]
    subject = f"{'[בדיקה] ' if test else ''}Microsoft 365 · {company}: {rule.name or label} ({len(items)})"
    color = {"high": "#c62828", "medium": "#ef6c00", "low": "#546e7a", "info": "#546e7a"}
    rows = "".join(
        f'<tr><td style="padding:6px 10px;border-bottom:1px solid #eee;white-space:nowrap"><span style="color:{color.get(i.get("severity") or "info")};font-weight:700">'
        f'{html.escape(SEV_HE.get(i.get("severity") or "", ""))}</span></td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #eee"><b>{html.escape(i["title"])}</b>'
        f'{"<br><span style=color:#555>" + html.escape(i["detail"]) + "</span>" if i.get("detail") else ""}</td></tr>' for i in items[:200])
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px;color:#222">'
            f'<h2 style="margin:0 0 4px">{html.escape(rule.name or label)}</h2>'
            f'<div style="color:#555;margin-bottom:12px">{html.escape(company)} · Microsoft 365 · {len(items)} פריטים</div>'
            f'<table style="border-collapse:collapse;width:100%;max-width:760px">{rows}</table>'
            + (f'<p style="margin-top:16px"><a href="{html.escape(link)}">פתיחה בפורטל</a></p>' if link else "")
            + '<p style="color:#888;font-size:12px;margin-top:20px">התראה אוטומטית מפורטל השירות. את ההתראות מגדירים ב-Microsoft 365 ← התראות.</p></div>')
    return subject, body


async def _portal_link(db: AsyncSession, tenant: Optional[M365Tenant]) -> Optional[str]:
    from app.models.system_settings import SystemSettings
    s = (await db.execute(select(SystemSettings).limit(1))).scalars().first()
    base = (s.portal_url or "").rstrip("/") if s else ""
    if not base:
        return None
    return f"{base}/m365/companies/{tenant.company_id}" if tenant else f"{base}/admin/modules/m365"


async def send(db: AsyncSession, rule: M365AlertRule, tenant: Optional[M365Tenant], company: str, items: list[dict],
               now: datetime, test: bool = False, to: Optional[list[str]] = None) -> dict:
    """One e-mail; on success (not a test) the items are logged as sent."""
    from sqlalchemy.dialects.postgresql import insert
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    to = to or await recipients_of(db, rule)
    subject, body = render(rule, company, items, await _portal_link(db, tenant), test)
    rec = M365AlertSend(rule_id=rule.id, tenant_ref=tenant.id if tenant else None, company=company, rule_name=rule.name,
                        subject=subject, recipients=", ".join(to), items=[{k: i.get(k) for k in ("title", "detail", "severity")} for i in items[:200]])
    if not to:
        rec.status, rec.error = "error", "אין נמענים — הגדירו נמענים לכלל או נמעני ברירת מחדל"
    else:
        try:
            ok, err = await send_html(await resolve_any_smtp(db), to, subject, body)
        except SmtpNotConfigured as e:
            ok, err = False, str(e)
        rec.status, rec.error = ("test" if test else "sent") if ok else "error", err
        if ok and not test:
            for i in items:
                await db.execute(insert(M365AlertLog).values(rule_id=rule.id, tenant_ref=tenant.id if tenant else None, item_key=i["key"],
                                                             first_sent_at=now, last_sent_at=now, times=1)
                                 .on_conflict_do_update(constraint="uq_m365_alert_item",
                                                        set_={"last_sent_at": now, "times": M365AlertLog.times + 1}))
    db.add(rec)
    await db.commit()
    return {"status": rec.status, "error": rec.error, "recipients": to, "subject": subject, "items": len(items)}


async def run_for_tenant(db: AsyncSession, tenant_id: int, now: Optional[datetime] = None) -> list[dict]:
    """After a sync: every enabled rule of this tenant; returns what was sent. Demo tenants never send."""
    from app.models.company import Company
    now = now or datetime.now(timezone.utc)
    tenant = await db.get(M365Tenant, tenant_id)
    if tenant is None or tenant.mode == "demo":
        return []
    rules = [r for r in (await db.execute(select(M365AlertRule).order_by(M365AlertRule.id))).scalars().all() if applies(r, tenant)]
    if not rules:
        return []
    ctx = await context(db, tenant, now)
    company = (await db.get(Company, tenant.company_id))
    name = company.name if company else tenant.display_name or tenant.tenant_id
    out = []
    for rule in rules:
        try:
            items = await fresh(db, rule, tenant.id, evaluate(rule, ctx), now)
            if items and await recipients_of(db, rule):
                out.append({"rule": rule.name, **await send(db, rule, tenant, name, items, now)})
        except Exception as e:      # one bad rule never stops the others
            log.exception("m365 alert rule %s on tenant %s", rule.id, tenant.id)
            out.append({"rule": rule.name, "status": "error", "error": str(e)[:200]})
    return out


async def run_global(db: AsyncSession, now: Optional[datetime] = None) -> list[dict]:
    """Daily: the portal app's secret."""
    now = now or datetime.now(timezone.utc)
    row = await db.get(M365Settings, 1)
    out = []
    for rule in (await db.execute(select(M365AlertRule).where(M365AlertRule.kind == "app_secret", M365AlertRule.enabled.is_(True)))).scalars():
        items = global_items(rule, row, now)
        items = await fresh(db, rule, None, items, now)
        if items and await recipients_of(db, rule):
            out.append(await send(db, rule, None, "הפורטל", items, now))
    return out


def global_items(rule: M365AlertRule, row: Optional[M365Settings], now: datetime) -> list[dict]:
    days = normalize_params("app_secret", rule.params or {})["days"]
    exp = _aware(row.secret_expires) if row else None
    if exp and exp <= now + timedelta(days=days):
        left = (exp - now).days
        return [_item(f"secret:{exp.date()}", "הסוד (Client secret) של אפליקציית Microsoft 365 של הפורטל",
                      f"פג ב-{exp.date().strftime('%d/%m/%Y')} — {'כבר פג!' if left < 0 else f'בעוד {left} ימים'}. צרו secret חדש ב-Entra ועדכנו בהגדרות.", "high")]
    return []


async def preview(db: AsyncSession, rule: M365AlertRule, now: Optional[datetime] = None) -> list[dict]:
    """What the rule finds now in every tenant it watches (demo included), and what of it would be sent."""
    from app.models.company import Company
    now = now or datetime.now(timezone.utc)
    if KINDS[rule.kind].get("global"):
        items = global_items(rule, await db.get(M365Settings, 1), now)
        return [{"tenant_ref": None, "company": "הפורטל", "items": items, "new": await fresh(db, rule, None, items, now) if rule.id else items}]
    tenants = (await db.execute(select(M365Tenant))).scalars().all()
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    out = []
    for t in tenants:
        if rule.tenants is not None and t.id not in rule.tenants:
            continue
        items = evaluate(rule, await context(db, t, now))
        if items:
            out.append({"tenant_ref": t.id, "company": names.get(t.company_id) or t.display_name, "demo": t.mode == "demo", "items": items,
                        "new": await fresh(db, rule, t.id, items, now) if rule.id else items})
    return out
