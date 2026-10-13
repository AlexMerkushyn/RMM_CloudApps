"""
Two-factor login (Duo) and the Creator-only e-mail fallback. Duo and SMTP are replaced by fakes;
Redis (pending logins) is the real one. Temporary users rbactest_mfa*.
"""
import pytest
from sqlalchemy import delete, select, text, update

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import mfa_service as mfa

PREFIX = "rbactest_mfa"
PASSWORD = "Temp-Password-2026"


async def _setup():
    async with AsyncSessionLocal() as db:
        creator_g = UserGroup(name=PREFIX + "_c", is_superuser=True, permissions={})
        tech_g = UserGroup(name=PREFIX + "_t", permissions=normalize_permissions({"domains": "read"}))
        db.add_all([creator_g, tech_g])
        await db.flush()
        for name, g, on in (("c", creator_g, True), ("t", tech_g, True), ("plain", tech_g, False), ("new", tech_g, False)):
            db.add(User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com", full_name=name,
                        hashed_password=security.get_password_hash(PASSWORD), group_id=g.id, mfa_enabled=on))
        await db.commit()


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _set_version(username: str):
    async with AsyncSessionLocal() as db:
        await db.execute(update(User).where(User.username == username).values(token_version=User.token_version + 1))
        await db.commit()


@pytest.fixture(scope="module")
def client(app_client):
    try:
        app_client.portal.call(_cleanup)
        app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client
    app_client.portal.call(_cleanup)


@pytest.fixture
def duo(monkeypatch):
    """Fake Duo: `state['up']` switches health, `state['allow']` the 2FA result; mails are recorded."""
    state = {"up": True, "allow": True, "active": True, "mails": [], "exchanged": []}

    async def load_duo(_db):
        return mfa.DuoConfig(state["active"], "C" * 20, "S" * 40, "api-test.duosecurity.com", "username", "https://portal.test")

    async def health(_cfg):
        return (True, None) if state["up"] else (False, "connection refused")

    async def auth_url(_cfg, user, redirect_uri):
        st = f"state-{user.username}-{len(state['exchanged'])}-xxxxxxxxxxxx"
        state["last_state"] = st
        state["redirect"] = redirect_uri
        return f"https://api-test.duosecurity.com/oauth/v1/authorize?state={st}", st

    async def exchange(_cfg, user, redirect_uri, code):
        state["exchanged"].append((user.username, redirect_uri, code))
        if not state["allow"]:
            raise mfa.MfaError("Duo דחה את הכניסה")
        return {"auth_result": {"result": "allow"}}

    async def fake_smtp(_db):
        return object()

    async def fake_send(_smtp, to, subject, body, attachments=None, reply_to=None):
        state["mails"].append({"to": to, "body": body})
        return True, None

    import app.routers.mfa as mfa_router
    monkeypatch.setattr(mfa, "load_duo", load_duo)
    monkeypatch.setattr(mfa, "duo_health", health)
    monkeypatch.setattr(mfa, "duo_auth_url", auth_url)
    monkeypatch.setattr(mfa, "duo_exchange", exchange)
    monkeypatch.setattr(mfa_router, "resolve_any_smtp", fake_smtp)
    monkeypatch.setattr(mfa_router, "send_html", fake_send)
    return state


def _login(client, name):
    return client.post("/api/auth/token", data={"username": f"{PREFIX}_{name}", "password": PASSWORD})


def _me(client, token):
    return client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_without_mfa_login_is_unchanged(client, duo):
    r = _login(client, "plain")
    assert r.status_code == 200 and r.json()["access_token"] and not r.json().get("mfa_required")
    assert _me(client, r.json()["access_token"]).json()["mfa_enabled"] is False


def test_duo_login(client, duo):
    r = _login(client, "t")
    body = r.json()
    assert r.status_code == 200 and body["mfa_required"] and "access_token" not in body
    assert body["duo_auth_url"].startswith("https://api-test.duosecurity.com/") and body["email_fallback"] is False
    assert duo["redirect"] == "https://portal.test/login/duo-callback"

    r = client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "code-123"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    assert _me(client, token).json()["username"] == f"{PREFIX}_t"
    assert duo["exchanged"][-1] == (f"{PREFIX}_t", "https://portal.test/login/duo-callback", "code-123")
    # one-time: the same state cannot be used again
    assert client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "code-123"}).status_code == 401


def test_duo_denied_and_expired(client, duo):
    _login(client, "t")
    duo["allow"] = False
    r = client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "c"})
    assert r.status_code == 401
    duo["allow"] = True
    assert client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "c"}).status_code == 401
    # a password change between the two steps cancels the pending login
    _login(client, "t")
    client.portal.call(_set_version, f"{PREFIX}_t")
    assert client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "c"}).status_code == 401
    assert client.post("/api/auth/mfa/duo/callback", json={"state": "x" * 20, "duo_code": "c"}).status_code == 401


