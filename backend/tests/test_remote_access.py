"""
Remote access through Cloudflare Tunnel + Access (services/remote_access.py, RemoteAccessMiddleware in main.py,
routers/auth.py sso_*, routers/remote_access.py, docs/REMOTE_ACCESS.md).
JWTs are signed with a test RSA key whose JWKS is put into the module cache; the nginx helper is faked.
The settings row's remote_access is restored after the module. Temporary users / groups: rbactest_ra*.
"""
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwk, jwt
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import remote_access as ra
from app.services import tls_service

PREFIX = "rbactest_ra"
TEAM = "rbactest.cloudflareaccess.com"
AUD = "a" * 64
TUNNEL = {"X-Portal-Ingress": "tunnel"}

_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE_PEM = _key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
PUBLIC_JWK = {**jwk.construct(_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
                              "RS256").to_dict(), "kid": "k1", "alg": "RS256"}
_other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_PEM = _other.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def cf_token(email, aud=AUD, iss=f"https://{TEAM}", exp_in=300, key=PRIVATE_PEM, kid="k1", **extra):
    now = int(time.time())
    claims = {"aud": [aud], "email": email, "iss": iss, "iat": now, "nbf": now, "exp": now + exp_in, "type": "app",
              "sub": "x", "identity_nonce": "n", **extra}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def test_normalize_validate_and_client_ip():
    cfg = ra.normalize({"team_domain": "https://Team.CloudflareAccess.com/", "audiences": [" x "], "bad": 1, "tunnel_port": "9000"})
    assert cfg["team_domain"] == "team.cloudflareaccess.com" and cfg["tunnel_port"] == 9000 and not cfg["enabled"] and "bad" not in cfg
    problems = " ".join(ra.validate({**cfg, "enabled": True, "audiences": ["short"], "tunnel_url": "http://x"}))
    assert "AUD" in problems and "https://" in problems
    assert ra.validate(ra.normalize({"enabled": True, "team_domain": TEAM, "audiences": [AUD], "tunnel_url": "https://p2.example.com"})) == []

    class Req:
        def __init__(self, peer, headers):
            self.client = type("C", (), {"host": peer})()
            self.headers = headers
    assert ra.client_ip(Req("127.0.0.1", {"x-real-ip": "203.0.113.7"})) == "203.0.113.7"         # nginx
    assert ra.client_ip(Req("198.51.100.1", {"x-real-ip": "203.0.113.7"})) == "198.51.100.1"      # untrusted peer: header ignored
    assert ra.client_ip(Req("127.0.0.1", {"x-real-ip": "nonsense"})) == "127.0.0.1"
    on = ra.normalize({"enabled": True})
    assert ra.ingress(Req("127.0.0.1", {"x-portal-ingress": "tunnel"}), on) == "tunnel"
    assert ra.ingress(Req("198.51.100.1", {"x-portal-ingress": "tunnel"}), on) == "tunnel"   # real client via uvicorn's XFF
    assert ra.ingress(Req("127.0.0.1", {}), on) == "direct"
    assert ra.ingress(Req("127.0.0.1", {"x-portal-ingress": "tunnel"}), ra.normalize({})) == "direct"


@pytest.fixture(scope="module")
def ctx(app_client):
    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            creator = UserGroup(name=PREFIX + "_c", is_superuser=True, permissions={})
            staff = UserGroup(name=PREFIX + "_s", permissions=normalize_permissions({"companies": "read"}))
            other = UserGroup(name=PREFIX + "_o", permissions=normalize_permissions({"companies": "read"}))
            db.add_all([creator, staff, other])
            await db.flush()
            users = {}
            for n, g, active in (("c", creator, True), ("s", staff, True), ("o", other, True), ("x", staff, False)):
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", is_active=active,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                users[n] = u
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            saved = (row.remote_access, row.tls_server_names)
            await db.commit()
            return {k: security.create_user_token(u) for k, u in users.items()}, str(staff.id), saved

    async def set_cfg(cfg):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            row.remote_access = cfg
            await db.commit()
        ra.invalidate()

    async def cleanup(saved):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            row.remote_access, row.tls_server_names = saved
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()
        ra.invalidate()

    try:
        tokens, staff_group, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    ra._jwks[TEAM] = {"at": time.monotonic() + 10 ** 6, "refreshed": time.monotonic() + 10 ** 6, "keys": {"k1": PUBLIC_JWK}}
    ra._verified.clear()
    yield app_client, tokens, staff_group, lambda cfg: app_client.portal.call(set_cfg, cfg)
    app_client.portal.call(cleanup, saved)
    ra._jwks.pop(TEAM, None)


