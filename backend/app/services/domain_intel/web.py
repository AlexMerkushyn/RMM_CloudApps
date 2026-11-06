"""Website checks: HTTP -> HTTPS redirect, final URL and status, security headers, server banner."""
import httpx

from .common import USER_AGENT, short_error
from .netguard import ensure_public

SECURITY_HEADERS = ["strict-transport-security", "content-security-policy", "x-frame-options",
                    "x-content-type-options", "referrer-policy", "permissions-policy"]


MAX_REDIRECTS = 6


async def _get_following(client: httpx.AsyncClient, url: str):
    """GET with redirects followed by hand: every hop goes to a public address only (audit 2026-11-06, M2)."""
    from urllib.parse import urlsplit
    history = []
    for _ in range(MAX_REDIRECTS + 1):
        await ensure_public(urlsplit(url).hostname or "")
        r = await client.get(url, follow_redirects=False)
        loc = r.headers.get("location")
        if not r.is_redirect or not loc:
            r.history[:] = history      # same shape as httpx's own `history`
            return r
        history.append(r)
        url = str(r.url.join(loc))
        if not url.lower().startswith(("http://", "https://")):
            raise httpx.UnsupportedProtocol(f"redirect to {url[:60]}")
    raise httpx.TooManyRedirects("too many redirects")


async def check_web(host: str) -> dict:
    out: dict = {"host": host, "http": None, "https": None, "error": None}
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, verify=False, timeout=10) as client:
        try:
            await ensure_public(host)
            r = await client.get(f"http://{host}/", follow_redirects=False)
            loc = r.headers.get("location", "")
            out["http"] = {"status": r.status_code, "location": loc or None,
                           "redirects_to_https": r.is_redirect and loc.lower().startswith("https://")}
        except Exception as e:
            out["http"] = {"error": short_error(e)}
        try:
            r = await _get_following(client, f"https://{host}/")
            headers = {k.lower(): v for k, v in r.headers.items()}
            out["https"] = {
                "status": r.status_code,
                "final_url": str(r.url),
                "redirects": [str(h.url) for h in r.history][:6],
                "server": headers.get("server"),
                "powered_by": headers.get("x-powered-by"),
                "headers": {h: headers.get(h) for h in SECURITY_HEADERS},
                "title": _title(r.text[:20000]) if "html" in headers.get("content-type", "") else None,
            }
        except Exception as e:
            out["https"] = {"error": short_error(e)}
    return out


def _title(html: str) -> str | None:
    import re
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip()[:200] if m else None
