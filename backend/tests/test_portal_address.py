"""
The portal's addresses with hybrid remote access (services/portal_address.py, owner 2026-10-18): external systems
(FortiGate block, AD script, WhatsApp webhooks) always get the DIRECT address — even when the admin works through the
Cloudflare tunnel; a browser (Microsoft 365 admin consent) returns through the address the admin uses. No database:
the remote-access settings and the system portal URL are faked.
"""
import asyncio

import pytest
from starlette.requests import Request

from app.services import portal_address as pa

DIRECT, TUNNEL = "https://portal.example.co.il:4444", "https://portal2.example.co.il"


class _Res:
    def __init__(self, v):
        self.v = v

    def scalar(self):
        return self.v


class FakeDB:
    def __init__(self, portal_url=None):
        self.portal_url = portal_url

    async def execute(self, _q):
        return _Res(self.portal_url)


def req(ingress="direct", origin=None, host="portal.example.co.il:4444"):
    headers = [(b"host", host.encode())] + ([(b"origin", origin.encode())] if origin else [])
    r = Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "scheme": "https", "server": (host.split(":")[0], 443),
                 "query_string": b"", "state": {}})
    r.state.ingress = ingress
    return r


@pytest.fixture
def remote(monkeypatch):
    cfg = {"enabled": True, "direct_url": DIRECT, "tunnel_url": TUNNEL}

    async def load(force=False):
        return dict(cfg)
    from app.services import remote_access
    monkeypatch.setattr(remote_access, "load", load)
    return cfg


def run(c):
    return asyncio.run(c)


def test_integrations_always_get_the_direct_address(remote):
    # the admin works through the tunnel: the FortiGate block / AD script still point at the direct address
    assert run(pa.direct_base(FakeDB(), req("tunnel", TUNNEL))) == DIRECT
    assert run(pa.direct_base(FakeDB(), req("direct", DIRECT))) == DIRECT
    # no direct address in «גישה מרחוק»: the login settings' portal URL — but never if it is the tunnel's
    remote["direct_url"] = ""
    assert run(pa.direct_base(FakeDB("https://login.example.co.il"), req("tunnel", TUNNEL))) == "https://login.example.co.il"
    assert run(pa.direct_base(FakeDB(TUNNEL), req("tunnel", TUNNEL))) is None          # unknown → the caller explains
    assert run(pa.direct_base(FakeDB(None), req("tunnel", TUNNEL))) is None
    # a direct request with nothing configured: its own address
    assert run(pa.direct_base(FakeDB(None), req("direct", "https://10.0.0.5:4444"))) == "https://10.0.0.5:4444"
    # «הכול דרך Cloudflare»: the direct address is closed — systems go through the tunnel's bypass paths
    remote.update(direct_url=DIRECT, mode="cloudflare_only")
    assert run(pa.direct_base(FakeDB(), req("direct", DIRECT))) == TUNNEL


def test_a_browser_returns_through_the_address_it_uses(remote):
    assert run(pa.browser_base(FakeDB(), req("tunnel", TUNNEL), configured=DIRECT)) == TUNNEL
    assert run(pa.browser_base(FakeDB(), req("direct", DIRECT), configured="https://fixed.example.co.il")) == "https://fixed.example.co.il"
    assert run(pa.browser_base(FakeDB(), req("direct", DIRECT))) == DIRECT
    assert run(pa.both_bases(FakeDB())) == [DIRECT, TUNNEL]
    remote["enabled"] = False
    assert run(pa.both_bases(FakeDB())) == [DIRECT]


def test_m365_consent_and_redirect_uris(remote):
    from app.models.m365 import M365Settings
    from app.services.m365 import store
    row = M365Settings(options={"redirect_base": DIRECT})
    assert run(store.redirect_uri(FakeDB(), row, req("tunnel", TUNNEL))) == TUNNEL + store.CONSENT_PATH
    assert run(store.redirect_uri(FakeDB(), row, req("direct", DIRECT))) == DIRECT + store.CONSENT_PATH
    assert run(store.redirect_uris(FakeDB(), row, req("tunnel", TUNNEL))) == [DIRECT + store.CONSENT_PATH, TUNNEL + store.CONSENT_PATH]


def test_fortigate_block_and_ad_script_use_the_direct_address(remote):
    from fastapi import HTTPException
    from app.routers.firewall import _base_url
    from app.services.ad_sync.script import render
    from app.services.ad_sync.settings import normalize
    from app.services.firewall import cli
    base = run(_base_url(FakeDB(), req("tunnel", TUNNEL)))
    assert base == DIRECT and "portal.example.co.il" in cli.render(base, "TOKEN") and "portal2" not in cli.render(base, "TOKEN")
    assert DIRECT in render("ACME", run(pa.direct_base(FakeDB(), req("tunnel", TUNNEL))), normalize({}), "now")
    remote["direct_url"] = ""
    with pytest.raises(HTTPException) as e:
        run(_base_url(FakeDB(TUNNEL), req("tunnel", TUNNEL)))
    assert e.value.status_code == 409 and "הכתובת הישירה" in e.value.detail