@pytest.fixture(autouse=True)
def trust_testclient(monkeypatch):
    # TestClient's peer is "testclient": treat it as nginx on 127.0.0.1
    real = ra._trusted
    monkeypatch.setattr(ra, "_trusted", lambda peer, proxies: True if peer == "testclient" else real(peer, proxies))


def base_cfg(**kw):
    return {"enabled": True, "team_domain": TEAM, "audiences": [AUD], "tunnel_url": "https://p2.example.com", **kw}


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


def test_disabled_ignores_the_tunnel_mark(ctx):
    client, tokens, _, set_cfg = ctx
    set_cfg({})
    r = client.get("/api/auth/sso/status", headers={**TUNNEL, "Cf-Access-Jwt-Assertion": "garbage"})
    assert r.json()["ingress"] == "direct" and r.json()["sso"] is False
    assert client.get("/api/auth/me", headers={**TUNNEL, **bearer(tokens["s"])}).status_code == 200


def test_tunnel_requires_a_valid_access_jwt(ctx):
    client, tokens, _, set_cfg = ctx
    set_cfg(base_cfg())
    me = "/api/auth/me"
    h = {**TUNNEL, **bearer(tokens["s"])}
    email = f"{PREFIX}_s@example.com"
    cases = {
        "cf_missing": None,
        "cf_invalid": cf_token(email, exp_in=-600),                 # expired
        "cf_aud": cf_token(email, aud="b" * 64),
    }
    for code, tok in cases.items():
        r = client.get(me, headers={**h, **({"Cf-Access-Jwt-Assertion": tok} if tok else {})})
        assert r.status_code == 401 and r.json()["code"] == code, (code, r.text)
    for bad in (cf_token(email, iss="https://evil.cloudflareaccess.com"), cf_token(email, key=OTHER_PEM), cf_token(email, kid="nope")):
        r = client.get(me, headers={**h, "Cf-Access-Jwt-Assertion": bad})
        assert r.status_code == 401, r.text
    # valid, same person → ok; another person's Access session with this portal token → 401
    assert client.get(me, headers={**h, "Cf-Access-Jwt-Assertion": cf_token(email)}).status_code == 200
    r = client.get(me, headers={**h, "Cf-Access-Jwt-Assertion": cf_token(f"{PREFIX}_o@example.com")})
    assert r.status_code == 401 and "Cloudflare" in r.json()["detail"]
    # the direct ingress never looks at Cloudflare headers
    assert client.get(me, headers=bearer(tokens["s"])).status_code == 200
    # webhook paths are bypassed (Meta can't pass Access)
    assert client.post("/api/whatsapp/webhook/nope", headers=TUNNEL, content=b"{}").status_code == 404


