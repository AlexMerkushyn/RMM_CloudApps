"""
SSL management of the portal's site: certificate parsing (PEM/DER/PFX, chain order, key match),
self-signed, the root helper's nginx template, and the API (Creator only). The helper and certbot are
replaced by fakes — nothing touches the real nginx. Temporary users rbactest_tls*.
"""
import datetime as dt
import importlib.machinery
import importlib.util
from pathlib import Path

import pytest
from datetime import datetime
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.system_settings import SystemSettings
from app.models.tls import TlsCertificate, TlsEvent
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import tls_service as tls

PREFIX = "rbactest_tls"
HELPER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "tls" / "servicedesk-nginx"


def _ca_and_leaf(names=("portal.example.com",), days=90, expired=False):
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test CA"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org")])
    now = dt.datetime.now(dt.timezone.utc)
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=365))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    start = now - dt.timedelta(days=days + 10) if expired else now - dt.timedelta(days=1)
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(2).not_valid_before(start)
            .not_valid_after(start + dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)  # noqa: E731
    return key, leaf, ca, pem(leaf), pem(ca)


def _key_pem(key, password=None):
    enc = serialization.BestAvailableEncryption(password.encode()) if password else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc)


# --- parsing -------------------------------------------------------------------------------------

def test_build_bundle_orders_chain_and_checks_key():
    key, leaf, ca, leaf_pem, ca_pem = _ca_and_leaf(("portal.example.com", "www.portal.example.com"))
    # chain given in the wrong order inside one file
    fullchain, key_pem, info = tls.build_bundle(ca_pem + leaf_pem, _key_pem(key))
    certs = x509.load_pem_x509_certificates(fullchain)
    assert certs[0].subject == leaf.subject and certs[1].subject == ca.subject and info["chain_length"] == 2
    assert info["domains"] == ["portal.example.com", "www.portal.example.com"] and info["issuer"] == "Test Org"
    assert b"ENCRYPTED" not in key_pem
    other = ec.generate_private_key(ec.SECP256R1())
    with pytest.raises(tls.TlsError, match="אינו תואם"):
        tls.build_bundle(leaf_pem, _key_pem(other))


def test_build_bundle_encrypted_key_pfx_and_expired():
    key, leaf, ca, leaf_pem, ca_pem = _ca_and_leaf()
    with pytest.raises(tls.TlsError, match="סיסמה"):
        tls.build_bundle(leaf_pem, _key_pem(key, "s3cret"))
    fullchain, _, _ = tls.build_bundle(leaf_pem, _key_pem(key, "s3cret"), ca_pem, password="s3cret")
    assert len(x509.load_pem_x509_certificates(fullchain)) == 2
    pfx = pkcs12.serialize_key_and_certificates(b"portal", key, leaf, [ca], serialization.BestAvailableEncryption(b"pw"))
    fullchain, _, info = tls.build_bundle(None, None, pfx_data=pfx, password="pw")
    assert info["domains"] == ["portal.example.com"]
    with pytest.raises(tls.TlsError, match="PFX"):
        tls.build_bundle(None, None, pfx_data=pfx, password="wrong")
    k2, _, _, old_pem, _ = _ca_and_leaf(expired=True)
    with pytest.raises(tls.TlsError, match="פגה"):
        tls.build_bundle(old_pem, _key_pem(k2))
    with pytest.raises(tls.TlsError):
        tls.build_bundle(b"garbage", b"garbage")


def test_self_signed_names_and_covers():
    fullchain, key_pem, info = tls.self_signed(["portal.local", "10.0.0.12"], 30)
    assert info["domains"] == ["portal.local", "10.0.0.12"] and info["issuer"] == "חתימה עצמית"
    assert tls.validate_names(["Portal.Example.com.", "portal.example.com", "*.example.com"]) == ["portal.example.com", "*.example.com"]
    with pytest.raises(tls.TlsError):
        tls.validate_names(["bad name"])
    assert tls.covers(["*.example.com"], "portal.example.com") and not tls.covers(["*.example.com"], "a.b.example.com")
    assert not tls.covers(["example.com"], "www.example.com")


