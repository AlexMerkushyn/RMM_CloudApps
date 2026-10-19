"""m365_settings row, the Graph client of a tenant (with the request log), the consent URL and the redirect address."""
from typing import Optional
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.m365 import M365Request, M365Settings, M365Tenant
from app.services.m365.demo import DemoGraph
from app.services.m365.graph import GRAPH, LOGIN, GraphClient, GraphError
from app.services.mail2priority.settings_store import decrypt

CONSENT_PATH = "/m365/consent"

DEFAULT_OPTIONS = {
    "sync_hour": 2,               # daily sync of every tenant at this hour (Israel time)
    "import_unlicensed": False,   # also members without a paid license (shared mailboxes / rooms / guests never)
    "auto_deactivate": True,      # a user who left → INACTIVE in Priority automatically (owner's choice 2026-10-05)
    "fill_home": True,            # fill «דף הבית» of the company (domains, address, licenses…) after every sync
    "redirect_base": "",          # the portal's public address for the consent redirect; empty = system portal URL / origin
    # security (docs/m365/SECURITY.md); allowed_countries can be overridden per tenant (m365_tenants.options)
    "allowed_countries": ["IL"],  # a successful sign-in from another country is suspicious
    "signin_days": 7,             # sign-ins read on every sync
    "failed_per_user": 10,        # failed sign-ins of one user in that period → event
    "spray_users": 5,             # failures of that many users from one IP → password spray
    "travel_hours": 3,            # two countries within N hours → impossible travel
    "alert_recipients": "",       # default recipients of the e-mail alerts (m365_alert_rules)
    # the company name opens the customer's Microsoft 365 admin center (2026-10-10):
    # partner = GDAP / delegated admin of a CSP partner (opens directly in the customer's tenant); direct = sign in as the customer's admin
    "admin_link": "partner",
}


def admin_url(tenant_id: str, mode: str) -> str:
    if mode == "direct":
        return "https://admin.microsoft.com/"
    return f"https://admin.microsoft.com/Partner/BeginClientSession.aspx?CTID={tenant_id}&CSDEST=o365admincenter"


async def get_or_create(db: AsyncSession) -> M365Settings:
    row = await db.get(M365Settings, 1)
    if row is None:
        row = M365Settings(id=1, options=dict(DEFAULT_OPTIONS))
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def options(row: M365Settings) -> dict:
    return {**DEFAULT_OPTIONS, **(row.options or {})}


def _audit():
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(M365Request(**{k: entry.get(k) for k in ("tenant_id", "method", "path", "status", "duration_ms", "error")}))
            await db.commit()
    return write


def build_client(row: M365Settings, tenant: M365Tenant):
    if tenant.mode == "demo":
        return DemoGraph(tenant.tenant_id)
    if tenant.mode == "own":
        secret = decrypt(tenant.own_secret_enc)
        if not tenant.own_client_id or not secret:
            raise GraphError("חסרים פרטי האפליקציה של הלקוח (Client ID / secret)")
        return GraphClient(tenant.tenant_id, tenant.own_client_id, secret, on_request=_audit())
    secret = decrypt(row.client_secret_enc)
    if not row.client_id or not secret:
        raise GraphError("אפליקציית Microsoft 365 של הפורטל לא הוגדרה (Microsoft 365 ← חיבור והגדרות)")
    return GraphClient(tenant.tenant_id, row.client_id, secret, on_request=_audit())


def clean_redirect_base(value) -> str:
    """«כתובת הפורטל לחזרה מ-Microsoft» is only the portal's address: https://host[:port]. A pasted full Redirect URI
    (…/m365/consent) is cut to the address; another path is refused (owner 2026-10-19: the path saved in it made Microsoft
    return to /m365/consent/m365/consent — the general M365 page opened and the connection silently never finished)."""
    from urllib.parse import urlsplit
    base = str(value or "").strip().rstrip("/")
    if not base:
        return ""
    u = urlsplit(base)
    if u.scheme != "https" or not u.hostname or u.query or u.fragment:
        raise ValueError("כתובת הפורטל לחזרה מ-Microsoft חייבת להיות https://שם-הפורטל[:פורט], בלי נתיב")
    path = u.path.rstrip("/")
    if path == CONSENT_PATH:
        path = ""
    if path:
        raise ValueError("רק כתובת הפורטל, בלי נתיב (למשל https://portal.cloudapps.co.il:4444) — הפורטל מוסיף /m365/consent בעצמו")
    return f"https://{u.netloc}"


def _with_consent(base: str) -> str:
    base = (base or "").rstrip("/")
    if base.endswith(CONSENT_PATH):                 # a full Redirect URI saved before the check above
        base = base[: -len(CONSENT_PATH)].rstrip("/")
    return base + CONSENT_PATH


async def redirect_uri(db: AsyncSession, row: M365Settings, request=None) -> str:
    """The address Microsoft returns the BROWSER to after the admin consent (every one must be registered in the app):
    the tunnel's for an admin who works through Cloudflare, the direct one otherwise — with hybrid remote access the
    direct address is closed to him (owner 2026-10-18; services/portal_address.browser_base, like Duo)."""
    from app.services.portal_address import browser_base
    return _with_consent(await browser_base(db, request, options(row).get("redirect_base") or ""))


async def redirect_uris(db: AsyncSession, row: M365Settings, request=None) -> list[str]:
    """Every Redirect URI to register in the portal's app: the direct address (or «redirect_base») and the tunnel's."""
    from app.services.portal_address import both_bases
    bases = [(options(row).get("redirect_base") or "").strip().rstrip("/")] + await both_bases(db, request)
    return list(dict.fromkeys(_with_consent(b) for b in bases if b))


def consent_url(client_id: str, redirect: str, state: str) -> str:
    q = urlencode({"client_id": client_id, "scope": f"{GRAPH}/.default", "redirect_uri": redirect, "state": state})
    return f"{LOGIN}/organizations/v2.0/adminconsent?{q}"