def test_seamless_login(ctx):
    client, tokens, staff_group, set_cfg = ctx
    set_cfg(base_cfg())
    email = f"{PREFIX}_s@example.com"
    jwt_h = {**TUNNEL, "Cf-Access-Jwt-Assertion": cf_token(email)}
    assert client.get("/api/auth/sso/status", headers=jwt_h).json()["sso"] is False
    assert client.post("/api/auth/sso/cloudflare", headers=jwt_h).status_code == 403          # sso off
    set_cfg(base_cfg(sso_enabled=True, sso_groups=[staff_group]))
    st = client.get("/api/auth/sso/status", headers=jwt_h).json()
    assert st == {"ingress": "tunnel", "sso": True, "email": email, "logout_url": "/cdn-cgi/access/logout", "fallback_form": True}
    r = client.post("/api/auth/sso/cloudflare", headers=jwt_h)
    assert r.status_code == 200, r.text
    tok = r.json()["access_token"]
    claims = jwt.get_unverified_claims(tok)
    assert claims["ing"] == "tunnel" and claims["exp"] - claims["iat"] == 12 * 3600
    assert client.get("/api/auth/me", headers={**jwt_h, **bearer(tok)}).json()["username"] == f"{PREFIX}_s"
    # an SSO session is refused on the direct ingress (sso_tunnel_only)
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401
    # refusals: direct ingress, unknown, inactive, group not allowed
    assert client.post("/api/auth/sso/cloudflare").status_code == 403
    for who, status in (("nobody", 403), ("x", 403), ("o", 403)):
        r = client.post("/api/auth/sso/cloudflare", headers={**TUNNEL, "Cf-Access-Jwt-Assertion": cf_token(f"{PREFIX}_{who}@example.com")})
        assert r.status_code == status, (who, r.text)

    async def denied():
        async with AsyncSessionLocal() as db:
            return (await db.execute(text("SELECT count(*) FROM audit_logs WHERE action='SSO_DENIED' AND details->>'cf_email' LIKE :p"),
                                     {"p": PREFIX + "%"})).scalar()
    assert client.portal.call(denied) >= 3


def test_admin_api(ctx, monkeypatch):
    client, tokens, _, set_cfg = ctx
    set_cfg({})
    calls = []

    async def helper(command, request=None):
        calls.append(request)
        return {"ok": True, "state": request, "version": 3}
    monkeypatch.setattr(tls_service, "helper", helper)
    assert client.get("/api/remote-access/settings", headers=bearer(tokens["s"])).status_code == 403
    s = client.get("/api/remote-access/settings", headers=bearer(tokens["c"])).json()
    assert s["settings"]["enabled"] is False and s["settings"]["sso_enabled"] is False      # off by default
    bad = client.put("/api/remote-access/settings", headers=bearer(tokens["c"]), json={**s["settings"], "enabled": True})
    assert bad.status_code == 422 and "Team domain" in bad.json()["detail"]

    async def names(v):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            row.tls_server_names = v
            await db.commit()
    client.portal.call(names, "portal.example.com")
    r = client.put("/api/remote-access/settings", headers=bearer(tokens["c"]), json={**s["settings"], **base_cfg()})
    assert r.status_code == 200 and r.json()["nginx_applied"] is True
    assert calls[-1]["tunnel"] == {"enabled": True, "port": 8088}
    # a change that doesn't touch nginx doesn't re-apply it
    n = len(calls)
    client.put("/api/remote-access/settings", headers=bearer(tokens["c"]), json={**r.json()["settings"], "sso_enabled": True})
    assert len(calls) == n
    me = client.get("/api/remote-access/test/me", headers=bearer(tokens["c"])).json()
    assert me["ingress"] == "direct" and me["decisions"]


# ---------- the setup wizard (services/cloudflare_setup.py, routers/remote_access.py /wizard/*) ----------

