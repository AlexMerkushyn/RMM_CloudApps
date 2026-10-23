"""
Everything done in the C-Data module, and by whom (owner 2026-10-23: «в יומן פעולות должны писаться абсолютно все
действия в модуле и кем») — cdata_activity, shown in «יומן פעולות» ← «כל הפעולות במודול».

- Every request to /api/cdata/* is written by the router's dependency `track` (routers/cdata.py): who, from which
  address, what (ROUTES — a Hebrew label and a category), on what (the subscription / customer / company by name),
  details (what the endpoint put in request.state.cd_detail — a summary, a report name, «הופעל»…; a few query values),
  the result (the HTTP status: a refusal for lack of permission is written too) and how long it took.
- Not written: SILENT (the «סנכרון עכשיו» progress poll, the product contents shown on hover). The same screen opened
  by the same person within DEDUPE seconds is written once (category «view»).
- What the system does by itself (the schedule's sync, alert e-mails, the e-mail of an operation) is written by
  `record(...)` with user «מערכת»; the module's switch in «מודולים ואינטגרציות» too (routers/system.py).
- Never a request body, a password or a token. Kept `activity_days` (settings, default 365); cleaned daily.
"""
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select

from app.dependencies import client_ip, get_current_user
from app.models.cdata import CdActivity
from app.models.user import User

log = logging.getLogger(__name__)
DEDUPE = 60
SYSTEM = "מערכת"
CATEGORY = {"view": "צפייה", "live": "קריאה מ-C-Data", "preview": "תצוגה מקדימה", "change": "שינוי ב-C-Data", "export": "ייצוא",
            "settings": "הגדרות", "link": "שיוך", "review": "בדיקת שינויים", "system": "מערכת"}
SILENT = {("GET", "/cdata/sync/status"), ("GET", "/cdata/plans")}
# query values that say what was looked at (a list's own paging / period filters are left out); «false» is never written
QUERY_KEYS = ("period", "kind", "product", "q", "part", "year", "month", "target", "action", "field", "refresh", "source", "entity",
              "include_removed", "state", "unreviewed", "category", "failed", "user")