def test_duo_unreachable_only_creator_gets_email_code(client, duo):
    duo["up"] = False
    r = _login(client, "t").json()
    assert r["mfa_required"] and r["duo_available"] is False and r["email_fallback"] is False and "duo_auth_url" not in r
    assert client.post("/api/auth/mfa/email/send", json={"mfa_token": r["mfa_token"]}).status_code == 403

    r = _login(client, "c").json()
    assert r["email_fallback"] is True
    t = r["mfa_token"]
    s = client.post("/api/auth/mfa/email/send", json={"mfa_token": t})
    assert s.status_code == 200 and "***" in s.json()["sent_to"]
    mail = duo["mails"][-1]
    assert mail["to"] == [f"{PREFIX}_c@example.com"]
    import re
    code = re.search(r">(\d{6})<", mail["body"]).group(1)
    # immediate resend is throttled
    assert client.post("/api/auth/mfa/email/send", json={"mfa_token": t}).status_code == 429
    wrong = "000000" if code != "000000" else "111111"
    r = client.post("/api/auth/mfa/email/verify", json={"mfa_token": t, "code": wrong})
    assert r.status_code == 401 and "נותרו 4" in r.json()["detail"]
    r = client.post("/api/auth/mfa/email/verify", json={"mfa_token": t, "code": code})
    assert r.status_code == 200 and _me(client, r.json()["access_token"]).json()["is_superuser"]
    assert client.post("/api/auth/mfa/email/verify", json={"mfa_token": t, "code": code}).status_code == 401


def test_email_code_not_allowed_while_duo_is_up(client, duo):
    duo["up"] = False
    t = _login(client, "c").json()["mfa_token"]
    duo["up"] = True
    assert client.post("/api/auth/mfa/email/send", json={"mfa_token": t}).status_code == 400


def test_email_code_attempt_limit(client, duo):
    duo["up"] = False
    t = _login(client, "c").json()["mfa_token"]
    client.post("/api/auth/mfa/email/send", json={"mfa_token": t})
    for _ in range(mfa.EMAIL_MAX_ATTEMPTS):
        client.post("/api/auth/mfa/email/verify", json={"mfa_token": t, "code": "999999"})
    r = client.post("/api/auth/mfa/email/verify", json={"mfa_token": t, "code": "999999"})
    assert r.status_code == 401


def test_duo_switched_off_logs_in_with_password(client, duo):
    duo["active"] = False
    r = _login(client, "t").json()
    assert r.get("access_token") and not r.get("mfa_required")


def test_enroll_and_only_creator_disables(client, duo):
    tech = _login(client, "new").json()["access_token"]
    h = {"Authorization": f"Bearer {tech}"}
    st = client.get("/api/auth/mfa/status", headers=h).json()
    assert st == {**st, "duo_active": True, "mfa_enabled": False, "can_disable": False}
    r = client.post("/api/auth/mfa/enroll", headers=h)
    assert r.status_code == 200 and r.json()["duo_auth_url"]
    r = client.post("/api/auth/mfa/duo/callback", json={"state": duo["last_state"], "duo_code": "c"})
    assert r.status_code == 200 and r.json() == {"enrolled": True}
    assert client.get("/api/auth/mfa/status", headers=h).json()["mfa_enabled"] is True
    # next login needs Duo
    assert _login(client, "new").json()["mfa_required"] is True

    me = _me(client, tech).json()
    assert client.put(f"/api/users/{me['id']}/mfa", headers=h, json={"enabled": False}).status_code == 403
    duo["up"] = False
    creator_login = _login(client, "c").json()
    client.post("/api/auth/mfa/email/send", json={"mfa_token": creator_login["mfa_token"]})
    import re
    code = re.search(r">(\d{6})<", duo["mails"][-1]["body"]).group(1)
    creator = client.post("/api/auth/mfa/email/verify", json={"mfa_token": creator_login["mfa_token"], "code": code}).json()["access_token"]
    hc = {"Authorization": f"Bearer {creator}"}
    r = client.put(f"/api/users/{me['id']}/mfa", headers=hc, json={"enabled": False})
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert not _login(client, "new").json().get("mfa_required")
    users = client.get("/api/users/", headers=hc).json()
    assert any(u["username"] == f"{PREFIX}_new" and u["mfa_enabled"] is False for u in users)

    assert client.get("/api/auth/duo/settings", headers=h).status_code == 403
    assert client.get("/api/auth/duo/settings", headers=hc).status_code == 200
    assert client.post("/api/auth/duo/test", headers=h).status_code == 403