class FakeCF:
    """An in-memory Cloudflare API: accounts, zone, Zero Trust, tunnels, DNS, reusable policies, Access apps."""
    def __init__(self):
        self.tunnels, self.policies, self.apps = [], [], []
        self.dns = [{"id": "d0", "type": "A", "name": "portal.example.com", "content": "203.0.113.10", "proxied": False}]
        self.config = None
        self.n = 0
        self.no_accounts = self.no_zones = False

    def _id(self):
        self.n += 1
        return f"id{self.n}"

    def handler(self, req):
        import httpx
        import json as _j
        p, m = req.url.path.removeprefix("/client/v4"), req.method
        body = _j.loads(req.content) if req.content else {}
        ok = lambda r: httpx.Response(200, json={"success": True, "result": r})  # noqa: E731
        if req.headers.get("authorization") != "Bearer good-token":
            return httpx.Response(403, json={"success": False, "errors": [{"code": 9109, "message": "Invalid access token"}]})
        if p == "/user/tokens/verify":
            return ok({"status": "active"})
        if p == "/accounts":
            return ok([] if self.no_accounts else [{"id": "A", "name": "CloudApps"}])
        if p == "/zones":
            return ok([] if self.no_zones else [{"id": "Z", "name": "example.com", "account": {"id": "A", "name": "CloudApps"}}])
        if p == "/accounts/0123456789abcdef0123456789abcdef/cfd_tunnel":
            return ok([])
        if p == "/accounts/A/access/organizations":
            return ok({"auth_domain": TEAM})
        if p == "/accounts/A/access/identity_providers":
            return ok([{"id": "idp-duo", "name": "Duo", "type": "saml"}])
        if p == "/accounts/A/cfd_tunnel" and m == "GET":
            return ok([t for t in self.tunnels if t["name"] == req.url.params.get("name", t["name"])])
        if p == "/accounts/A/cfd_tunnel" and m == "POST":
            t = {"id": self._id(), "name": body["name"]}
            self.tunnels.append(t)
            return ok(t)
        if p.endswith("/configurations"):
            self.config = body
            return ok({})
        if p.endswith("/token"):
            return ok("TUNNEL-TOKEN")
        if p.startswith("/accounts/A/cfd_tunnel/") and m == "GET":
            return ok({"status": "healthy", "connections": [{"colo_name": "tlv01"}]})
        if p.startswith("/accounts/A/cfd_tunnel/") and m == "DELETE":
            self.tunnels = [t for t in self.tunnels if not p.endswith(t["id"])]
            return ok({})
        if p == "/zones/Z/dns_records" and m == "GET":
            return ok([d for d in self.dns if d["name"] == req.url.params.get("name", d["name"])])
        if p == "/zones/Z/dns_records" and m == "POST":
            d = {"id": self._id(), **{k: body[k] for k in ("type", "name", "content", "proxied")}}
            self.dns.append(d)
            return ok(d)
        if p.startswith("/zones/Z/dns_records/") and m == "DELETE":
            self.dns = [d for d in self.dns if d["id"] != p.rsplit("/", 1)[1]]
            return ok({})
        if p == "/zones/Z/bot_management":
            return ok({"fight_mode": False})
        for coll, base in ((self.policies, "/accounts/A/access/policies"), (self.apps, "/accounts/A/access/apps")):
            if p == base and m == "GET":
                return ok(coll)
            if p == base and m == "POST":
                x = {"id": self._id(), **body, **({"aud": "f" * 64} if coll is self.apps else {})}
                coll.append(x)
                return ok(x)
            if p.startswith(base + "/") and p.count("/") == 5:
                xid = p.rsplit("/", 1)[1]
                x = next(x for x in coll if x["id"] == xid)
                if m == "PUT":
                    x.update(body)
                    return ok(x)
                if m == "DELETE":
                    coll.remove(x)
                    return ok({})
        return httpx.Response(404, json={"success": False, "errors": [{"code": 7003, "message": f"no route {m} {p}"}]})


