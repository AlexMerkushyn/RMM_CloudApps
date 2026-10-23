"""C-Data settings (cdata_settings, one row), their defaults, and the client built from them with the request log."""
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdRequest, CdSettings
from app.services.cdata.client import DEFAULT_URL, CdClient, CdError
from app.services.mail2priority.settings_store import decrypt

DEFAULTS = {
    "customers_minutes": 60,        # customers + subscriptions
    "invoices_hours": 24,           # the closed month, the preview, the aggregation
    "catalog_hours": 168,           # marketplaces, prices (≈2 MB) — once a week
    "history_months": 12,           # closed invoices kept / fetched back
    "activity_days": 365,           # «יומן פעולות» — everything done in the module (services/cdata/activity.py)
    "alerts": {
        "enabled": True,
        "recipients": "",           # empty = the Creator group
        "renewal_days": [30, 7],    # NCE term ends — decide quantity / renew
        "renewal_monthly": False,   # monthly-commitment (P1M) subscriptions «renew» every month — off: no alert for them
        "refund_window": True,      # a purchase / increase still inside its full-refund window
        "failed_provisioning": True,
        "credit_percent": 90,       # a customer used this share of its credit limit
        "price_protection_days": 30,
        "outside_changes": True,    # a change in the account no portal operation explains — the bell and an e-mail right after the read
        "unused_licences": True,    # licences bought through C-Data and not assigned in the tenant (linked companies with Microsoft 365)
    },
}


def normalize(opts) -> dict:
    o = {**DEFAULTS, **{k: v for k, v in (opts or {}).items() if k in DEFAULTS and k != "alerts"}}
    a = {**DEFAULTS["alerts"], **((opts or {}).get("alerts") or {})}
    clamp = lambda v, lo, hi, d: max(lo, min(int(v), hi)) if str(v).lstrip("-").isdigit() else d  # noqa: E731
    o["customers_minutes"] = clamp(o["customers_minutes"], 0, 1440, 60)
    o["invoices_hours"] = clamp(o["invoices_hours"], 0, 720, 24)
    o["catalog_hours"] = clamp(o["catalog_hours"], 0, 2160, 168)
    o["history_months"] = clamp(o["history_months"], 1, 36, 12)
    o["activity_days"] = clamp(o["activity_days"], 30, 3650, 365)
    a["enabled"] = bool(a["enabled"])
    a["recipients"] = str(a.get("recipients") or "")[:2000]
    a["renewal_days"] = sorted({clamp(d, 1, 180, 30) for d in (a.get("renewal_days") or [])}, reverse=True)[:5]
    a["refund_window"], a["failed_provisioning"] = bool(a["refund_window"]), bool(a["failed_provisioning"])
    a["renewal_monthly"] = bool(a["renewal_monthly"])
    a["outside_changes"], a["unused_licences"] = bool(a["outside_changes"]), bool(a["unused_licences"])
    a["credit_percent"] = clamp(a["credit_percent"], 0, 100, 90)
    a["price_protection_days"] = clamp(a["price_protection_days"], 0, 365, 30)
    o["alerts"] = a
    return o


async def get_or_create(db: AsyncSession) -> CdSettings:
    row = await db.get(CdSettings, 1)
    if row is None:
        row = CdSettings(id=1, base_url=DEFAULT_URL, options=normalize({}), last_sync={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def configured(row: Optional[CdSettings]) -> bool:
    return bool(row and row.base_url and row.username and row.password_enc)


def _audit(source: str, user_name: Optional[str]):
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(CdRequest(source=source, user_name=user_name, **entry))
            await db.commit()
    return write


def build_client(row: CdSettings, source: str, user_name: Optional[str] = None, *, base_url: Optional[str] = None,
                 username: Optional[str] = None, password: Optional[str] = None) -> CdClient:
    password = password or (decrypt(row.password_enc) if row.password_enc else "")
    if not (base_url or row.base_url) or not (username or row.username) or not password:
        raise CdError("החיבור ל-C-Data לא הוגדר (כתובת, משתמש וסיסמה)")
    return CdClient(base_url or row.base_url, username or row.username, password, on_request=_audit(source, user_name))
