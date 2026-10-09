"""
Microsoft Graph client for the customers' tenants — READ-ONLY by construction (docs/m365/README.md).

Nothing is ever changed in Microsoft 365: the client sends GET requests only. The two POSTs it makes change nothing:
the OAuth2 token request (login.microsoftonline.com/<tenant>/oauth2/v2.0/token) and JSON batching (/$batch), which
is refused locally unless every request inside it is a GET. Any other method raises ReadOnlyViolation before a byte
leaves the server. Every call is written to m365_requests (through `on_request`).

Auth: client credentials of the portal's multi-tenant Entra app (or the customer's own app), one token per tenant,
cached until 5 minutes before it ends. The token's `roles` claim = the application permissions the tenant granted.
Throttling: 429 / 503 / 504 are retried (Retry-After, up to 3 times).
"""
import asyncio
import base64
import csv
import io
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import httpx

log = logging.getLogger(__name__)

LOGIN = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com"
TIMEOUT = 60.0
PATH_RE = re.compile(r"^/(v1\.0|beta)/[A-Za-z0-9_./\-~%()'=,$]+$")
TENANT_RE = re.compile(r"^[0-9a-fA-F-]{36}$|^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

# The application permissions the portal asks for (Microsoft Graph) and what each one gives
PERMISSIONS = [
    ("User.Read.All", "משתמשים, פרטים, טלפונים, מנהלים, רישיונות של כל משתמש"),
    ("Directory.Read.All", "מנויים ומועדי חידוש, תפקידי ניהול, דומיינים"),
    ("Organization.Read.All", "פרטי הארגון ורישיונות שנרכשו"),
    ("AuditLog.Read.All", "כניסה אחרונה ודוח רישום 2FA (דורש Entra ID P1 בטננט)"),
    ("UserAuthenticationMethod.Read.All", "שיטות 2FA של כל משתמש ומצב MFA אישי"),
    ("Reports.Read.All", "פעילות אחרונה בשירותים, נפח תיבות דואר ו-OneDrive"),
    ("Policy.Read.All", "ברירות מחדל לאבטחה ומדיניות גישה מותנית"),
    # security (2026-10-09, docs/m365/SECURITY.md) — every one is optional: without it that part is just not shown
    ("SecurityEvents.Read.All", "Secure Score והפעולות המומלצות לשיפור"),
    ("SecurityAlert.Read.All", "התראות Microsoft Defender"),
    ("IdentityRiskyUser.Read.All", "משתמשים בסיכון (Entra ID Protection, פרטים מלאים ב-P2)"),
    ("IdentityRiskEvent.Read.All", "זיהויי סיכון בכניסות (P2)"),
    ("MailboxSettings.Read", "כללי דואר: העברה החוצה וכללים שמסתירים הודעות"),
    ("ServiceHealth.Read.All", "תקלות פתוחות בשירותי Microsoft"),
    ("DeviceManagementManagedDevices.Read.All", "מכשירים ב-Intune: תאימות, הצפנה, סנכרון"),
]

AADSTS = {
    "AADSTS700016": ("האפליקציה לא מאושרת בטננט של הלקוח (אולי האישור בוטל) — חברו מחדש באישור מנהל", "revoked"),
    "AADSTS7000215": ("ה-Client secret שגוי — בדקו את ההגדרות", "error"),
    "AADSTS7000222": ("תוקף ה-Client secret הסתיים — צרו secret חדש ועדכנו בהגדרות", "error"),
    "AADSTS90002": ("הטננט לא נמצא", "error"),
    "AADSTS900023": ("מזהה טננט לא תקין", "error"),
    "AADSTS65001": ("חסר אישור מנהל לאפליקציה בטננט — חברו מחדש באישור מנהל", "revoked"),
    "AADSTS500011": ("שירות Microsoft Graph לא זמין בטננט", "error"),
    "AADSTS53003": ("הגישה נחסמה במדיניות גישה מותנית של הלקוח", "error"),
}


class GraphError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, code: str = "", state: str = "error"):
        super().__init__(message)
        self.status = status
        self.code = code
        self.state = state      # error | revoked (the tenant withdrew the consent)


