"""Website checks: HTTP -> HTTPS redirect, final URL and status, security headers, server banner."""
import httpx

from .common import USER_AGENT, short_error

SECURITY_HEADERS = ["strict-transport-security", "content-security-policy", "x-frame-options",
                    "x-content-type-options", "referrer-policy", "permissions-policy"]


async def check_web(host: str) -> dict:
    out: dict = {"host": host, "http": None, "https": None, "error": None}
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, verify=False, timeout=10) as client:
        try:
            r = await client.get(f"http://{host}/", follow_redirects=False)
            loc = r.headers.get("location", "")
            out["http"] = {"status": r.status_code, "location": loc or None,
                           "redirects_to_https": r.is_redirect and loc.lower().startswith("https://")}
        except Exception as e:
            out["http"] = {"error": short_error(e)}
        try:
            r = await client.get(f"https://{host}/", follow_redirects=True)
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
