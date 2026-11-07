"""
Ready reports over the local Microsoft 365 copy (docs/m365/README.md § דוחות): rows for the screen and Excel / CSV.
Every report runs for all connected tenants or for one; nothing is read from Microsoft here.
"""
import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.m365 import M365Sku, M365Subscription, M365Tenant, M365User
from app.services.m365.sync import last_seen
from app.utils.spreadsheet import safe_row

KIND_HE = {"person": "משתמש", "unlicensed": "ללא רישיון", "shared": "תיבה משותפת", "room": "חדר / ציוד", "guest": "אורח"}
MFA_HE = {"protected": "מופעל ונאכף", "registered": "רשום — לא נאכף", "missing": "לא רשום", "unknown": "לא ידוע"}
METHOD_HE = {"authenticator": "Authenticator", "phone": "SMS / שיחה", "fido2": "מפתח FIDO2", "hello": "Windows Hello",
             "otp": "קוד חד-פעמי", "passkey": "Passkey", "email": "דוא\"ל", "tap": "קוד זמני"}
SUB_STATUS_HE = {"Enabled": "פעיל", "Warning": "בתקופת חסד", "Suspended": "מושעה", "Deleted": "נמחק", "LockedOut": "נעול", "Expired": "פג תוקף"}
GB = 1024 ** 3


def _c(key, label, kind="text"):
    return {"key": key, "label": label, "kind": kind}


REPORTS = {
    "users": {"title": "כל המשתמשים", "group": "משתמשים", "description": "כל המשתמשים של כל הלקוחות: סוג, רישיונות, 2FA, פעילות ותיבת דואר",
              "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("kind", "סוג"), _c("enabled", "פעיל", "bool"),
                          _c("job", "תפקיד"), _c("department", "מחלקה"), _c("licenses", "רישיונות"), _c("license_date", "חידוש / סיום רישיון", "date"),
                          _c("mfa", "2FA"), _c("methods", "שיטות"), _c("admin", "הרשאות ניהול"), _c("last_seen", "פעילות אחרונה", "date"),
                          _c("mailbox_used", "תיבת דואר", "bytes"), _c("mobile", "נייד"), _c("created", "נוצר", "date")]},
    "mfa": {"title": "משתמשים ללא 2FA", "group": "אבטחה", "description": "משתמשים פעילים עם רישיון שלא רשמו אימות דו-שלבי — קודם כל מנהלים",
            "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("admin", "הרשאות ניהול"), _c("licenses", "רישיונות"),
                        _c("per_user", "MFA אישי"), _c("last_seen", "פעילות אחרונה", "date")]},
    "admins": {"title": "בעלי הרשאות ניהול", "group": "אבטחה", "description": "מי מנהל כל טננט, עם מצב ה-2FA שלו",
               "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("roles", "תפקידים"), _c("mfa", "2FA"),
                           _c("enabled", "פעיל", "bool"), _c("last_seen", "פעילות אחרונה", "date")]},
    "security": {"title": "סיכום אבטחה לפי חברה", "group": "אבטחה", "description": "שורה לכל חברה: 2FA, מנהלים, ברירות מחדל לאבטחה, מדיניות גישה",
                 "columns": [_c("company", "חברה"), _c("tenant", "טננט"), _c("people", "משתמשים", "int"), _c("mfa_missing", "ללא 2FA", "int"),
                             _c("mfa_pct", "עם 2FA", "pct"), _c("admins", "מנהלים", "int"), _c("admins_no_mfa", "מנהלים ללא 2FA", "int"),
                             _c("security_defaults", "Security defaults", "bool"), _c("ca_mfa", "גישה מותנית עם MFA", "bool"),
                             _c("inactive", "לא פעילים 30 יום", "int"), _c("guests", "אורחים", "int")]},
    "licenses": {"title": "ניצול רישיונות", "group": "רישיונות", "description": "לכל חברה ומוצר: כמה נרכשו, כמה בשימוש וכמה פנויים (כסף שמתבזבז)",
                 "columns": [_c("company", "חברה"), _c("product", "מוצר"), _c("total", "נרכשו", "int"), _c("used", "בשימוש", "int"),
                             _c("free", "פנויים", "int"), _c("pct", "ניצול", "pct"), _c("status", "מצב"), _c("next_date", "חידוש / סיום", "date")]},
    "renewals": {"title": "חידושים וסיומי מנויים", "group": "רישיונות", "description": "כל המנויים לפי מועד החידוש או הסיום הקרוב, כולל ניסיון ותקופת חסד",
                 "columns": [_c("company", "חברה"), _c("product", "מוצר"), _c("total", "רישיונות", "int"), _c("status", "מצב"),
                             _c("trial", "ניסיון", "bool"), _c("next_date", "תאריך", "date"), _c("days", "ימים", "int")]},
    "disabled_licensed": {"title": "חסומים עם רישיון", "group": "רישיונות", "description": "משתמשים חסומים או שנמחקו ועדיין מחזיקים רישיון בתשלום",
                          "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("licenses", "רישיונות"),
                                      _c("last_seen", "פעילות אחרונה", "date")]},
    "inactive": {"title": "לא פעילים 30+ יום", "group": "משתמשים", "description": "משתמשים פעילים עם רישיון שלא נכנסו ולא עבדו 30 יום ויותר",
                 "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("licenses", "רישיונות"),
                             _c("last_sign_in", "כניסה אחרונה", "date"), _c("last_seen", "פעילות אחרונה", "date"), _c("days", "ימים", "int")]},
    "mailboxes": {"title": "תיבות דואר", "group": "משתמשים", "description": "נפח כל תיבה מול המכסה — כולל משותפות; קודם הקרובות למכסה",
                  "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "תיבה"), _c("type", "סוג"), _c("used", "בשימוש", "bytes"),
                              _c("quota", "מכסה", "bytes"), _c("pct", "ניצול", "pct"), _c("items", "פריטים", "int"), _c("onedrive", "OneDrive", "bytes")]},
    "guests": {"title": "משתמשים אורחים", "group": "משתמשים", "description": "חשבונות חיצוניים עם גישה לטננט",
               "columns": [_c("company", "חברה"), _c("name", "שם"), _c("upn", "משתמש"), _c("mail", "דוא\"ל"), _c("created", "נוצר", "date"),
                           _c("last_seen", "פעילות אחרונה", "date")]},
}