def test_setup_wizard_end_to_end(ctx, monkeypatch):
    import asyncio
    import httpx
    from app.services import cloudflare_setup as cfs
    client, tokens, _, set_cfg = ctx
    set_cfg({})
    fake = FakeCF()
    real_cf = cfs.CF
    monkeypatch.setattr(cfs, "CF", lambda token, client=None: real_cf(token, httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))))
    from app.services import editor_path

    async def no_outside(host, client=None):           # never a real request from the tests
        return {"ok": True, "message": "ok"}
    monkeypatch.setattr(editor_path, "probe", no_outside)
    calls = []

    async def helper(command, request=None):
        calls.append(request)
        return {"ok": True, "state": request, "version": 3}
    monkeypatch.setattr(tls_service, "helper", helper)

    async def db_state(portal=None, names=None, get=False):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            if get:
                return row.portal_url, row.remote_access
            row.portal_url, row.tls_server_names = portal, names
            await db.commit()
    keep_portal, _ = client.portal.call(db_state, None, None, True)
    client.portal.call(db_state, "https://portal.example.com:4444", "portal.example.com")
    c = bearer(tokens["c"])
    try:
        assert client.post("/api/remote-access/wizard/apply", headers=c, json={"account_id": "A", "zone_id": "Z", "host": "portal.example.com",
                                                                              "emails": ["a@b.c"]}).status_code == 409        # no mode yet
        assert client.put("/api/remote-access/wizard/mode", headers=bearer(tokens["s"]), json={"mode": "hybrid"}).status_code == 403
        assert client.put("/api/remote-access/wizard/mode", headers=c, json={"mode": "cloudflare_only"}).status_code == 200
        assert client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "bad-token"}).status_code == 422
        # /accounts empty (a token without «Account Settings: Read» — production 2026-10-13): the account comes from the zones
        fake.no_accounts = True
        r = client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "good-token"})
        assert r.status_code == 200 and r.json()["accounts"] == [{"id": "A", "name": "CloudApps"}], r.text
        # no zones either: a clear message, then the Account ID typed by hand
        fake.no_zones = True
        r = client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "good-token"})
        assert r.status_code == 422 and "Account ID" in r.json()["detail"] and "הטוקן תקין" in r.json()["detail"]
        assert client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "good-token", "account_id": "nope"}).status_code == 422
        r = client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "good-token", "account_id": "0123456789abcdef0123456789abcdef"})
        assert r.status_code == 200 and r.json()["accounts"][0]["id"] == "0123456789abcdef0123456789abcdef"
        fake.no_accounts = fake.no_zones = False
        r = client.post("/api/remote-access/wizard/connect", headers=c, json={"token": "good-token"})
        assert r.status_code == 200 and r.json()["zones"][0]["name"] == "example.com"
        s = client.get("/api/remote-access/settings", headers=c).json()["settings"]
        assert s["has_cf_token"] and "cf_token_enc" not in s and "good-token" not in str(s)             # never returned
        chk = client.post("/api/remote-access/wizard/check", headers=c, json={"account_id": "A", "zone_id": "Z", "host": "portal.example.com"}).json()
        assert all(x["ok"] for x in chk["permissions"]) and chk["idps"][0]["id"] == "idp-duo" and chk["dns"]["records"][0]["type"] == "A"
        assert any(u["email"] == f"{PREFIX}_c@example.com" for u in chk["users"])
        body = {"account_id": "A", "zone_id": "Z", "host": "portal.example.com", "idps": ["idp-duo"], "emails": [f"{PREFIX}_c@example.com"]}
        r = client.post("/api/remote-access/wizard/apply", headers=c, json=body).json()
        assert not r["ok"] and [x["key"] for x in r["steps"] if not x["ok"]] == ["dns"]               # the A record is not replaced silently
        r = client.post("/api/remote-access/wizard/apply", headers=c, json={**body, "replace_dns": True}).json()
        assert r["ok"], r["steps"]
        assert r["command"] == "sudo bash scripts/install_cloudflared.sh TUNNEL-TOKEN"
        st = r["settings"]
        assert st["enabled"] and st["team_domain"] == TEAM and st["audiences"] == ["f" * 64] and st["tunnel_url"] == "https://portal.example.com"
        assert set(cfs.MACHINE_PATHS) <= set(st["bypass_paths"]) and calls[-1]["tunnel"] == {"enabled": True, "port": 8088}
        assert fake.config["config"]["ingress"][0] == {"hostname": "portal.example.com", "service": "http://127.0.0.1:8088", "originRequest": {}}
        assert [d["type"] for d in fake.dns] == ["CNAME"] and fake.dns[0]["proxied"]
        main = next(a for a in fake.apps if a["domain"] == "portal.example.com")
        assert main["allowed_idps"] == ["idp-duo"] and main["auto_redirect_to_identity"] is True
        # the system paths and the diagram editor's static files (a sandboxed iframe never sends the Access cookie) — no login
        assert sorted(a["domain"] for a in fake.apps if a is not main) == sorted(
            [f"portal.example.com{p.rstrip('/')}" for p in cfs.MACHINE_PATHS] + ["portal.example.com/drawio"])
        assert st["cf"]["editor_bypass_id"] and {p["decision"] for p in fake.policies} == {"allow", "bypass"}
        # again: nothing duplicated
        assert client.post("/api/remote-access/wizard/apply", headers=c, json={**body, "replace_dns": True}).json()["ok"]
        assert len(fake.apps) == 6 and len(fake.tunnels) == 1 and len(fake.policies) == 2 and len(fake.dns) == 1
        # a setup made before the editor path: only that path, nothing else touched
        r = client.post("/api/remote-access/wizard/editor-path", headers=c)
        assert r.status_code == 200, r.text
        assert len(fake.apps) == 6 and len(fake.policies) == 2
        con = client.get("/api/remote-access/wizard/connector", headers=c).json()
        assert con["tunnel"]["connections"] == 1 and "TUNNEL-TOKEN" in con["command"]
        # the tunnel ingress: the system paths pass without Access; the rest needs it
        email = f"{PREFIX}_c@example.com"
        assert client.post("/api/integrations/fortigate/push/status", headers=TUNNEL, content=b"cloudapps-token: x").status_code == 401   # the portal's own answer
        assert client.post("/api/integrations/ad/sync", headers=TUNNEL, content=b"{}").status_code in (400, 401)
        assert client.get("/api/auth/me", headers={**TUNNEL, **c}).json()["code"] == "cf_missing"
        # the portal address → Cloudflare (links, FortiGate blocks, AD scripts, Duo, M365)
        mig = client.get("/api/remote-access/wizard/migrate", headers=c).json()
        assert not mig["portal_url_ok"] and mig["m365"]["redirect"] == "https://portal.example.com/m365/consent"
        assert client.post("/api/remote-access/wizard/portal-url", headers=c).json()["portal_url"] == "https://portal.example.com"
        assert client.get("/api/remote-access/wizard/migrate", headers=c).json()["portal_url_ok"]
        # locking the direct address: only from a request through Cloudflare (no self lock-out)
        assert client.put("/api/remote-access/wizard/lock", headers=c, json={"lock": True}).status_code == 409
        jwt_h = {**TUNNEL, **c, "Cf-Access-Jwt-Assertion": cf_token(email, aud="f" * 64)}
        r = client.put("/api/remote-access/wizard/lock", headers=jwt_h, json={"lock": True, "allow": ["192.168.0.0/16"]})
        assert r.status_code == 200, r.text
        outside = client.get("/api/auth/me", headers={**c, "X-Real-IP": "203.0.113.9"})
        assert outside.status_code == 403 and outside.json()["code"] == "direct_locked" and outside.json()["url"] == "https://portal.example.com"
        assert client.get("/api/auth/me", headers={**c, "X-Real-IP": "192.168.1.5"}).status_code == 200          # the office
        assert client.get("/api/auth/me", headers=jwt_h).status_code == 200                                     # through Cloudflare
        # emergency: on the server
        from app import remote_unlock
        client.portal.call(remote_unlock.main)
        ra.invalidate()
        assert client.get("/api/auth/me", headers={**c, "X-Real-IP": "203.0.113.9"}).status_code == 200
        # undo: everything the wizard made is deleted, the replaced A record comes back
        r = client.post("/api/remote-access/wizard/remove", headers=c).json()
        assert all(x["ok"] for x in r["removed"]), r
        assert fake.apps == [] and fake.tunnels == [] and fake.policies == [] and [(d["type"], d["content"]) for d in fake.dns] == [("A", "203.0.113.10")]
        s = client.get("/api/remote-access/settings", headers=c).json()["settings"]
        assert s["enabled"] is False and s["mode"] == "off" and s["cf"] == {} and s["has_cf_token"]
        assert client.delete("/api/remote-access/wizard/token", headers=c).status_code == 200
        assert client.get("/api/remote-access/settings", headers=c).json()["settings"]["has_cf_token"] is False
    finally:
        client.portal.call(db_state, keep_portal, None)


