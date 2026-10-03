"""
Acronis integration (services/acronis/client.py, routers/acronis.py): the client is read-only by construction — only GET
and the token request leave the server. No network: httpx is replaced by a fake transport.
"""
import asyncio

import httpx
import pytest

from app.services.acronis import client as ac


class Fake:
    def __init__(self):
        self.calls = []

    def handler(self, request: httpx.Request):
        self.calls.append((request.method, request.url.path, dict(request.url.params)))
        if request.url.path == "/api/2/idp/token":
            body = request.content.decode()
            if "scope=" in body:      # tenant token: the base token exchanged (jwt-bearer), docs/acronis/API.md §2
                assert "grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer" in body and "assertion=T" in body
                assert "urn%3Aacronis.com%3Atenant-id%3At-9" in body
                return httpx.Response(200, json={"access_token": "T-scoped", "expires_on": 4102444800})
            assert "grant_type=client_credentials" in body
            return httpx.Response(200, json={"access_token": "T", "expires_in": 7200, "expires_on": 4102444800})
        if request.url.path == "/api/2/clients/cid":
            return httpx.Response(200, json={"tenant_id": "root-1", "type": "api_client"})
        if request.url.path == "/api/2/tenants/nope":
            return httpx.Response(404, json={"error": {"message": "Tenant not found"}})
        return httpx.Response(200, json={"items": [], "auth": request.headers.get("authorization")})


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    real = httpx.AsyncClient

    def factory(*a, **kw):
        kw["transport"] = httpx.MockTransport(f.handler)
        return real(*a, **kw)
    monkeypatch.setattr(ac.httpx, "AsyncClient", factory)
    return f


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_read_only_by_construction(fake):
    audit = []
    c = ac.AcronisClient("https://eu2-cloud.acronis.com", "cid", "secret", on_request=audit.append)
    assert run(c.get("/api/2/clients/cid"))["tenant_id"] == "root-1"
    assert run(c.get("/api/2/tenants", params={"uuids": "a,b"}))["auth"] == "Bearer T"
    assert run(c.get("/api/alert_manager/v1/alerts", tenant_id="t-9"))["auth"] == "Bearer T-scoped"
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ac.ReadOnlyViolation):
            run(c.request(method, "/api/2/tenants/x"))
    for bad in ("https://evil.example/api/2/x", "/api/2/../../x", "/etc/passwd", "/api/2/x y"):
        with pytest.raises(ac.ReadOnlyViolation):
            run(c.get(bad))
    with pytest.raises(ac.AcronisError) as e:
        run(c.get("/api/2/tenants/nope"))
    assert e.value.status == 404 and "Tenant not found" in str(e.value)
    methods = {m for m, _, _ in fake.calls}
    assert methods <= {"GET", "POST"} and all(p == "/api/2/idp/token" for m, p, _ in fake.calls if m == "POST")
    assert sum(1 for m, p, _ in fake.calls if p == "/api/2/idp/token") == 2      # cached per scope
    assert {a["method"] for a in audit} <= {"GET", "POST"} and len(audit) == len(fake.calls)
    with pytest.raises(ac.AcronisError):
        ac.AcronisClient("http://x.acronis.com", "a", "b")