ROUTES = {
    ("GET", "/cdata/settings"): ("view", "צפייה בהגדרות"),
    ("PUT", "/cdata/settings"): ("settings", "שמירת הגדרות (חיבור, סנכרון, התראות)"),
    ("POST", "/cdata/settings/check"): ("settings", "בדיקת חיבור ל-C-Data"),
    ("PUT", "/cdata/settings/writes"): ("settings", "מתג הבטיחות"),
    ("POST", "/cdata/sync"): ("settings", "הפעלת סנכרון ידני"),
    ("GET", "/cdata/requests"): ("view", "צפייה ביומן הקריאות"),
    ("GET", "/cdata/overview"): ("view", "פתיחת «סקירה»"),
    ("GET", "/cdata/alerts"): ("view", "צפייה בהתראות"),
    ("GET", "/cdata/customers"): ("view", "רשימת הלקוחות"),
    ("GET", "/cdata/customers/{account_id}"): ("view", "פתיחת לקוח"),
    ("GET", "/cdata/customers/{account_id}/live"): ("live", "קריאת משתמשים, מחלקות ואשראי של לקוח"),
    ("PUT", "/cdata/customers/{account_id}/link"): ("link", "שיוך לקוח לחברה"),
    ("DELETE", "/cdata/customers/{account_id}/link"): ("link", "ביטול שיוך לקוח"),
    ("POST", "/cdata/links/accept"): ("link", "אישור הצעות שיוך"),
    ("GET", "/cdata/subscriptions"): ("view", "רשימת המנויים"),
    ("GET", "/cdata/subscriptions/{account_id}"): ("live", "פתיחת מנוי (עם פרטים עדכניים מ-C-Data)"),
    ("GET", "/cdata/subscriptions/{account_id}/enum"): ("live", "קריאת ערכים לטופס פעולה"),
    ("GET", "/cdata/subscriptions/{account_id}/upgrade-fields"): ("live", "קריאת טופס שדרוג"),
    ("GET", "/cdata/invoices/periods"): ("view", "רשימת תקופות החשבוניות"),
    ("GET", "/cdata/invoices"): ("view", "צפייה בחשבוניות"),
    ("GET", "/cdata/invoices/export.xlsx"): ("export", "ייצוא חשבוניות ל-Excel"),
    ("GET", "/cdata/aggregation"): ("live", "שורות החשבונית (Invoice Aggregation)"),
    ("GET", "/cdata/catalog"): ("view", "חיפוש במחירון"),
    ("GET", "/cdata/catalog/info"): ("live", "קריאת תיאור מוצר"),
    ("GET", "/cdata/marketplaces"): ("view", "רשימת המחירונים"),
    ("GET", "/cdata/marketplaces/{marketplace_id}/available"): ("live", "מוצרים שאפשר להוסיף למחירון"),
    ("GET", "/cdata/marketplaces/{marketplace_id}/services"): ("live", "מוצרי המחירון"),
    ("GET", "/cdata/purchase/products"): ("live", "מה הלקוח יכול לרכוש"),
    ("GET", "/cdata/purchase/form"): ("live", "פתיחת טופס רכישה"),
    ("POST", "/cdata/purchase/enum"): ("live", "ערכים מ-Microsoft לטופס רכישה"),
    ("POST", "/cdata/purchase/validate"): ("live", "בדיקת טופס רכישה ב-C-Data"),
    ("GET", "/cdata/reports"): ("view", "רשימת הדוחות"),
    ("POST", "/cdata/reports/run"): ("live", "הרצת דוח"),
    ("POST", "/cdata/reports/export.xlsx"): ("export", "ייצוא דוח ל-Excel"),
    ("GET", "/cdata/product-accounts"): ("live", "כל החשבונות של מוצר"),
    ("GET", "/cdata/admin/credit-orders"): ("view", "הזמנות שממתינות לאישור אשראי"),
    ("GET", "/cdata/admin/roles"): ("view", "תפקידים ומשתמשים ב-C-Data"),
    ("GET", "/cdata/admin/users"): ("view", "המשתמשים שלנו ב-C-Data"),
    ("GET", "/cdata/reseller"): ("view", "פרטי המשווק"),
    ("GET", "/cdata/operations"): ("view", "צפייה בשינויים שנשלחו ל-C-Data"),
    ("GET", "/cdata/changes"): ("view", "צפייה בהיסטוריית השינויים"),
    ("POST", "/cdata/changes/review"): ("review", "סימון שינויים כנבדקו"),
    ("GET", "/cdata/unused"): ("view", "רישיונות פנויים"),
    ("GET", "/cdata/activity"): ("view", "צפייה ביומן הפעולות"),
    ("POST", "/cdata/ops/{kind}/preview"): ("preview", "תצוגה מקדימה"),
    ("POST", "/cdata/ops/{kind}/execute"): ("change", "ביצוע"),
    ("GET", "/cdata/company/{company_id}"): ("view", "«תיק לקוח» ← «רישיונות»"),
}


def route_of(request: Request) -> tuple[str, str]:
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    return request.method, path[path.find("/cdata"):] if "/cdata" in path else path


async def _target(db, path: str, request: Request) -> Optional[str]:
    """the subscription / customer / company the request is about, by name"""
    from app.models.cdata import CdCustomer, CdSubscription
    from app.models.company import Company
    pp, qp = request.path_params, request.query_params
    try:
        if "account_id" in pp and "/subscriptions/" in path:
            s = await db.get(CdSubscription, int(pp["account_id"]))
            c = await db.get(CdCustomer, s.customer_id) if s else None
            return f"{s.display_name} · {c.name if c else s.customer_id}" if s else f"מנוי {pp['account_id']}"
        if "account_id" in pp:
            c = await db.get(CdCustomer, int(pp["account_id"]))
            return c.name if c else f"לקוח {pp['account_id']}"
        if "company_id" in pp:
            from uuid import UUID
            co = await db.get(Company, UUID(str(pp["company_id"])))
            return co.name if co else None
        if qp.get("customer_id"):
            c = await db.get(CdCustomer, int(qp["customer_id"]))
            return c.name if c else f"לקוח {qp['customer_id']}"
        if qp.get("account_id"):
            s = await db.get(CdSubscription, int(qp["account_id"]))
            return s.display_name if s else None
    except (ValueError, TypeError):
        return None
    return None