def test_setup_wizard_probe_and_meta():
    import asyncio
    import httpx
    from app.services import cloudflare_setup as cfs, meta_webhook

    def site(req):
        if req.url.path == "/":
            return httpx.Response(302, headers={"location": f"https://{TEAM}/cdn-cgi/access/login/portal.example.com?x=1"})
        if req.url.path.startswith("/api/integrations/ad"):          # Access not bypassed for AD
            return httpx.Response(302, headers={"location": f"https://{TEAM}/cdn-cgi/access/login"})
        if req.url.path.startswith("/api/wa-relay"):
            return httpx.Response(403, headers={"content-type": "text/html"}, text="<html>bots</html>")
        if req.url.path.startswith("/drawio/"):
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html>draw.io</html>")
        return httpx.Response(401, json={"detail": "invalid token"})
    res = asyncio.run(cfs.probe("portal.example.com", TEAM, "cloudflare_only", httpx.AsyncClient(transport=httpx.MockTransport(site))))
    assert [x["ok"] for x in res] == [True, True, True, False, True, False]
    assert "Bypass" in res[5]["message"] and "Bot" in res[3]["message"]

    def editor_behind_access(req):          # the white diagram editor (production 2026-10-22): the probe names it, in both modes
        if req.url.path == "/" or req.url.path.startswith("/drawio/"):
            return httpx.Response(302, headers={"location": f"https://{TEAM}/cdn-cgi/access/login/portal.example.com"})
        return httpx.Response(404)
    res = asyncio.run(cfs.probe("portal.example.com", TEAM, "hybrid", httpx.AsyncClient(transport=httpx.MockTransport(editor_behind_access))))
    assert [x["ok"] for x in res] == [True, False] and "עורך הדיאגרמות" in res[1]["message"]

    posts = []

    def graph(req):
        q = dict(req.url.params)
        if req.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"app_id": "111"}})
        if req.url.path.endswith("/111/subscriptions") and req.method == "GET":
            assert q["access_token"] == "111|SECRET"
            return httpx.Response(200, json={"data": [{"object": "whatsapp_business_account",
                                                       "callback_url": "https://portal.example.com:4444/api/whatsapp/webhook/TOK",
                                                       "fields": [{"name": "messages"}]}]})
        if req.url.path.endswith("/subscribed_apps") and req.method == "GET":
            return httpx.Response(200, json={"data": [{"whatsapp_business_api_data": {"id": "111"}}]})
        posts.append((req.url.path, dict(x.split("=", 1) for x in req.content.decode().split("&"))))
        return httpx.Response(200, json={"success": True})

    async def mods(db):
        return [{"key": "whatsapp", "label": "WA", "path": "/api/whatsapp/webhook/", "token": "T", "secret": "SECRET", "verify": "V",
                 "waba": "W", "ver": "v21.0"},
                {"key": "wa_relay", "label": "WR", "path": "/api/wa-relay/webhook/", "token": "T", "secret": "SECRET", "verify": "V2",
                 "waba": "W", "ver": "v21.0"}]
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(meta_webhook, "_modules", mods)
    try:
        out = asyncio.run(meta_webhook.move(None, "https://cf.example.com", httpx.AsyncClient(transport=httpx.MockTransport(graph))))
    finally:
        mp.undo()
    assert len(posts) == 1                                           # one app, shared by both bots → moved once
    path, data = posts[0]
    from urllib.parse import unquote
    assert path.endswith("/111/subscriptions") and unquote(data["callback_url"]) == "https://cf.example.com/api/whatsapp/webhook/TOK"
    assert data["verify_token"] == "V" and out[0]["ok"]              # the verify token of the bot whose path it is



