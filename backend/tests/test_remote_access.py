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
        return {"ok": True, "state": request}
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