async def load(db: AsyncSession, tenant_ref: Optional[int] = None) -> dict:
    q = select(M365Tenant)
    if tenant_ref:
        q = q.where(M365Tenant.id == tenant_ref)
    tenants = (await db.execute(q)).scalars().all()
    ids = [t.id for t in tenants]
    names = dict((await db.execute(select(Company.id, Company.name).where(Company.id.in_([t.company_id for t in tenants])))).all()) if tenants else {}
    users = (await db.execute(select(M365User).where(M365User.tenant_ref.in_(ids)))).scalars().all() if ids else []
    skus = (await db.execute(select(M365Sku).where(M365Sku.tenant_ref.in_(ids)))).scalars().all() if ids else []
    subs = (await db.execute(select(M365Subscription).where(M365Subscription.tenant_ref.in_(ids)))).scalars().all() if ids else []
    return {"tenants": {t.id: t for t in tenants}, "company": {t.id: names.get(t.company_id, "—") + (f" ({t.label})" if t.label else "") for t in tenants},
            "users": users, "skus": skus, "subs": subs}


def user_row(u: M365User, data: dict) -> dict:
    """One user for the screen (shared by the users grid and the reports)."""
    skus = {(s.tenant_ref, s.sku_id): s for s in data["skus"]}
    lic = [skus.get((u.tenant_ref, l)) for l in u.licenses or []]
    lic_named = [{"sku_id": l, "name": s.name if s else "רישיון לא מזוהה", "free": bool(s and s.free),
                  "next_date": s.next_date.isoformat() if s and s.next_date else None} for l, s in zip(u.licenses or [], lic)]
    paid_dates = [s.next_date for s in lic if s and not s.free and s.next_date]
    mb = u.mailbox or {}
    seen = last_seen(u)
    mfa = u.mfa or {}
    return {
        "id": u.id, "object_id": u.object_id, "tenant_ref": u.tenant_ref, "company_id": str(data["tenants"][u.tenant_ref].company_id),
        "company": data["company"].get(u.tenant_ref, "—"), "name": u.display_name or u.upn, "upn": u.upn, "mail": u.mail,
        "job": u.job_title, "department": u.department, "office": u.office, "manager": u.manager, "mobile": u.mobile_phone,
        "phones": u.business_phones or [], "enabled": bool(u.enabled), "kind": u.kind, "kind_he": KIND_HE.get(u.kind or "", u.kind),
        "licenses": lic_named, "license_names": ", ".join(l["name"] for l in lic_named if not l["free"]) or ("—" if not lic_named else ", ".join(l["name"] for l in lic_named)),
        "license_date": min(paid_dates).isoformat() if paid_dates else None,
        "mfa": mfa, "mfa_status": mfa.get("status", "unknown"), "mfa_he": MFA_HE.get(mfa.get("status", "unknown")),
        "methods": ", ".join(METHOD_HE.get(m, m) for m in mfa.get("methods") or [] if m != "email") or "—",
        "admin_roles": u.admin_roles or [], "last_sign_in": u.last_sign_in.isoformat() if u.last_sign_in else None,
        "last_seen": seen.isoformat() if seen else None, "activity": u.last_activity or {},
        "mailbox": mb, "mailbox_used": mb.get("used"), "mailbox_quota": mb.get("quota"),
        "mailbox_pct": round(100 * mb["used"] / mb["quota"]) if mb.get("quota") else None,
        "onedrive_used": (u.onedrive or {}).get("used"), "created": u.created.isoformat() if u.created else None,
        "password_changed": u.password_changed.isoformat() if u.password_changed else None,
        "deleted_at": u.deleted_at.isoformat() if u.deleted_at else None, "usage_location": u.usage_location, "city": u.city,
    }