def test_old_helper_is_an_error_not_a_silent_success(ctx, monkeypatch):
    client, tokens, _, set_cfg = ctx
    set_cfg({})

    async def old_helper(command, request=None):        # v2: ignores "tunnel", says ok
        return {"ok": True, "installed": True, "managed": True, "state": {k: v for k, v in (request or {}).items() if k != "tunnel"}, "version": 2}
    monkeypatch.setattr(tls_service, "helper", old_helper)

    async def names(v):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            row.tls_server_names = v
            await db.commit()
    client.portal.call(names, "portal.example.com")
    s = client.get("/api/remote-access/settings", headers=bearer(tokens["c"])).json()["settings"]
    r = client.put("/api/remote-access/settings", headers=bearer(tokens["c"]), json={**s, **base_cfg()})
    assert r.status_code == 502 and "install_tls_helper" in r.json()["detail"]
    assert client.get("/api/remote-access/settings", headers=bearer(tokens["c"])).json()["settings"]["enabled"] is False   # rolled back


def test_editor_path_hand_made_setup_and_auto(ctx, monkeypatch):
    """The diagram editor through Cloudflare on a setup made by hand (production 2026-10-22: no wizard state, so the
    wizard's button never showed): the status checks from outside; the fix takes a token once (stored, never returned),
    finds the account by the host's zone, makes only «<host>/drawio»; from then on the hourly check fixes it alone."""
    import httpx
    from app.services import cloudflare_setup as cfs, editor_path
    client, tokens, _, set_cfg = ctx
    c = {"Authorization": f"Bearer {tokens['c']}"}
    fake = FakeCF()
    real_cf = cfs.CF
    monkeypatch.setattr(cfs, "CF", lambda token, client=None: real_cf(token, httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))))
    outside = {"ok": False, "blocked": True, "message": "blocked"}

    async def probe(host, client=None):
        assert host == "portal.example.com"
        return dict(outside)
    monkeypatch.setattr(editor_path, "probe", probe)
    set_cfg({"enabled": True, "tunnel_url": "https://portal.example.com", "team_domain": TEAM, "audiences": ["f" * 64]})
    assert client.get("/api/remote-access/editor-path", headers={"Authorization": f"Bearer {tokens['s']}"}).status_code == 403
    st = client.get("/api/remote-access/editor-path", headers=c).json()
    assert st["applies"] and st["host"] == "portal.example.com" and not st["has_token"] and st["check"]["blocked"]
    # no token stored: the fix asks for one; a wrong one is refused and not kept
    r = client.post("/api/remote-access/editor-path", headers=c, json={})
    assert r.status_code == 422 and r.json()["detail"]["need"] == "token"
    assert client.post("/api/remote-access/editor-path", headers=c, json={"token": "bad-token"}).status_code == 422
    assert not client.get("/api/remote-access/editor-path", headers=c).json()["has_token"]
    r = client.post("/api/remote-access/editor-path", headers=c, json={"token": "good-token"})
    assert r.status_code == 200 and r.json()["account_id"] == "A", r.text
    assert [a["domain"] for a in fake.apps] == ["portal.example.com/drawio"] and {p["decision"] for p in fake.policies} == {"bypass"}
    s = client.get("/api/remote-access/settings", headers=c).json()["settings"]
    assert s["has_cf_token"] and "good-token" not in str(s) and s["cf"]["editor_bypass_id"] and s["editor_auto"]["by"] == PREFIX + "_c"
    assert s["cf"].get("app_id") is None and s["mode"] == "off"              # a hand-made setup stays hand-made

    # the hourly check: fine → nothing; blocked again (the app removed in Cloudflare) → fixed by itself, audited
    async def auto():
        async with AsyncSessionLocal() as db:
            return await editor_path.auto(db)
    outside.update(ok=True, blocked=False)
    assert client.portal.call(auto) == {"ok": True, "message": "blocked"}
    fake.apps.clear()
    outside.update(ok=False, blocked=True)
    res = client.portal.call(auto)
    assert res["fixed"] and [a["domain"] for a in fake.apps] == ["portal.example.com/drawio"]
    # anyone whose editor did not load asks for the check now (queued, at most once in 2 minutes) — never a fix by itself
    queued = []
    import app.tasks.remote_access_tasks as rat
    monkeypatch.setattr(rat.remote_access_editor_check, "delay", lambda: queued.append(1))
    import redis
    from app.core.config import settings
    redis.from_url(settings.REDIS_URL).delete("ra:editor:stuck")
    assert client.post("/api/remote-access/editor-path/stuck", headers=c).json() == {"queued": True}
    assert client.post("/api/remote-access/editor-path/stuck", headers=c).json() == {"queued": False} and queued == [1]
    redis.from_url(settings.REDIS_URL).delete("ra:editor:stuck")
