"""
Acronis Cyber Protect Cloud API client — READ-ONLY by construction (docs/acronis/API.md).

The owner's rule: nothing is ever created, changed or deleted in Acronis. So this client has no way to send anything
but GET; the only POST it makes is the OAuth2 token request (/api/2/idp/token), which changes nothing. Any other
method / path raises ReadOnlyViolation before a byte leaves the server. Every call is written to acronis_requests.

Auth: OAuth2 client credentials (API client from the Management portal → Settings → API clients). A token for one
tenant: the base token exchanged at the same endpoint with grant_type jwt-bearer (RFC 7523), assertion = base token,
scope urn:acronis.com:tenant-id:<uuid> (docs/acronis/API.md §2). Tokens are cached until expires_on − 15 min.
"""
import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import httpx

log = logging.getLogger(__name__)

TOKEN_PATH = "/api/2/idp/token"
PATH_RE = re.compile(r"^/api/[A-Za-z0-9_./\-~%]+$")
DC_RE = re.compile(r"^https://[a-z0-9.-]+\.acronis\.com$|^https://[a-z0-9.-]+$")
TIMEOUT = 30.0


class AcronisError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


class ReadOnlyViolation(AcronisError):
    """An attempt to send something that could change data in Acronis — refused locally."""


def clean_path(path: str) -> str:
    path = (path or "").strip()
    if path.startswith("http"):
        raise ReadOnlyViolation("רק נתיב יחסי (/api/...) מותר — לא כתובת מלאה")
    if not PATH_RE.match(path.split("?")[0]) or ".." in path:
        raise ReadOnlyViolation(f"נתיב לא מותר: {path[:120]}")
    return path


@dataclass
class _Token:
    value: str
    expires: float


@dataclass
class AcronisClient:
    base_url: str
    client_id: str
    client_secret: str
    on_request: Optional[Callable[[dict], Any]] = None     # audit hook (async or sync)
    _tokens: dict = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self):
        self.base_url = (self.base_url or "").strip().rstrip("/")
        if not DC_RE.match(self.base_url):
            raise AcronisError("כתובת מרכז הנתונים חייבת להיות https://… (למשל https://eu2-cloud.acronis.com)")
        if not self.client_id or not self.client_secret:
            raise AcronisError("חסרים Client ID או Client secret")

    async def _audit(self, **entry):
        if self.on_request:
            try:
                res = self.on_request(entry)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:       # the audit never breaks a read
                log.exception("acronis audit hook failed")

    async def token(self, tenant_id: Optional[str] = None) -> str:
        key = tenant_id or ""
        tok = self._tokens.get(key)
        if tok and tok.expires - 900 > time.time():
            return tok.value
        async with self._lock:
            tok = self._tokens.get(key)
            if tok and tok.expires - 900 > time.time():
                return tok.value
            if tenant_id:
                base = await self._base_token()
                data = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": base,
                        "scope": f"urn:acronis.com:tenant-id:{tenant_id}"}
            else:
                data = {"grant_type": "client_credentials"}
            started = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                    # the only non-GET request of the integration: issuing a token changes nothing in Acronis
                    r = await c.post(self.base_url + TOKEN_PATH, data=data, auth=(self.client_id, self.client_secret),
                                     headers={"Accept": "application/json"})
            except httpx.HTTPError as e:
                await self._audit(method="POST", path=TOKEN_PATH, status=None, duration_ms=int((time.monotonic() - started) * 1000),
                                  tenant_scope=tenant_id, error=type(e).__name__)
                raise AcronisError(f"אין חיבור ל-{self.base_url}: {type(e).__name__}")
            await self._audit(method="POST", path=TOKEN_PATH, status=r.status_code, duration_ms=int((time.monotonic() - started) * 1000),
                              tenant_scope=tenant_id, error=None if r.status_code < 400 else r.text[:300])
            if r.status_code >= 400:
                msg = _error_text(r)
                if r.status_code in (400, 401):
                    msg = f"ההתחברות נדחתה ({msg}) — בדקו Client ID / secret ואת כתובת מרכז הנתונים"
                raise AcronisError(msg, r.status_code)
            body = r.json()
            value = body.get("access_token")
            if not value:
                raise AcronisError("Acronis לא החזיר access_token")
            expires = float(body.get("expires_on") or 0) or time.time() + float(body.get("expires_in") or 600)
            self._tokens[key] = _Token(value, expires)
            return value

    async def _base_token(self) -> str:
        """The client-credentials token (called with the lock held — no recursion into token())."""
        tok = self._tokens.get("")
        if tok and tok.expires - 900 > time.time():
            return tok.value
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                r = await c.post(self.base_url + TOKEN_PATH, data={"grant_type": "client_credentials"},
                                 auth=(self.client_id, self.client_secret), headers={"Accept": "application/json"})
        except httpx.HTTPError as e:
            raise AcronisError(f"אין חיבור ל-{self.base_url}: {type(e).__name__}")
        await self._audit(method="POST", path=TOKEN_PATH, status=r.status_code, duration_ms=int((time.monotonic() - started) * 1000),
                          tenant_scope=None, error=None if r.status_code < 400 else r.text[:300])
        if r.status_code >= 400:
            raise AcronisError(_error_text(r), r.status_code)
        body = r.json()
        expires = float(body.get("expires_on") or 0) or time.time() + float(body.get("expires_in") or 600)
        self._tokens[""] = _Token(body["access_token"], expires)
        return body["access_token"]

    async def get(self, path: str, params: Optional[dict] = None, tenant_id: Optional[str] = None) -> Any:
        """GET only. `tenant_id` = use a token scoped to that tenant."""
        path = clean_path(path)
        token = await self.token(tenant_id)
        url = self.base_url + path
        shown = path + (("&" if "?" in path else "?") + urlencode(params, doseq=True) if params else "")
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                r = await c.request("GET", url, params=params, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        except httpx.HTTPError as e:
            await self._audit(method="GET", path=shown[:1000], status=None, duration_ms=int((time.monotonic() - started) * 1000),
                              tenant_scope=tenant_id, error=type(e).__name__)
            raise AcronisError(f"הבקשה נכשלה: {type(e).__name__}")
        await self._audit(method="GET", path=shown[:1000], status=r.status_code, duration_ms=int((time.monotonic() - started) * 1000),
                          tenant_scope=tenant_id, error=None if r.status_code < 400 else r.text[:300])
        if r.status_code >= 400:
            raise AcronisError(_error_text(r), r.status_code, _json(r))
        return _json(r)

    async def request(self, method: str, path: str, **kw):
        """Guard for any future caller: only GET passes."""
        if method.upper() != "GET":
            raise ReadOnlyViolation(f"פעולת {method.upper()} חסומה: האינטגרציה עם Acronis היא לקריאה בלבד")
        return await self.get(path, **kw)


def _json(r: httpx.Response) -> Any:
    try:
        return r.json() if r.content else None
    except ValueError:
        return {"raw": r.text[:5000]}


def _error_text(r: httpx.Response) -> str:
    body = _json(r)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return f"HTTP {r.status_code}: {err.get('message') or err.get('reason') or err.get('code') or err}"[:400]
        for k in ("error_description", "message", "error", "detail"):
            if body.get(k):
                return f"HTTP {r.status_code}: {body[k]}"[:400]
    return f"HTTP {r.status_code}: {r.text[:200]}"
