"""
Fail-closed guard: every API route must depend on get_current_user (directly or through
check_permission / check_any_permission / require_module_access / require_superuser).
A new endpoint without an authorization dependency fails this test.
"""
import os

import pytest

os.environ.setdefault("POSTGRES_USER", "x")

from fastapi.routing import APIRoute  # noqa: E402

from app import dependencies as D  # noqa: E402
from app.main import app  # noqa: E402

# The MFA second step runs before a session exists; it is bound to the one-time mfa_token / Duo state
# from a correct password (app/routers/mfa.py) and rate-limited.
PUBLIC = {("POST", "/api/auth/token"), ("GET", "/"),
          # uptime check: only ok / fail and which part (db | redis | worker), no data, 30/minute (routers/health.py)
          ("GET", "/api/health"),
          # «שכחתי סיסמה»: tells the recipients / Creators, the same answer for any input, 3/minute (routers/auth.py)
          ("POST", "/api/auth/forgot-password"),
          ("POST", "/api/auth/mfa/duo/callback"), ("POST", "/api/auth/mfa/duo/retry"),
          ("POST", "/api/auth/mfa/email/send"), ("POST", "/api/auth/mfa/email/verify"),
          # WhatsApp provider webhook: a random token in the path (+ Meta's X-Hub-Signature-256), routers/whatsapp.py
          ("GET", "/api/whatsapp/webhook/{token}"), ("POST", "/api/whatsapp/webhook/{token}"),
          # «בוט טכנאים» webhook (Meta): random token in the path + X-Hub-Signature-256, routers/wa_relay.py
          ("GET", "/api/wa-relay/webhook/{token}"), ("POST", "/api/wa-relay/webhook/{token}"),
          # «קריאות שירות» satisfaction survey (stage 5c-3): a 256-bit random token in the path is the only key, only its SHA-256 is stored;
          # exposes only the ticket number / subject, one answer, 404 when the option is off — routers/service_calls_public.py
          ("GET", "/api/public/survey/{token}"), ("POST", "/api/public/survey/{token}"),
          # FortiGate push: the company token in the first line of the body (SHA-256 in fw_sources), routers/firewall.py
          ("POST", "/api/integrations/fortigate/push"), ("POST", "/api/integrations/fortigate/push/{kind}"),
          ("POST", "/api/integrations/fortigate/push/{kind}/{sub}"),
          # Active Directory push of a company's script: only its token (Bearer, SHA-256 in the DB), routers/ad_sync.py
          ("POST", "/api/integrations/ad/sync"),
          # Seamless login through Cloudflare Access: only on the tunnel ingress, bound to the signed Access JWT
          # (RemoteAccessMiddleware + services/remote_access.py); status tells the login page which ingress it is on
          ("GET", "/api/auth/sso/status"), ("POST", "/api/auth/sso/cloudflare")}


def _depends_on_user(dependant) -> bool:
    for dep in dependant.dependencies:
        if dep.call in (D.get_current_user, D.get_token_payload):
            return True
        if _depends_on_user(dep):
            return True
    return False


def _routes():
    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods:
                yield method, route.path, route


@pytest.mark.parametrize("method,path,route", list(_routes()), ids=lambda v: v if isinstance(v, str) else "")
def test_route_requires_authentication(method, path, route):
    if (method, path) in PUBLIC:
        return
    assert _depends_on_user(route.dependant), f"{method} {path} has no authorization dependency"


def test_public_routes_are_only_the_expected_ones():
    unauthenticated = {(m, p) for m, p, r in _routes() if not _depends_on_user(r.dependant)}
    assert unauthenticated == PUBLIC


def test_no_unknown_permission_keys_in_code():
    # check_permission validates keys at import time; importing the app above already proves it,
    # this asserts the validation itself works.
    with pytest.raises(KeyError):
        D.check_permission("management", "read")
