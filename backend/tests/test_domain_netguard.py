"""The domain monitor never connects to non-public addresses (security audit 2026-11-06, M2)."""
import asyncio

import httpx
import pytest

from app.services.domain_intel import netguard, web
from app.services.domain_intel.tls import check_tls


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "172.18.100.53", "192.168.0.1", "169.254.169.254", "::1", "0.0.0.0",
                                  "::ffff:127.0.0.1", "[::1]", ""])
def test_non_public_addresses_are_refused(host):
    with pytest.raises(OSError):
        netguard.ensure_public_sync(host)


def test_public_literal_is_allowed():
    netguard.ensure_public_sync("8.8.8.8")


def test_web_check_does_not_touch_internal_hosts():
    res = asyncio.run(web.check_web("127.0.0.1"))
    assert "not public" in res["http"]["error"] and "not public" in res["https"]["error"]


def test_tls_check_reports_internal_host_as_unreachable():
    assert asyncio.run(check_tls("10.0.0.5"))["status"] == "unreachable"


def test_redirect_to_internal_address_is_not_followed():
    calls = []

    def handler(req: httpx.Request):
        calls.append(str(req.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await web._get_following(c, "https://8.8.8.8/")

    with pytest.raises(OSError):
        asyncio.run(go())
    assert calls == ["https://8.8.8.8/"]


def test_public_redirects_are_followed_and_recorded():
    def handler(req: httpx.Request):
        if req.url.path == "/":
            return httpx.Response(301, headers={"location": "/next"})
        return httpx.Response(200, text="<title>ok</title>")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await web._get_following(c, "https://8.8.8.8/")

    r = asyncio.run(go())
    assert r.status_code == 200 and str(r.url) == "https://8.8.8.8/next" and [str(h.url) for h in r.history] == ["https://8.8.8.8/"]