class ReadOnlyViolation(GraphError):
    """An attempt to send something that could change data in Microsoft 365 — refused locally."""


def clean_path(path: str) -> str:
    path = (path or "").strip()
    if path.startswith("http"):
        if not path.startswith(GRAPH + "/"):
            raise ReadOnlyViolation(f"כתובת מחוץ ל-Microsoft Graph: {path[:120]}")
        path = path[len(GRAPH):]
    if ".." in path or not PATH_RE.match(path.split("?")[0]):
        raise ReadOnlyViolation(f"נתיב לא מותר: {path[:120]}")
    return path


def token_roles(token: str) -> list[str]:
    """`roles` of an access token (not verified — only to show which permissions the tenant granted)."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return sorted(json.loads(base64.urlsafe_b64decode(payload)).get("roles") or [])
    except Exception:
        return []


def _error_text(r: httpx.Response) -> tuple[str, str]:
    try:
        body = r.json()
    except ValueError:
        return f"HTTP {r.status_code}: {r.text[:200]}", ""
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return f"HTTP {r.status_code}: {err.get('message') or err.get('code')}"[:400], str(err.get("code") or "")
    if isinstance(body, dict) and body.get("error_description"):
        desc = str(body["error_description"])
        code = (re.search(r"AADSTS\d+", desc) or [""])[0]
        return desc.split("\r\n")[0][:400], code
    return f"HTTP {r.status_code}", ""


@dataclass
class GraphClient:
    tenant_id: str
    client_id: str
    client_secret: str
    on_request: Optional[Callable[[dict], Any]] = None
    roles: list = field(default_factory=list)
    _token: Optional[tuple] = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self):
        if not TENANT_RE.match(self.tenant_id or ""):
            raise GraphError("מזהה טננט לא תקין")
        if not self.client_id or not self.client_secret:
            raise GraphError("חסרים Client ID או Client secret")

    async def _audit(self, **entry):
        if self.on_request:
            try:
                res = self.on_request({"tenant_id": self.tenant_id, **entry})
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                log.exception("m365 audit hook failed")

    async def token(self) -> str:
        if self._token and self._token[1] - 300 > time.time():
            return self._token[0]
        async with self._lock:
            if self._token and self._token[1] - 300 > time.time():
                return self._token[0]
            path = f"/{self.tenant_id}/oauth2/v2.0/token"
            started = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                    # the token request changes nothing in the tenant
                    r = await c.post(LOGIN + path, data={"client_id": self.client_id, "client_secret": self.client_secret,
                                                          "scope": f"{GRAPH}/.default", "grant_type": "client_credentials"})
            except httpx.HTTPError as e:
                await self._audit(method="POST", path=path, status=None, duration_ms=int((time.monotonic() - started) * 1000), error=type(e).__name__)
                raise GraphError(f"אין חיבור ל-Microsoft: {type(e).__name__}")
            text, code = ("", "") if r.status_code < 400 else _error_text(r)
            await self._audit(method="POST", path=path, status=r.status_code, duration_ms=int((time.monotonic() - started) * 1000), error=text or None)
            if r.status_code >= 400:
                msg, state = AADSTS.get(code, (text, "error"))
                raise GraphError(msg, r.status_code, code, state)
            body = r.json()
            self._token = (body["access_token"], time.time() + float(body.get("expires_in") or 3600))
            self.roles = token_roles(body["access_token"])
            return self._token[0]

    async def _send(self, method: str, path: str, *, json_body: Any = None, headers: Optional[dict] = None, raw: bool = False) -> Any:
        if method != "GET" and not (method == "POST" and re.fullmatch(r"/(v1\.0|beta)/\$batch", path)):
            raise ReadOnlyViolation(f"פעולת {method} חסומה: האינטגרציה עם Microsoft 365 היא לקריאה בלבד")
        token = await self.token()
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json", **(headers or {})}
        for attempt in range(4):
            started = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=raw) as c:
                    # follow_redirects only for reports: their CSV is a pre-signed download URL (httpx drops the
                    # Authorization header when the redirect leaves graph.microsoft.com)
                    r = await c.request(method, GRAPH + path, json=json_body, headers=hdrs)
            except httpx.HTTPError as e:
                await self._audit(method=method, path=path[:1000], status=None, duration_ms=int((time.monotonic() - started) * 1000), error=type(e).__name__)
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                    continue
                raise GraphError(f"הבקשה ל-Microsoft נכשלה: {type(e).__name__}")
            err_text, code = ("", "") if r.status_code < 400 else _error_text(r)
            await self._audit(method=method, path=path[:1000], status=r.status_code, duration_ms=int((time.monotonic() - started) * 1000), error=err_text or None)
            if r.status_code in (429, 503, 504) and attempt < 3:
                await asyncio.sleep(min(30, float(r.headers.get("Retry-After") or 2 ** (attempt + 1))))
                continue
            if r.status_code >= 400:
                raise GraphError(err_text, r.status_code, code)
            if raw:
                return r.content
            return r.json() if r.content else None
        raise GraphError("Microsoft מגביל את קצב הבקשות — נסו שוב מאוחר יותר", 429)

    async def get(self, path: str, params: Optional[dict] = None, headers: Optional[dict] = None) -> Any:
        path = clean_path(path)
        if params:
            path += ("&" if "?" in path else "?") + urlencode(params, safe="$(),'=")
        return await self._send("GET", path, headers=headers)

    async def get_all(self, path: str, params: Optional[dict] = None, headers: Optional[dict] = None, limit: int = 20000) -> list:
        """A collection with all its pages (@odata.nextLink stays on graph.microsoft.com)."""
        out: list = []
        page = await self.get(path, params, headers)
        while True:
            out += (page or {}).get("value", [])
            nxt = (page or {}).get("@odata.nextLink")
            if not nxt or len(out) >= limit:
                return out
            page = await self._send("GET", clean_path(nxt), headers=headers)

    async def batch_get(self, paths: list[str], version: str = "v1.0") -> dict[str, tuple[int, Any]]:
        """Several GETs in JSON batches of 20: {path: (status, body)}. Only GET requests can be inside."""
        out: dict = {}
        for i in range(0, len(paths), 20):
            chunk = paths[i:i + 20]
            reqs = [{"id": str(n), "method": "GET", "url": p} for n, p in enumerate(chunk)]
            if any(r["method"] != "GET" or not r["url"].startswith("/") for r in reqs):
                raise ReadOnlyViolation("בבקשת batch מותרות רק בקשות GET")
            for attempt in range(3):
                res = await self._send("POST", f"/{version}/$batch", json_body={"requests": reqs})
                retry = [x for x in res.get("responses", []) if x.get("status") == 429]
                for x in res.get("responses", []):
                    if x.get("status") != 429:
                        out[chunk[int(x["id"])]] = (x.get("status"), x.get("body"))
                if not retry:
                    break
                reqs = [r for r in reqs if any(r["id"] == x["id"] for x in retry)]
                await asyncio.sleep(min(30, max(float((x.get("headers") or {}).get("Retry-After") or 3) for x in retry)))
        return out

    async def report_csv(self, name: str, period: str = "D30") -> list[dict]:
        """A usage report (CSV) as rows: /reports/<name>(period='D30')."""
        data = await self._send("GET", clean_path(f"/v1.0/reports/{name}(period='{period}')"), raw=True)
        text = data.decode("utf-8-sig", errors="replace") if isinstance(data, (bytes, bytearray)) else str(data)
        return list(csv.DictReader(io.StringIO(text)))

    async def request(self, method: str, path: str, **kw):
        """Guard for any future caller: only GET passes."""
        if method.upper() != "GET":
            raise ReadOnlyViolation(f"פעולת {method.upper()} חסומה: האינטגרציה עם Microsoft 365 היא לקריאה בלבד")
        return await self.get(path, **kw)
