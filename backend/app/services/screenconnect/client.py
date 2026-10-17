"""
ScreenConnect client — the RESTful API Manager extension, READ-ONLY by construction (docs/screenconnect/README.md).

The extension's one secret (header CTRLAuthHeader) also opens its write methods: CreateSession, SendCommandToSession
(a command as SYSTEM on any computer), SendMessageToSession, SendToolboxItemToSession, UpdateSessionCustomProperties,
UpdateSessionName, AddNoteToSession. This client can call only the four read methods in READ_METHODS; any other name
raises ReadOnlyViolation before a byte leaves the server. There is no other HTTP client to ScreenConnect in the portal.

The call: POST https://<server>/App_Extensions/<extension>/Service.ashx/<Method>, body = JSON array of the parameters
(GET with a body works too, but not every HTTP stack sends one — checked on our server 2026-10-17, DISCOVERY.md §2).
`connect_ip` connects to a LAN address while the server name stays in SNI / Host, so the certificate is still verified.
Every call goes to the audit hook (method, status, time, size) — never the secret, never the answer.
"""
import asyncio
import ipaddress
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

EXTENSION_ID = "2d558935-686a-4bd0-9991-07539f5fe749"      # RESTful API Manager (ConnectWise Labs)
READ_METHODS = frozenset({"GetSessionsByFilter", "GetSessionBySessionID", "GetSessionDetailsBySessionID", "GetSessionsByName"})
TIMEOUT = 60.0
MAX_BYTES = 64 * 1024 * 1024


class ScError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


class ReadOnlyViolation(ScError):
    """An attempt to call a method that could change something in ScreenConnect — refused locally."""


def quote(value: Any) -> str:
    """A string literal of the session filter language: single quotes, a quote inside is doubled."""
    return "'" + str(value).replace("'", "''") + "'"


def clean_base(url: str) -> str:
    """https://host[:port] — no path, no query (the extension path is ours)."""
    u = urlsplit((url or "").strip())
    if u.scheme != "https" or not u.hostname or u.path not in ("", "/") or u.query or u.fragment or u.username:
        raise ScError("כתובת השרת חייבת להיות https://שם-השרת (בלי נתיב), למשל https://9119.co.il")
    return f"https://{u.hostname}{f':{u.port}' if u.port else ''}"


def clean_ip(ip: Optional[str]) -> Optional[str]:
    ip = (ip or "").strip()
    if not ip:
        return None
    try:
        return str(ipaddress.IPv4Address(ip))
    except ValueError:
        raise ScError("כתובת IP פנימית לא תקינה (IPv4, למשל 172.18.100.52)")


@dataclass
class ScClient:
    base_url: str
    secret: str
    connect_ip: Optional[str] = None
    verify: bool = True
    on_request: Optional[Callable[[dict], Any]] = None      # audit hook (async or sync)
    timeout: float = TIMEOUT
    transport: Optional[httpx.AsyncBaseTransport] = None    # tests

    def __post_init__(self):
        self.base_url = clean_base(self.base_url)
        self.connect_ip = clean_ip(self.connect_ip)
        if not self.secret:
            raise ScError("חסר הסוד של RESTful API Manager")

    async def _audit(self, **entry):
        if self.on_request:
            try:
                res = self.on_request(entry)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:       # the audit never breaks a read
                log.exception("screenconnect audit hook failed")

    def _target(self, method: str) -> tuple[str, dict, dict]:
        path = f"/App_Extensions/{EXTENSION_ID}/Service.ashx/{method}"
        headers = {"CTRLAuthHeader": self.secret, "Content-Type": "application/json", "Accept": "application/json"}
        if not self.connect_ip:
            return self.base_url + path, headers, {}
        u = urlsplit(self.base_url)
        port = f":{u.port}" if u.port else ""
        headers["Host"] = f"{u.hostname}{port}"
        return f"https://{self.connect_ip}{port}{path}", headers, {"sni_hostname": u.hostname}

    async def call(self, method: str, *params: Any) -> Any:
        if method not in READ_METHODS:
            raise ReadOnlyViolation(f"השיטה {method} חסומה: החיבור ל-ScreenConnect הוא לקריאה בלבד")
        url, headers, extensions = self._target(method)
        body = json.dumps(list(params), ensure_ascii=False).encode("utf-8")
        started = time.monotonic()
        ms = lambda: int((time.monotonic() - started) * 1000)        # noqa: E731
        try:
            async with httpx.AsyncClient(timeout=self.timeout, verify=self.verify, transport=self.transport, follow_redirects=False) as c:
                r = await c.post(url, content=body, headers=headers, extensions=extensions)
        except httpx.HTTPError as e:
            await self._audit(method=method, status=None, duration_ms=ms(), error=type(e).__name__)
            raise ScError(f"אין חיבור ל-ScreenConnect ({type(e).__name__})")
        size = len(r.content)
        if r.status_code >= 400:
            await self._audit(method=method, status=r.status_code, duration_ms=ms(), size=size, error=_message(r)[:300])
            raise ScError(_error_text(r, method), r.status_code)
        if size > MAX_BYTES:
            await self._audit(method=method, status=r.status_code, duration_ms=ms(), size=size, error="too large")
            raise ScError("התשובה של ScreenConnect גדולה מדי")
        try:
            data = r.json()
        except ValueError:
            await self._audit(method=method, status=r.status_code, duration_ms=ms(), size=size, error="not json")
            raise ScError("ScreenConnect החזיר תשובה שאינה JSON — האם הכתובת נכונה?")
        items = len(data) if isinstance(data, list) else (1 if isinstance(data, dict) else None)
        await self._audit(method=method, status=r.status_code, duration_ms=ms(), size=size, items=items)
        return data

    async def sessions(self, session_filter: str) -> list:
        data = await self.call("GetSessionsByFilter", session_filter)
        if not isinstance(data, list):
            raise ScError("תשובה לא צפויה מ-GetSessionsByFilter (לא רשימה)")
        return data


def _message(r: httpx.Response) -> str:
    try:
        body = r.json()
        if isinstance(body, dict) and body.get("message"):
            return str(body["message"])
    except ValueError:
        pass
    return (r.text or "")[:300]


def _error_text(r: httpx.Response, method: str) -> str:
    msg = _message(r)
    if r.status_code == 401:
        return "ScreenConnect דחה את הסוד — בדקו את RESTfulAuthenticationSecret בהגדרות ההרחבה"
    if r.status_code == 403:
        return "ScreenConnect דחה את הבקשה (403) — אם מולא RESTfulAllowedOrigin בהרחבה, השאירו אותו ריק"
    if r.status_code == 404:
        return "ההרחבה RESTful API Manager לא נמצאה בשרת (404) — התקינו אותה מ-Extension Marketplace"
    if "Web method does not exist" in msg:
        return f"השיטה {method} לא קיימת בגרסת ההרחבה שמותקנת"
    return f"ScreenConnect החזיר שגיאה {r.status_code}: {msg[:200]}"