def test_redirect_base_requires_https():
    """Duo rejects an http:// redirect_uri ('must begin with https://'), so the portal never sends one."""
    from types import SimpleNamespace
    from app.routers.auth import redirect_base

    def cfg(url, https=False):
        return mfa.DuoConfig(True, "C" * 20, "S" * 40, "api.duo", "username", url, https)
    req = SimpleNamespace(headers={"origin": "http://portal.test"})
    assert redirect_base(cfg("https://portal.test/"), req) == "https://portal.test"
    assert redirect_base(cfg("http://portal.test"), req) is None                  # portal without HTTPS
    assert redirect_base(cfg("http://portal.test", https=True), req) == "https://portal.test"
    assert redirect_base(cfg(None, https=True), req) == "https://portal.test"      # Origin upgraded
    assert redirect_base(cfg(None), SimpleNamespace(headers={})) is None


def test_duo_settings_reject_http_portal_url(client, duo):
    duo["up"] = False
    r = _login(client, "c").json()
    client.post("/api/auth/mfa/email/send", json={"mfa_token": r["mfa_token"]})
    import re
    code = re.search(r">(\d{6})<", duo["mails"][-1]["body"]).group(1)
    token = client.post("/api/auth/mfa/email/verify", json={"mfa_token": r["mfa_token"], "code": code}).json()["access_token"]
    body = {"enabled": False, "client_id": None, "api_host": None, "username_field": "username", "portal_url": "http://portal.test"}
    r = client.put("/api/auth/duo/settings", headers={"Authorization": f"Bearer {token}"}, json=body)
    assert r.status_code == 422 and "https://" in r.text


def test_create_with_2fa_and_only_users_mfa_turns_it_off(client, duo):
    """Owner 2026-10-13: 2FA can be switched on when the user is created (no self-enrolment needed); turning it off —
    only with users.mfa:write (Creator always), and only for users not above the actor."""
    async def setup():
        async with AsyncSessionLocal() as db:
            mgr_g = UserGroup(name=PREFIX + "_m", permissions=normalize_permissions({"users": "write", "users.mfa": "write", "domains": "read"}))
            hr_g = UserGroup(name=PREFIX + "_h", permissions=normalize_permissions({"users": "write", "domains": "read"}))
            db.add_all([mgr_g, hr_g])
            await db.flush()
            out = {"tech_group": str((await db.execute(select(UserGroup).where(UserGroup.name == PREFIX + "_t"))).scalars().first().id)}
            for name, g in (("mgr", mgr_g), ("hr", hr_g)):
                u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com", full_name=name,
                         hashed_password=security.get_password_hash(PASSWORD), group_id=g.id)
                db.add(u)
                await db.flush()
                out[name] = security.create_user_token(u)
            creator = (await db.execute(select(User).where(User.username == f"{PREFIX}_c"))).scalars().first()
            out["creator_id"] = str(creator.id)
            await db.commit()
            return out
    t = client.portal.call(setup)
    hm, hh = {"Authorization": f"Bearer {t['mgr']}"}, {"Authorization": f"Bearer {t['hr']}"}
    body = {"username": f"{PREFIX}_born2fa", "email": f"{PREFIX}_born2fa@example.com", "password": "Strong-Pass-2026x",
            "group_id": t["tech_group"], "send_email": False, "mfa_enabled": True}
    # HR (users:write, no users.mfa) may create a user with 2FA already on — it only adds protection
    r = client.post("/api/users/", headers=hh, json=body)
    assert r.status_code == 200 and r.json()["mfa_enabled"] is True, r.text
    new_id = r.json()["id"]
    r = client.post("/api/auth/token", data={"username": f"{PREFIX}_born2fa", "password": "Strong-Pass-2026x"})
    assert r.json().get("mfa_required") is True                 # straight to Duo — no self-enrolment step
    # without Duo configured the option is refused (the user could not log in)
    duo["active"] = False
    r = client.post("/api/users/", headers=hh, json={**body, "username": f"{PREFIX}_nodu", "email": f"{PREFIX}_nodu@example.com"})
    assert r.status_code == 400 and "Duo" in r.json()["detail"]
    duo["active"] = True
    # turning it off: not with users:write alone
    assert client.put(f"/api/users/{new_id}/mfa", headers=hh, json={"enabled": False}).status_code == 403
    assert client.get("/api/auth/mfa/status", headers=hh).json()["can_disable"] is False
    # with users.mfa — yes, for a user not above the actor
    assert client.get("/api/auth/mfa/status", headers=hm).json()["can_disable"] is True
    r = client.put(f"/api/users/{new_id}/mfa", headers=hm, json={"enabled": False})
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert client.put(f"/api/users/{new_id}/mfa", headers=hm, json={"enabled": True}).status_code == 200
    # never for someone with more permissions (the Creator)
    r = client.put(f"/api/users/{t['creator_id']}/mfa", headers=hm, json={"enabled": False})
    assert r.status_code == 403 and "גבוהות" in r.json()["detail"]