async def record(db, *, category: str, action: str, user_name: Optional[str] = None, user_id=None, ip: Optional[str] = None,
                 target: Optional[str] = None, detail: Optional[str] = None, method: Optional[str] = None, path: Optional[str] = None,
                 status: Optional[int] = None, duration_ms: Optional[int] = None, commit: bool = True) -> None:
    db.add(CdActivity(at=datetime.now(timezone.utc), user_id=user_id, user_name=(user_name or SYSTEM)[:255], ip=ip, category=category,
                      action=action[:255], target=(target or "")[:255] or None, detail=(detail or "")[:2000] or None, method=method, path=path,
                      status=status, duration_ms=duration_ms))
    if commit:
        await db.commit()


async def record_system(category: str, action: str, detail: Optional[str] = None, user_name: Optional[str] = None, status: int = 200) -> None:
    """a row from Celery / a service, in its own session — never breaks the caller"""
    try:
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            await record(db, category=category, action=action, user_name=user_name, detail=detail, status=status)
    except Exception:
        log.exception("cdata activity (system)")


async def _write_request(request: Request, user: User, status: int, error: Optional[str], ms: int) -> None:
    method, path = route_of(request)
    if (method, path) in SILENT:
        return
    category, label = ROUTES.get((method, path), ("view", f"{method} {path}"))
    if path == "/cdata/subscriptions/{account_id}" and request.query_params.get("live_details") in ("false", "0"):
        category, label = "view", "פתיחת מנוי"
    if path == "/cdata/admin/credit-orders" and request.query_params.get("refresh") in ("true", "1"):
        category = "live"
    if path.startswith("/cdata/ops/{kind}"):
        from app.services.cdata import ops
        kind = request.path_params.get("kind", "")
        label = f"{label}: {ops.OPERATIONS[kind].label if kind in ops.OPERATIONS else kind}"
    state = getattr(request.state, "cd_detail", None)
    query = " · ".join(f"{k}={v}" for k, v in request.query_params.items() if k in QUERY_KEYS and v not in ("", "false", "False", "0"))[:300]
    detail = " · ".join(x for x in (state, query, error) if x)
    from app.db.session import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        target = getattr(request.state, "cd_target", None) or await _target(db, path, request)
        if category == "view" and status < 400:
            since = datetime.now(timezone.utc) - timedelta(seconds=DEDUPE)
            same = (await db.execute(select(CdActivity.id).where(CdActivity.user_name == user.username, CdActivity.path == path,
                                                                CdActivity.target.is_(target) if target is None else CdActivity.target == target[:255],
                                                                CdActivity.at >= since).limit(1))).scalar()
            if same:
                return
        await record(db, category=category, action=label, user_name=user.username, user_id=user.id, ip=client_ip(request), target=target,
                     detail=detail, method=method, path=path, status=status, duration_ms=ms)


async def track(request: Request, user: User = Depends(get_current_user)):
    """the router dependency: every request of the module, after it ran (a refusal included)"""
    started, status, error = time.monotonic(), 200, None
    try:
        yield
    except HTTPException as e:
        status, error = e.status_code, str(e.detail)[:300]
        raise
    except Exception as e:
        status, error = 500, type(e).__name__
        raise
    finally:
        try:
            await _write_request(request, user, status, error, int((time.monotonic() - started) * 1000))
        except Exception:
            log.exception("cdata activity")


async def cleanup(db, days: int) -> int:
    r = await db.execute(delete(CdActivity).where(CdActivity.at < datetime.now(timezone.utc) - timedelta(days=days)))
    await db.commit()
    return r.rowcount or 0


def out(a: CdActivity) -> dict:
    return {"id": a.id, "at": a.at.isoformat() if a.at else None, "user_name": a.user_name, "ip": a.ip, "category": a.category,
            "action": a.action, "target": a.target, "detail": a.detail, "status": a.status, "duration_ms": a.duration_ms}
