"""Browser sessions ride on an httpOnly cookie (security audit 2026-11-06, 2-M3): the SPA never sees the token, a change made
with the cookie needs the SPA's header (CSRF guard), Bearer clients keep working. Temporary users rbactest_*."""
import pytest

from app.core import security
from tests.test_rbac_api import PASSWORD, PREFIX, env  # noqa: F401 — env fixture

WEB = {"X-Portal-Client": "web"}


@pytest.fixture(autouse=True)
def _clean_jar(app_client):
    app_client.cookies.clear()          # one client for every test: a leftover cookie would sign other tests in
    yield
    app_client.cookies.clear()


def _login(client, name="reader", headers=None):
    return client.post("/api/auth/token", data={"username": PREFIX + name, "password": PASSWORD}, headers=headers or {})


def test_web_login_sets_httponly_cookie_and_hides_the_token(env):
    r = _login(env.client, headers=WEB)
    assert r.status_code == 200 and r.json()["token_type"] == "cookie" and "access_token" not in r.json()
    cookie = r.headers["set-cookie"].lower()
    assert f"{security.SESSION_COOKIE}=" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "secure" not in cookie                                   # plain http in the tests
    assert env.client.get("/api/auth/me").json()["username"] == PREFIX + "reader"       # the jar sends it on its own


def test_https_proxy_marks_the_cookie_secure(env):
    r = _login(env.client, headers={**WEB, "X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_api_client_still_gets_the_token_and_no_cookie(env):
    r = _login(env.client)
    assert r.json()["access_token"] and "set-cookie" not in r.headers
    assert env.client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200


def test_cookie_change_needs_the_spa_header(env):
    _login(env.client, headers=WEB)
    body = {"old_password": "wrong", "new_password": "Another-Password-2026"}
    r = env.client.post("/api/users/change-password", json=body)             # a forged cross-site request has no header
    assert r.status_code == 403 and "CSRF" in r.json()["detail"]
    r = env.client.post("/api/users/change-password", json=body, headers=WEB)
    assert r.status_code == 400                                              # got past the guard: wrong current password
    assert env.client.get("/api/auth/me").status_code == 200                 # reading needs no header


def test_bearer_needs_no_header_and_wins_over_a_cookie(env):
    _login(env.client, "reader", WEB)
    other = env.headers("useradmin")
    assert env.client.get("/api/auth/me", headers=other).json()["username"] == PREFIX + "useradmin"
    assert env.client.post("/api/users/change-password", json={"old_password": "x", "new_password": "y" * 12}, headers=other).status_code == 400


def test_logout_revokes_and_clears_the_cookie(env):
    _login(env.client, headers=WEB)
    token = env.client.cookies.get(security.SESSION_COOKIE)
    assert token
    r = env.client.post("/api/auth/logout", headers=WEB)
    assert r.status_code == 200 and f"{security.SESSION_COOKIE}=" in r.headers["set-cookie"] and "max-age=0" in r.headers["set-cookie"].lower()
    env.client.cookies.clear()
    # the old value is dead on the server too, not only removed from the browser
    assert env.client.get("/api/auth/me", cookies={security.SESSION_COOKIE: token}).status_code == 401


def test_no_session_at_all_is_401(env):
    assert env.client.get("/api/auth/me").status_code == 401
    assert env.client.get("/api/auth/me", cookies={security.SESSION_COOKIE: "not-a-jwt"}).status_code == 401


def test_password_change_renews_the_cookie(env):
    r = _login(env.client, "nothing2", WEB)
    old = env.client.cookies.get(security.SESSION_COOKIE)
    r = env.client.post("/api/users/change-password", json={"old_password": PASSWORD, "new_password": "Brand-New-Pass-2026"}, headers=WEB)
    assert r.status_code == 200 and r.json()["token_type"] == "cookie" and "access_token" not in r.json()
    new = env.client.cookies.get(security.SESSION_COOKIE)
    assert new and new != old
    assert env.client.get("/api/auth/me").status_code == 200
    assert env.client.get("/api/auth/me", cookies={security.SESSION_COOKIE: old}).status_code == 401   # the old session ended


def test_api_answers_carry_a_strict_csp(env):
    h = env.client.get("/api/auth/me").headers["content-security-policy"]
    assert "default-src 'none'" in h and "unsafe" not in h and "frame-ancestors 'none'" in h
    assert "unsafe-eval" not in env.client.get("/api/docs").headers["content-security-policy"]