# --- root helper template ------------------------------------------------------------------------

def _helper():
    loader = importlib.machinery.SourceFileLoader("servicedesk_nginx", str(HELPER_PATH))
    spec = importlib.util.spec_from_loader("servicedesk_nginx", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


CFG = {"site_file": "/tmp/x", "frontend_dist": "/app/dist", "drawio_dir": "/app/drawio", "uploads_dir": "/app/uploads",
       "api_upstream": "http://localhost:8000", "acme_webroot": "/app/webroot", "store_dir": "/app/store"}


def test_helper_render(monkeypatch):
    h = _helper()
    monkeypatch.setattr(h, "nginx_version", lambda: (1, 24, 0))
    http = h.render(CFG, {"https": False, "redirect": True, "hsts": False, "server_names": ["portal.example.com"], "cert_id": None})
    assert "listen 443" not in http and "/.well-known/acme-challenge/" in http and "proxy_pass http://localhost:8000" in http
    https = h.render(CFG, {"https": True, "redirect": True, "hsts": True, "server_names": ["portal.example.com"], "cert_id": "x"})
    assert "return 308 https://$host$request_uri" in https and "listen 443 ssl http2;" in https
    assert "Strict-Transport-Security" in https and "ssl_certificate /etc/servicedesk/tls/fullchain.pem" in https
    # the ACME location stays reachable over HTTP even with the redirect
    http_block = https.split("server {")[1]
    assert "acme-challenge" in http_block and "try_files $uri $uri/ /index.html" not in http_block
    assert "expires 1y" in http and 'Cache-Control "public, immutable"' in http and "proxy_connect_timeout 30s" in http
    assert "access_log" not in http
    # the SPA's security headers (audit 2026-11-06): scripts only from our own files, no framing, no sniffing
    spa = http.split("location / {")[1].split("}")[0]
    assert "script-src 'self';" in spa and "unsafe-eval" not in spa and "script-src 'self' 'unsafe-inline'" not in spa
    assert "frame-ancestors 'self'" in spa and "object-src 'none'" in spa and 'X-Content-Type-Options "nosniff"' in spa
    logged = h.render({**CFG, "access_log": "/var/log/nginx/sd_access.log", "error_log": "/var/log/nginx/sd_error.log"},
                      {"https": True, "redirect": True, "hsts": False, "server_names": ["a.b"], "cert_id": "x"})
    assert logged.count("access_log /var/log/nginx/sd_access.log;") == 2 and "error_log /var/log/nginx/sd_error.log;" in logged
    bad = h.render({**CFG, "access_log": "/var/log/x.log; include /etc/passwd"},
                   {"https": False, "redirect": True, "hsts": False, "server_names": ["a.b"], "cert_id": None})
    assert "include /etc/passwd" not in bad
    # public HTTPS port behind NAT (443 of the external IP taken): listen on both, redirect to the public one
    natted = h.render(CFG, {"https": True, "redirect": True, "hsts": False, "server_names": ["portal.example.com"],
                            "cert_id": "x", "https_port": 11443})
    assert "listen 443 ssl http2;" in natted and "listen 11443 ssl http2;" in natted
    assert "return 308 https://$host:11443$request_uri" in natted
    assert "error_page 497 =308 https://$host:$server_port$request_uri;" in natted
    monkeypatch.setattr(h, "nginx_version", lambda: (1, 26, 0))
    assert "http2 on;" in h.render(CFG, {"https": True, "redirect": False, "hsts": False, "server_names": ["a.b"], "cert_id": "x"})
    # the JS bundle is compressed (nginx.conf compresses only text/html by default)
    assert "gzip_types" in natted and "application/javascript" in natted and "gzip_types" in http
    # ingress (docs/REMOTE_ACCESS.md): the direct server always strips the ingress mark and Cloudflare's headers
    for conf in (http, https):
        assert 'proxy_set_header X-Portal-Ingress "";' in conf and 'proxy_set_header Cf-Access-Jwt-Assertion "";' in conf
        assert "X-Portal-Ingress tunnel" not in conf and "127.0.0.1:8088" not in conf
    tun = h.render(CFG, {"https": True, "redirect": True, "hsts": False, "server_names": ["portal.example.com"], "cert_id": "x",
                         "tunnel": {"enabled": True, "port": 8088}})
    tunnel_block = tun.split("listen 127.0.0.1:8088 default_server;")[1]
    assert "allow 127.0.0.1;" in tunnel_block and "deny all;" in tunnel_block and "proxy_set_header X-Portal-Ingress tunnel;" in tunnel_block
    assert "X-Real-IP $http_cf_connecting_ip" in tunnel_block and 'Cf-Access-Jwt-Assertion "";' not in tunnel_block
    assert "return 308" not in tunnel_block and "listen 80" not in tunnel_block       # no redirect on the tunnel
    assert tun.count("X-Portal-Ingress tunnel") == 1


def test_helper_rejects_bad_requests(monkeypatch, capsys):
    h = _helper()
    import io
    import sys
    for bad in ('{"https": true, "server_names": ["a.b"], "cert_id": "../../etc"}',
                '{"https": false, "server_names": ["a.b; include /etc/passwd"]}',
                '{"https": "yes", "server_names": ["a.b"]}', 'not json',
                '{"https": false, "server_names": ["a.b"], "https_port": 80}',
                '{"https": false, "server_names": ["a.b"], "https_port": "443; include x"}',
                '{"https": false, "server_names": ["a.b"], "tunnel": {"enabled": true, "port": 80}}',
                '{"https": false, "server_names": ["a.b"], "tunnel": {"enabled": true, "port": "8088; include x"}}',
                '{"https": false, "server_names": ["a.b"], "tunnel": {"enabled": "yes"}}',
                '{"https": false, "server_names": ["a.b"], "tunnel": {"enabled": true, "port": 8000}}'):
        monkeypatch.setattr(sys, "stdin", io.StringIO(bad))
        with pytest.raises(SystemExit) as e:
            h.read_request()
        assert e.value.code == 1


# --- API -----------------------------------------------------------------------------------------

async def _setup():
    async with AsyncSessionLocal() as db:
        creator_g = UserGroup(name=PREFIX + "_c", is_superuser=True, permissions={})
        admin_g = UserGroup(name=PREFIX + "_a", permissions=normalize_permissions({"system.backup": "write", "system.smtp": "write"}))
        db.add_all([creator_g, admin_g])
        await db.flush()
        users = {}
        for name, g in (("c", creator_g), ("a", admin_g)):
            u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[name] = u
        row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
        saved = {k: getattr(row, k) for k in ("tls_https", "tls_redirect", "tls_hsts", "tls_server_names", "tls_active_cert_id", "tls_applied_at", "tls_pending", "tls_https_port")} if row else None
        await db.commit()
        return {k: security.create_user_token(u) for k, u in users.items()}, saved


_STARTED = datetime.utcnow()


async def _cleanup(saved=None):
    async with AsyncSessionLocal() as db:
        ids = (await db.execute(select(TlsCertificate.id).where(TlsCertificate.name.like(PREFIX + "%")))).scalars().all()
        for cid in ids:
            tls.remove(cid)
        await db.execute(delete(TlsEvent).where(TlsEvent.user_name.like(PREFIX + "%")))
        # the watchdog's revert events are written as "system": remove those of the test run too
        await db.execute(delete(TlsEvent).where(TlsEvent.user_name == "system", TlsEvent.created_at >= _STARTED))
        await db.execute(delete(TlsEvent).where(TlsEvent.message.like("%portal.example.com%")))
        await db.execute(delete(TlsCertificate).where(TlsCertificate.id.in_(ids)))
        if saved is not None:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            for k, v in saved.items():
                setattr(row, k, v)
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        tokens, saved = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    app_client.portal.call(_cleanup, saved)


class _Calls(list):
    reverts: list


@pytest.fixture
def fake_helper(monkeypatch):
    calls = _Calls()

    async def helper(command, request=None):
        calls.append((command, request))
        return {"ok": True, "installed": True, "managed": True, "state": request or {}, "version": 4}

    async def live(name, port=443):
        return {"ok": False, "error": "test"}
    monkeypatch.setattr(tls, "helper", helper)
    monkeypatch.setattr(tls, "live_check", live)
    from app.tasks import tls_tasks
    reverts = []
    # never queue a real revert: the worker would re-apply nginx on this host
    monkeypatch.setattr(tls_tasks, "queue_revert", lambda token, seconds: reverts.append((token, seconds)))
    calls.reverts = reverts
    return calls


def test_tls_api_upload_self_signed_apply(ctx, fake_helper):
    client, h = ctx
    assert client.get("/api/tls/status", headers=h["a"]).status_code == 403
    assert client.get("/api/tls/certificates", headers=h["a"]).status_code == 403

    key, leaf, ca, leaf_pem, ca_pem = _ca_and_leaf(("portal.example.com",))
    r = client.post("/api/tls/certificates/upload", headers=h["c"], data={
        "name": PREFIX + " uploaded", "certificate_text": leaf_pem.decode(), "private_key_text": _key_pem(key).decode(),
        "chain_text": ca_pem.decode()})
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["source"] == "upload" and up["domains"] == ["portal.example.com"] and "privkey" not in r.text
    assert (tls.store_dir(up["id"]) / "privkey.pem").stat().st_mode & 0o777 == 0o600

    r = client.post("/api/tls/certificates/upload", headers=h["c"], files={"certificate": ("c.pem", leaf_pem), "private_key": ("k.pem", b"junk")})
    assert r.status_code == 400

    r = client.post("/api/tls/certificates/self-signed", headers=h["c"], json={"name": PREFIX + " self", "domains": ["portal.local"], "days": 30})
    assert r.status_code == 201 and r.json()["source"] == "self_signed"

    dl = client.get(f"/api/tls/certificates/{up['id']}/download", headers=h["c"])
    assert dl.status_code == 200 and b"BEGIN CERTIFICATE" in dl.content and b"PRIVATE KEY" not in dl.content

    # the certificate must cover the server names
    r = client.put("/api/tls/settings", headers=h["c"], json={"https": True, "server_names": ["other.example.com"], "active_cert_id": up["id"]})
    assert r.status_code == 400 and "other.example.com" in r.json()["detail"]
    r = client.put("/api/tls/settings", headers=h["c"], json={"https": True, "redirect": True, "hsts": True,
                                                              "server_names": ["portal.example.com", "localhost"], "active_cert_id": up["id"]})
    assert r.status_code == 200, r.text
    cmd, req = fake_helper[-1]
    assert cmd == "apply" and req == {"https": True, "redirect": True, "hsts": True,
                                      "server_names": ["portal.example.com", "localhost"], "cert_id": up["id"], "https_port": 443,
                                      "tunnel": req["tunnel"]}
    assert set(req["tunnel"]) == {"enabled", "port"}     # from ניהול → גישה מרחוק (whatever this host has configured)
    listing = client.get("/api/tls/certificates", headers=h["c"]).json()
    assert next(c for c in listing if c["id"] == up["id"])["is_active"] is True
    assert client.delete(f"/api/tls/certificates/{up['id']}", headers=h["c"]).status_code == 400   # active
    st = client.get("/api/tls/status", headers=h["c"]).json()
    assert st["settings"]["https"] is True and st["active"]["id"] == up["id"]

    r = client.put("/api/tls/settings", headers=h["c"], json={"https": False, "server_names": ["portal.example.com"]})
    assert r.status_code == 200 and fake_helper[-1][1]["https"] is False and fake_helper[-1][1]["cert_id"] is None
    assert any(e["action"] == "apply" for e in client.get("/api/tls/events", headers=h["c"]).json())


def test_tls_api_letsencrypt_validation(ctx, fake_helper, monkeypatch):
    client, h = ctx
    base = {"name": PREFIX + " le", "email": "admin@example.com"}
    assert client.post("/api/tls/certificates/letsencrypt", headers=h["c"], json={**base, "domains": ["10.0.0.1"]}).status_code == 400
    assert client.post("/api/tls/certificates/letsencrypt", headers=h["c"], json={**base, "domains": ["*.example.com"]}).status_code == 400
    assert client.post("/api/tls/certificates/letsencrypt", headers=h["c"],
                       json={**base, "domains": ["portal.example.com"], "challenge": "dns-cloudflare"}).status_code == 400
    queued = []
    from app.tasks import tls_tasks
    monkeypatch.setattr(tls_tasks, "queue_issue", lambda cid, force: queued.append((cid, force)))
    r = client.post("/api/tls/certificates/letsencrypt", headers=h["c"], json={**base, "domains": ["portal.example.com"], "staging": True})
    assert r.status_code == 202, r.text
    le = r.json()
    assert le["status"] == "pending" and le["acme_staging"] and queued == [(le["id"], False)]
    assert client.post(f"/api/tls/certificates/{le['id']}/renew", headers=h["c"]).status_code == 400   # already pending
    assert client.post("/api/tls/certificates/letsencrypt", headers=h["a"], json={**base, "domains": ["x.example.com"]}).status_code == 403


async def _revert(token):
    from app.routers.tls import revert_pending
    async with AsyncSessionLocal() as db:
        ok = await revert_pending(db, token)
        await db.commit()
        return ok


def test_risky_change_needs_confirmation_or_reverts(ctx, fake_helper):
    client, h = ctx
    cert = client.post("/api/tls/certificates/self-signed", headers=h["c"],
                       json={"name": PREFIX + " watchdog", "domains": ["portal.example.com"], "days": 30}).json()
    base = {"server_names": ["portal.example.com"]}
    client.put("/api/tls/settings", headers=h["c"], json={**base, "https": False})
    client.post("/api/tls/confirm", headers=h["c"])

    # turning HTTPS + redirect on is risky: it waits for confirmation and a revert is queued
    r = client.put("/api/tls/settings", headers=h["c"], json={**base, "https": True, "redirect": True, "active_cert_id": cert["id"]})
    assert r.status_code == 200 and r.json()["pending_confirm"] is True and r.json()["confirm_seconds"] == 180
    token, seconds = fake_helper.reverts[-1]
    assert seconds == 180 and client.get("/api/tls/status", headers=h["c"]).json()["pending"]["deadline"]
    # not confirmed: the revert restores the previous (HTTPS off) settings through the helper
    assert client.portal.call(_revert, token) is True
    cmd, req = fake_helper[-1]
    assert cmd == "apply" and req["https"] is False
    st = client.get("/api/tls/status", headers=h["c"]).json()
    assert st["settings"]["https"] is False and st["pending"] is None
    assert any("לא אושר" in (e["message"] or "") for e in client.get("/api/tls/events", headers=h["c"]).json())

    # confirmed: a later revert with the old token does nothing
    client.put("/api/tls/settings", headers=h["c"], json={**base, "https": True, "redirect": True, "active_cert_id": cert["id"]})
    token2, _ = fake_helper.reverts[-1]
    assert client.post("/api/tls/confirm", headers=h["c"]).json()["pending"] is False
    assert client.portal.call(_revert, token2) is False
    assert client.get("/api/tls/status", headers=h["c"]).json()["settings"]["https"] is True
    # a harmless change (names only, redirect unchanged) needs no confirmation
    r = client.put("/api/tls/settings", headers=h["c"], json={**base, "https": True, "redirect": True, "active_cert_id": cert["id"]})
    assert r.json()["pending_confirm"] is False
    client.put("/api/tls/settings", headers=h["c"], json={**base, "https": False})
    client.post("/api/tls/confirm", headers=h["c"])


def test_https_port_and_ip_names(ctx, fake_helper):
    client, h = ctx
    cert = client.post("/api/tls/certificates/self-signed", headers=h["c"],
                       json={"name": PREFIX + " port", "domains": ["portal.example.com"], "days": 30}).json()
    # an internal IP next to the public name does not block the apply (a public CA never covers IPs)
    r = client.put("/api/tls/settings", headers=h["c"], json={"https": True, "redirect": False, "active_cert_id": cert["id"],
                                                              "server_names": ["portal.example.com", "172.22.15.120"], "https_port": 11443})
    assert r.status_code == 200, r.text
    assert fake_helper[-1][1]["https_port"] == 11443 and r.json()["pending_confirm"] is True
    assert client.get("/api/tls/status", headers=h["c"]).json()["settings"]["https_port"] == 11443
    assert client.put("/api/tls/settings", headers=h["c"], json={"https": True, "active_cert_id": cert["id"],
                                                                 "server_names": ["other.example.com"]}).status_code == 400
    assert client.put("/api/tls/settings", headers=h["c"], json={"https": False, "server_names": ["a.example.com"],
                                                                 "https_port": 80}).status_code == 400
    client.put("/api/tls/settings", headers=h["c"], json={"https": False, "server_names": ["portal.example.com"]})
    client.post("/api/tls/confirm", headers=h["c"])


def test_wildcard_cert_with_only_ip_names_explains(ctx, fake_helper):
    client, h = ctx
    key, leaf, ca, leaf_pem, ca_pem = _ca_and_leaf(("*.example.com",))
    up = client.post("/api/tls/certificates/upload", headers=h["c"], data={
        "name": PREFIX + " wildcard", "certificate_text": leaf_pem.decode(), "private_key_text": _key_pem(key).decode()}).json()
    r = client.put("/api/tls/settings", headers=h["c"], json={"https": True, "active_cert_id": up["id"],
                                                              "server_names": ["172.22.15.120", "localhost"]})
    assert r.status_code == 400 and "portal.example.com" in r.json()["detail"]
    r = client.put("/api/tls/settings", headers=h["c"], json={"https": True, "active_cert_id": up["id"],
                                                              "server_names": ["portal.example.com", "172.22.15.120", "localhost"]})
    assert r.status_code == 200
    client.put("/api/tls/settings", headers=h["c"], json={"https": False, "server_names": ["portal.example.com"]})
    client.post("/api/tls/confirm", headers=h["c"])



def test_helper_v3_refuses_unknown_fields_and_app_refuses_old_helper(monkeypatch):
    """Production 2026-10-13: a v2 helper ignored "tunnel", answered ok, and Cloudflare showed 502."""
    import io
    import sys
    h = _helper()
    assert h.HELPER_VERSION >= tls.MIN_HELPER_VERSION
    for bad in ('{"https": false, "server_names": ["a.b"], "future": 1}',
                '{"https": false, "server_names": ["a.b"], "tunnel": {"enabled": true, "port": 8088, "x": 1}}'):
        monkeypatch.setattr(sys, "stdin", io.StringIO(bad))
        with pytest.raises(SystemExit) as e:
            h.read_request()
        assert e.value.code == 1
    want = {"tunnel": {"enabled": True, "port": 8088}}
    assert "ישן" in tls.helper_outdated({"ok": True, "version": 2, "state": want}, want)
    assert "ישן" in tls.helper_outdated({"ok": True, "state": want}, want)                    # no version = before v3
    assert "בלי כניסת המנהרה" in tls.helper_outdated({"ok": True, "version": 4, "state": {"tunnel": {"enabled": False}}}, want)
    assert tls.helper_outdated({"ok": True, "version": 4, "state": want}, want) is None
    assert tls.helper_outdated({"ok": False, "error": "x"}, want) is None