def build(key: str, data: dict) -> dict:
    if key not in REPORTS:
        raise KeyError(key)
    now = datetime.now(timezone.utc)
    users = [u for u in data["users"] if u.deleted_at is None or key == "disabled_licensed"]
    rows: list = []
    U = lambda u: user_row(u, data)  # noqa: E731
    if key == "users":
        for u in users:
            r = U(u)
            rows.append({**r, "kind": r["kind_he"], "licenses": r["license_names"], "mfa": r["mfa_he"], "admin": ", ".join(r["admin_roles"])})
    elif key == "mfa":
        for u in users:
            if u.kind == "person" and u.enabled and (u.mfa or {}).get("status") == "missing":
                r = U(u)
                rows.append({**r, "admin": ", ".join(r["admin_roles"]), "licenses": r["license_names"], "per_user": (u.mfa or {}).get("per_user") or "—"})
        rows.sort(key=lambda r: (not r["admin"], r["company"], r["name"] or ""))
    elif key == "admins":
        for u in users:
            if u.admin_roles:
                r = U(u)
                rows.append({**r, "roles": ", ".join(u.admin_roles), "mfa": r["mfa_he"]})
    elif key == "security":
        for t in data["tenants"].values():
            s, sec = t.summary or {}, t.security or {}
            people = s.get("enabled") or 0
            rows.append({"company": data["company"][t.id], "tenant": t.display_name or t.default_domain, "people": people,
                         "mfa_missing": s.get("mfa_missing"), "mfa_pct": round(100 * (people - (s.get("mfa_missing") or 0)) / people) if people else None,
                         "admins": s.get("admins"), "admins_no_mfa": s.get("admins_no_mfa"), "security_defaults": sec.get("security_defaults"),
                         "ca_mfa": sec.get("ca_mfa_all"), "inactive": s.get("inactive_30"), "guests": s.get("guests")})
    elif key == "licenses":
        for s in data["skus"]:
            if s.free:
                continue
            rows.append({"company": data["company"][s.tenant_ref], "product": s.name, "total": s.enabled_units, "used": s.consumed_units,
                         "free": max(0, s.enabled_units - s.consumed_units), "pct": round(100 * s.consumed_units / s.enabled_units) if s.enabled_units else None,
                         "status": SUB_STATUS_HE.get(s.status or "", s.status), "next_date": s.next_date.isoformat() if s.next_date else None})
        rows.sort(key=lambda r: (-r["free"], r["company"]))
    elif key == "renewals":
        for s in data["subs"]:
            rows.append({"company": data["company"][s.tenant_ref], "product": s.name, "total": s.total, "status": SUB_STATUS_HE.get(s.status or "", s.status),
                         "trial": s.trial, "next_date": s.next_date.isoformat() if s.next_date else None,
                         "days": (s.next_date - now).days if s.next_date else None, "_status": s.status})
        rows.sort(key=lambda r: (r["next_date"] is None, r["next_date"] or ""))
    elif key == "disabled_licensed":
        paid = {(s.tenant_ref, s.sku_id) for s in data["skus"] if not s.free}
        for u in data["users"]:
            if (not u.enabled or u.deleted_at) and any((u.tenant_ref, l) in paid for l in u.licenses or []):
                rows.append({**U(u), "licenses": U(u)["license_names"]})
    elif key == "inactive":
        for u in users:
            if u.kind != "person" or not u.enabled:
                continue
            seen = last_seen(u)
            if seen is None or seen < now - timedelta(days=30):
                r = U(u)
                rows.append({**r, "licenses": r["license_names"], "days": (now - seen).days if seen else None})
        rows.sort(key=lambda r: -(r["days"] if r["days"] is not None else 10 ** 6))
    elif key == "mailboxes":
        for u in users:
            mb = u.mailbox or {}
            if not mb.get("quota") and not mb.get("used"):
                continue
            rows.append({"company": data["company"][u.tenant_ref], "name": u.display_name, "upn": u.upn, "type": mb.get("type") or KIND_HE.get(u.kind or ""),
                         "used": mb.get("used"), "quota": mb.get("quota"), "pct": round(100 * mb["used"] / mb["quota"]) if mb.get("quota") else None,
                         "items": mb.get("items"), "onedrive": (u.onedrive or {}).get("used")})
        rows.sort(key=lambda r: -(r["pct"] or 0))
    elif key == "guests":
        rows = [U(u) for u in users if u.kind == "guest"]
    meta = REPORTS[key]
    return {"key": key, "title": meta["title"], "columns": meta["columns"], "rows": rows, "count": len(rows), "generated_at": now.isoformat()}


def _fmt(v, kind):
    if v is None or v == "":
        return ""
    if kind == "bool":
        return "כן" if v else "לא"
    if kind == "date":
        try:
            return datetime.fromisoformat(str(v)).strftime("%d/%m/%Y")
        except ValueError:
            return str(v)
    if kind == "bytes":
        return round(v / GB, 1)
    if kind == "pct":
        return f"{v}%"
    return v


def to_csv(rep: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(safe_row([c["label"] + (" (GB)" if c["kind"] == "bytes" else "") for c in rep["columns"]]))
    for r in rep["rows"]:
        w.writerow(safe_row([_fmt(r.get(c["key"]), c["kind"]) for c in rep["columns"]]))
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(rep: dict, subtitle: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "דוח"
    ws.sheet_view.rightToLeft = True
    ws.append(safe_row([rep["title"]]))
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(safe_row([f"הופק: {datetime.now().strftime('%d/%m/%Y %H:%M')} · {rep['count']} שורות · {subtitle} · נתונים מ-Microsoft 365 (קריאה בלבד)"]))
    ws.append([])
    ws.append(safe_row([c["label"] + (" (GB)" if c["kind"] == "bytes" else "") for c in rep["columns"]]))
    hdr = ws.max_row
    for cell in ws[hdr]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    warn = PatternFill("solid", fgColor="FFE699")
    bad = PatternFill("solid", fgColor="F8CBAD")
    for r in rep["rows"]:
        ws.append(safe_row([_fmt(r.get(c["key"]), c["kind"]) for c in rep["columns"]]))
        fill = None
        if rep["key"] == "renewals" and r.get("days") is not None:
            fill = bad if r["days"] <= 14 or r.get("_status") not in ("Enabled",) else warn if r["days"] <= 45 else None
        if rep["key"] in ("mfa", "admins") and (r.get("admin") or (rep["key"] == "admins" and r.get("mfa") == "לא רשום")):
            fill = bad
        if fill:
            for cell in ws[ws.max_row]:
                cell.fill = fill
    for i, c in enumerate(rep["columns"], start=1):
        width = max([len(str(c["label"]))] + [len(str(_fmt(r.get(c["key"]), c["kind"]))) for r in rep["rows"][:300]])
        ws.column_dimensions[get_column_letter(i)].width = max(10, min(45, width + 2))
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(len(rep['columns']))}{max(hdr, ws.max_row)}"
    ws.freeze_panes = ws.cell(hdr + 1, 1)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
