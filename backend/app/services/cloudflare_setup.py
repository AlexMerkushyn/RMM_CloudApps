"""
The remote-access wizard's Cloudflare side (docs/REMOTE_ACCESS.md «אשף ההגדרה»): with an API token of the owner's
Cloudflare account the portal creates / updates everything itself — the tunnel and its public hostname, the DNS record,
the Access application (who may enter, through which login) and, in the «only through Cloudflare» mode, Bypass
applications for the paths that systems call (WhatsApp / FortiGate / AD) — and checks the result from outside.

Only objects the wizard made are touched: the tunnel by its name (TUNNEL_NAME), the DNS record of the chosen host,
the Access applications of that host (and its machine paths), the reusable policies by their names. Deleting (`remove`)
deletes only the ids saved in the settings (`cf`). The API token is kept Fernet-encrypted, never returned.

Every call goes through `CF.call` (https://api.cloudflare.com/client/v4); a failed step stops with a Hebrew reason.
"""
import logging
from typing import Optional

import httpx

log = logging.getLogger(__name__)
API = "https://api.cloudflare.com/client/v4"
TUNNEL_NAME = "cloudapps-portal"
POLICY_ALLOW = "CloudApps portal — allowed users"
POLICY_BYPASS = "CloudApps portal — systems (bypass)"
# what systems call — no person, so no Cloudflare Access login; each one is protected by its own token / signature
MACHINE_PATHS = ["/api/whatsapp/webhook/", "/api/wa-relay/webhook/", "/api/integrations/fortigate/push", "/api/integrations/ad/sync"]
MACHINE_LABEL = {"/api/whatsapp/webhook/": "WhatsApp → Priority (Meta)", "/api/wa-relay/webhook/": "בוט טכנאים (Meta)",
                 "/api/integrations/fortigate/push": "FortiGate של הלקוחות", "/api/integrations/ad/sync": "סקריפטי Active Directory"}
# open to everyone in both modes (2026-10-22): the self-hosted draw.io — static files only, no portal data (a diagram reaches
# the editor by postMessage). The editor runs in a sandboxed iframe with an opaque origin, so its own requests never carry
# the Access cookie (SameSite=Lax): behind Access every file was a redirect to the login → a white diagram editor.
EDITOR_PATH = "/drawio"
EDITOR_LABEL = "עורך הדיאגרמות (draw.io — קבצים סטטיים)"
# what the token needs (the wizard shows this list; `permissions` checks the reading side of each)
PERMISSIONS = [
    ("account", "Cloudflare Tunnel", "Edit"),
    ("account", "Access: Apps and Policies", "Edit"),
    ("account", "Access: Organizations, Identity Providers, and Groups", "Read"),
    ("zone", "DNS", "Edit"),
    ("zone", "Zone", "Read"),
]


class CFError(Exception):
    pass


class CF:
    def __init__(self, token: str, client: Optional[httpx.AsyncClient] = None):
        self.token = token.strip()
        self.client = client
        self.calls = 0

    async def call(self, method: str, path: str, json=None, params=None, raw: bool = False):
        own = self.client is None
        c = self.client or httpx.AsyncClient(timeout=30)
        try:
            self.calls += 1
            r = await c.request(method, API + path, json=json, params=params, headers={"Authorization": f"Bearer {self.token}"})
        except httpx.HTTPError as e:
            raise CFError(f"אין חיבור ל-Cloudflare: {type(e).__name__}")
        finally:
            if own:
                await c.aclose()
        try:
            d = r.json()
        except ValueError:
            raise CFError(f"Cloudflare החזיר {r.status_code} בלי JSON")
        if raw:
            return r.status_code, d
        if not d.get("success", r.status_code < 300):
            errs = d.get("errors") or []
            msg = "; ".join(f"{e.get('code')}: {e.get('message')}" for e in errs if isinstance(e, dict)) or f"HTTP {r.status_code}"
            if r.status_code in (401, 403) or any(isinstance(e, dict) and e.get("code") in (10000, 9109, 10001) for e in errs):
                msg += " — לטוקן אין הרשאה לפעולה הזו"
            raise CFError(msg)
        return d.get("result")


# ---------- connect ----------

ACCOUNT_ID = __import__("re").compile(r"^[0-9a-f]{32}$")


async def connect(cf: CF, account_id: Optional[str] = None) -> dict:
    """The accounts and active zones the token sees (the wizard offers them as lists — nothing to type).

    /accounts is often EMPTY for a token without «Account Settings: Read» (seen on production 2026-10-13) although the
    token works — so the accounts also come from the zones it sees (every zone names its account), and as the last
    resort the person types the Account ID (it is checked right away against the tunnel API)."""
    async def safe(path, params=None):
        try:
            return await cf.call("GET", path, params=params) or []
        except CFError:
            return None
    verify = await safe("/user/tokens/verify")
    accounts = await safe("/accounts", {"per_page": 50}) or []
    zones = await safe("/zones", {"per_page": 100, "status": "active"}) or []
    found = {a["id"]: {"id": a["id"], "name": a.get("name")} for a in accounts if a.get("id")}
    for z in zones:
        acc = z.get("account") or {}
        if acc.get("id") and acc["id"] not in found:
            found[acc["id"]] = {"id": acc["id"], "name": acc.get("name") or acc["id"]}
    manual = (account_id or "").strip().lower()
    if manual:
        if not ACCOUNT_ID.match(manual):
            raise CFError("Account ID הוא 32 תווים (0-9, a-f) — מופיע בכתובת dash.cloudflare.com/<Account ID> או בדף הדומיין, בעמודה הימנית")
        if await safe(f"/accounts/{manual}/cfd_tunnel", {"per_page": 1}) is None:
            raise CFError("החשבון לא נגיש לטוקן — בדקו את ה-Account ID ושב-Account Resources של הטוקן נבחר החשבון הזה")
        found.setdefault(manual, {"id": manual, "name": manual})
    if not found:
        state = "הטוקן תקין" if isinstance(verify, dict) and verify.get("status") == "active" else \
            "הטוקן לא אומת (אולי זה טוקן של חשבון — זה בסדר)" if verify is None else "הטוקן לא פעיל"
        raise CFError(f"{state}, אבל לא נמצא חשבון: הטוקן לא רואה אף דומיין ואף חשבון. "
                      "הוסיפו לטוקן Zone Resources ← Include ← Specific zone ← הדומיין של הפורטל (עם Zone · Zone · Read), "
                      "או הזינו כאן את ה-Account ID")
    return {"accounts": list(found.values()),
            "zones": [{"id": z["id"], "name": z["name"], "account_id": (z.get("account") or {}).get("id")} for z in zones]}


async def permissions(cf: CF, account_id: str, zone_id: Optional[str]) -> list[dict]:
    """Can the token read each area the wizard writes? (writing can't be checked without writing)"""
    checks = [("Cloudflare Tunnel", f"/accounts/{account_id}/cfd_tunnel", {"per_page": 1}),
              ("Access: Apps and Policies", f"/accounts/{account_id}/access/apps", {"per_page": 1}),
              ("Access: Identity Providers", f"/accounts/{account_id}/access/identity_providers", None),
              ("Zero Trust (Team domain)", f"/accounts/{account_id}/access/organizations", None)]
    if zone_id:
        checks.append(("DNS", f"/zones/{zone_id}/dns_records", {"per_page": 1}))
    out = []
    for label, path, params in checks:
        try:
            await cf.call("GET", path, params=params)
            out.append({"label": label, "ok": True, "message": "יש גישה"})
        except CFError as e:
            hint = ""
            if "organizations" in path:
                hint = " — אם Zero Trust עוד לא הופעל בחשבון: dash.cloudflare.com ← Zero Trust, בחירת שם צוות ותוכנית Free"
            out.append({"label": label, "ok": False, "message": f"{e}{hint}"})
    return out


async def team(cf: CF, account_id: str) -> str:
    org = await cf.call("GET", f"/accounts/{account_id}/access/organizations")
    dom = (org or {}).get("auth_domain")
    if not dom:
        raise CFError("Zero Trust לא הופעל בחשבון: dash.cloudflare.com ← Zero Trust, בחירת שם צוות ותוכנית Free")
    return dom


async def identity_providers(cf: CF, account_id: str) -> list[dict]:
    rows = await cf.call("GET", f"/accounts/{account_id}/access/identity_providers") or []
    return [{"id": r["id"], "name": r.get("name"), "type": r.get("type")} for r in rows]


async def dns_state(cf: CF, zone_id: str, host: str) -> dict:
    rows = await cf.call("GET", f"/zones/{zone_id}/dns_records", params={"name": host}) or []
    return {"records": [{"id": r["id"], "type": r["type"], "content": r.get("content"), "proxied": r.get("proxied")} for r in rows]}


# ---------- apply ----------

async def _tunnel(cf: CF, acc: str) -> dict:
    rows = await cf.call("GET", f"/accounts/{acc}/cfd_tunnel", params={"name": TUNNEL_NAME, "is_deleted": "false"}) or []
    if rows:
        return rows[0]
    return await cf.call("POST", f"/accounts/{acc}/cfd_tunnel", json={"name": TUNNEL_NAME, "config_src": "cloudflare"})


async def _policy(cf: CF, acc: str, name: str, decision: str, include: list) -> Optional[str]:
    """A reusable Access policy by name (created / updated); None when the account has no reusable policies (legacy)."""
    try:
        rows = await cf.call("GET", f"/accounts/{acc}/access/policies", params={"per_page": 100}) or []
    except CFError:
        return None
    body = {"name": name, "decision": decision, "include": include, "exclude": [], "require": []}
    hit = next((r for r in rows if r.get("name") == name), None)
    if hit:
        await cf.call("PUT", f"/accounts/{acc}/access/policies/{hit['id']}", json=body)
        return hit["id"]
    return (await cf.call("POST", f"/accounts/{acc}/access/policies", json=body))["id"]


async def _app(cf: CF, acc: str, domain: str, name: str, policy_id: Optional[str], legacy: dict, extra: dict) -> dict:
    """The self-hosted Access application of `domain` (host or host/path), created or updated, with its policy."""
    apps = await cf.call("GET", f"/accounts/{acc}/access/apps", params={"per_page": 200}) or []
    hit = next((a for a in apps if (a.get("domain") or "").rstrip("/") == domain.rstrip("/")), None)
    body = {"name": name, "type": "self_hosted", "domain": domain, "app_launcher_visible": False, **extra}
    if policy_id:
        body["policies"] = [{"id": policy_id, "precedence": 1}]
    app = await cf.call("PUT" if hit else "POST", f"/accounts/{acc}/access/apps" + (f"/{hit['id']}" if hit else ""), json=body)
    if not policy_id:          # legacy accounts: an application-scoped policy
        pols = await cf.call("GET", f"/accounts/{acc}/access/apps/{app['id']}/policies") or []
        p = next((x for x in pols if x.get("name") == legacy["name"]), None)
        await cf.call("PUT" if p else "POST", f"/accounts/{acc}/access/apps/{app['id']}/policies" + (f"/{p['id']}" if p else ""),
                      json={**legacy, "precedence": 1})
    return app


async def apply(cf: CF, cfg: dict, opts: dict) -> dict:
    """Creates / updates everything (idempotent). opts: account_id, zone_id, host, mode, idps [ids], emails [..],
    domains [..], replace_dns (bool), port. Returns {steps: [{key, label, ok, message}], cf: state, team, aud, token}."""
    acc, zone, host, port = opts["account_id"], opts["zone_id"], opts["host"].lower(), int(opts["port"])
    steps: list[dict] = []
    state = dict(cfg.get("cf") or {})
    out = {"steps": steps, "cf": state, "team": None, "aud": None, "token": None}

    def step(key, label, ok, message):
        steps.append({"key": key, "label": label, "ok": ok, "message": message})
        return ok

    try:
        tdom = await team(cf, acc)
        out["team"] = tdom
        step("team", "Zero Trust", True, tdom)
    except CFError as e:
        step("team", "Zero Trust", False, str(e))
        return out
    try:
        t = await _tunnel(cf, acc)
        state.update(tunnel_id=t["id"], tunnel_name=TUNNEL_NAME, account_id=acc, zone_id=zone, host=host, mode=opts["mode"])
        await cf.call("PUT", f"/accounts/{acc}/cfd_tunnel/{t['id']}/configurations",
                      json={"config": {"ingress": [{"hostname": host, "service": f"http://127.0.0.1:{port}", "originRequest": {}},
                                                   {"service": "http_status:404"}]}})
        step("tunnel", "Tunnel", True, f"{TUNNEL_NAME} → {host} → 127.0.0.1:{port}")
    except CFError as e:
        step("tunnel", "Tunnel", False, str(e))
        return out
    target = f"{state['tunnel_id']}.cfargotunnel.com"
    try:
        rows = (await dns_state(cf, zone, host))["records"]
        mine = next((r for r in rows if r["type"] == "CNAME" and r["content"] == target), None)
        if mine:
            if not mine["proxied"]:
                await cf.call("PATCH", f"/zones/{zone}/dns_records/{mine['id']}", json={"proxied": True})
            state["dns_id"] = mine["id"]
            step("dns", "DNS", True, f"{host} → Tunnel (קיים)")
        elif rows and not opts.get("replace_dns"):
            step("dns", "DNS", False, f"השם {host} כבר בשימוש ({', '.join(r['type'] + ' ' + str(r['content']) for r in rows)}). "
                 "בחרו שם אחר, או סמנו «להחליף את הרשומה הקיימת»")
            return out
        else:
            state["dns_replaced"] = [{"type": r["type"], "content": r["content"], "proxied": r["proxied"]} for r in rows] or state.get("dns_replaced") or []
            for r in rows:
                await cf.call("DELETE", f"/zones/{zone}/dns_records/{r['id']}")
            rec = await cf.call("POST", f"/zones/{zone}/dns_records", json={"type": "CNAME", "name": host, "content": target, "proxied": True,
                                                                               "comment": "CloudApps portal — remote access wizard"})
            state["dns_id"] = rec["id"]
            step("dns", "DNS", True, f"{host} → Tunnel" + (" (הרשומה הקודמת הוחלפה)" if rows else ""))
    except CFError as e:
        step("dns", "DNS", False, str(e))
        return out
    include = [{"email": {"email": e}} for e in opts.get("emails") or []] + [{"email_domain": {"domain": d}} for d in opts.get("domains") or []]
    if not include:
        step("access", "Access — מי נכנס", False, "לא נבחר אף משתמש או דומיין")
        return out
    idps = [i for i in opts.get("idps") or [] if i]
    try:
        pid = await _policy(cf, acc, POLICY_ALLOW, "allow", include)
        app = await _app(cf, acc, host, "CloudApps portal", pid, {"name": POLICY_ALLOW, "decision": "allow", "include": include},
                         {"session_duration": "24h", "allowed_idps": idps, "auto_redirect_to_identity": len(idps) == 1,
                          "http_only_cookie_attribute": True, "same_site_cookie_attribute": "lax"})
        state.update(app_id=app["id"], policy_id=pid, idps=idps)
        out["aud"] = app.get("aud")
        step("access", "Access — מי נכנס", True, f"{len(include)} כללים · {'שיטת כניסה: ' + str(len(idps)) if idps else 'כל שיטות הכניסה'}")
    except CFError as e:
        step("access", "Access — מי נכנס", False, str(e))
        return out
    try:
        state["editor_bypass_id"] = (await editor_path(cf, acc, host))["id"]
        state["bypass_policy_id"] = state.get("bypass_policy_id") or await _policy(cf, acc, POLICY_BYPASS, "bypass", [{"everyone": {}}])
        step("editor", EDITOR_LABEL, True, f"{host}{EDITOR_PATH} — בלי כניסה")
    except CFError as e:
        step("editor", EDITOR_LABEL, False, str(e))
        return out
    bypass_ids = {}
    if opts["mode"] == "cloudflare_only":
        try:
            bp = await _policy(cf, acc, POLICY_BYPASS, "bypass", [{"everyone": {}}])
            for path in MACHINE_PATHS:
                a = await _app(cf, acc, f"{host}{path.rstrip('/')}", f"CloudApps systems {path.rstrip('/')}", bp,
                               {"name": POLICY_BYPASS, "decision": "bypass", "include": [{"everyone": {}}]}, {})
                bypass_ids[path] = a["id"]
            state.update(bypass_ids=bypass_ids, bypass_policy_id=bp)
            step("bypass", "נתיבים למערכות (בלי כניסה)", True, " · ".join(MACHINE_LABEL[p] for p in MACHINE_PATHS))
        except CFError as e:
            step("bypass", "נתיבים למערכות (בלי כניסה)", False, str(e))
            return out
    try:
        bm = await cf.call("GET", f"/zones/{zone}/bot_management")
        if (bm or {}).get("fight_mode") and opts["mode"] == "cloudflare_only":
            step("bots", "Bot Fight Mode", False, "פעיל בדומיין — הוא עלול לחסום את Meta / FortiGate / סקריפטי AD. "
                 "Cloudflare ← הדומיין ← Security ← Bots ← לכבות «Bot Fight Mode»")
        else:
            step("bots", "Bot Fight Mode", True, "כבוי" if not (bm or {}).get("fight_mode") else "פעיל (לא משפיע במסלול ההיברידי)")
    except CFError:
        step("bots", "Bot Fight Mode", True, "לא נבדק (אין הרשאה לקריאה) — אם המערכות נחסמות: Security ← Bots")
    try:
        out["token"] = await cf.call("GET", f"/accounts/{acc}/cfd_tunnel/{state['tunnel_id']}/token")
    except CFError as e:
        step("connector", "טוקן להתקנה בשרת", False, str(e))
    return out


async def editor_path(cf: CF, acc: str, host: str) -> dict:
    """The Access application «<host>/drawio» with the bypass policy (created / updated) — see EDITOR_PATH."""
    bp = await _policy(cf, acc, POLICY_BYPASS, "bypass", [{"everyone": {}}])
    return await _app(cf, acc, f"{host}{EDITOR_PATH}", f"CloudApps diagram editor {EDITOR_PATH}", bp,
                      {"name": POLICY_BYPASS, "decision": "bypass", "include": [{"everyone": {}}]}, {})


async def tunnel_status(cf: CF, acc: str, tunnel_id: str) -> dict:
    t = await cf.call("GET", f"/accounts/{acc}/cfd_tunnel/{tunnel_id}")
    conns = t.get("connections") or []
    return {"status": t.get("status"), "connections": len(conns), "colos": sorted({c.get("colo_name") for c in conns if c.get("colo_name")})}


async def connector_token(cf: CF, acc: str, tunnel_id: str) -> str:
    return await cf.call("GET", f"/accounts/{acc}/cfd_tunnel/{tunnel_id}/token")


async def remove(cf: CF, state: dict) -> list[dict]:
    """Deletes what the wizard made (the saved ids only); restores nothing else."""
    acc, out = state.get("account_id"), []
    jobs = [("bypass " + p, f"/accounts/{acc}/access/apps/{i}") for p, i in (state.get("bypass_ids") or {}).items()]
    if state.get("editor_bypass_id"):
        jobs.append(("bypass " + EDITOR_PATH, f"/accounts/{acc}/access/apps/{state['editor_bypass_id']}"))
    if state.get("app_id"):
        jobs.append(("Access", f"/accounts/{acc}/access/apps/{state['app_id']}"))
    for pid, label in ((state.get("policy_id"), "policy"), (state.get("bypass_policy_id"), "bypass policy")):
        if pid:
            jobs.append((label, f"/accounts/{acc}/access/policies/{pid}"))
    if state.get("dns_id") and state.get("zone_id"):
        jobs.append(("DNS", f"/zones/{state['zone_id']}/dns_records/{state['dns_id']}"))
    if state.get("tunnel_id"):
        jobs.append(("Tunnel", f"/accounts/{acc}/cfd_tunnel/{state['tunnel_id']}"))
    for label, path in jobs:
        try:
            await cf.call("DELETE", path, params={"cascade": "true"} if "cfd_tunnel" in path else None)
            out.append({"label": label, "ok": True})
        except CFError as e:
            out.append({"label": label, "ok": False, "message": str(e)})
    for r in state.get("dns_replaced") or []:      # the records the wizard replaced come back
        try:
            await cf.call("POST", f"/zones/{state['zone_id']}/dns_records", json={"type": r["type"], "name": state["host"], "content": r["content"],
                                                                                   "proxied": bool(r.get("proxied"))})
            out.append({"label": f"DNS {r['type']} {r['content']} (שוחזר)", "ok": True})
        except CFError as e:
            out.append({"label": f"DNS {r['type']} {r['content']}", "ok": False, "message": str(e)})
    return out


# ---------- the check from outside ----------

async def probe(host: str, team_domain: str, mode: str, client: Optional[httpx.AsyncClient] = None) -> list[dict]:
    """Requests to https://<host> from this server, like a browser / Meta / a FortiGate would send them: the portal page
    must be behind Access; in «only Cloudflare» every system path must reach the PORTAL (its JSON answer), not Access."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=15, follow_redirects=False)
    out = []
    try:
        try:
            r = await c.get(f"https://{host}/")
            loc = r.headers.get("location", "")
            if r.status_code in (301, 302, 303) and ("cloudflareaccess.com" in loc or "/cdn-cgi/access" in loc):
                out.append({"label": "הפורטל מוגן בכניסת Cloudflare", "ok": True, "message": f"{r.status_code} → {loc.split('?')[0]}"})
            elif r.status_code in (502, 530, 1033):
                out.append({"label": "הפורטל מוגן בכניסת Cloudflare", "ok": False, "message": f"{r.status_code}: Cloudflare לא מגיע לשרת — cloudflared לא מחובר?"})
            else:
                out.append({"label": "הפורטל מוגן בכניסת Cloudflare", "ok": False, "message": f"{r.status_code} בלי הפניה לכניסה — Access לא חל על הכתובת"})
        except httpx.HTTPError as e:
            out.append({"label": "הפורטל מוגן בכניסת Cloudflare", "ok": False, "message": f"אין תשובה מ-{host}: {type(e).__name__} (DNS עוד לא התעדכן?)"})
        try:                # the diagram editor's files must come without the login (EDITOR_PATH)
            r = await c.get(f"https://{host}{EDITOR_PATH}/index.html")
            if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
                out.append({"label": EDITOR_LABEL, "ok": True, "message": "נטען בלי כניסה — העורך יעבוד גם דרך Cloudflare"})
            elif r.status_code in (301, 302, 303):
                out.append({"label": EDITOR_LABEL, "ok": False,
                            "message": "Cloudflare מפנה לכניסה — עורך הדיאגרמות ייפתח לבן. «תיקון עורך הדיאגרמות» ב«גישה מרחוק»"})
            else:
                out.append({"label": EDITOR_LABEL, "ok": False, "message": f"תשובה לא צפויה {r.status_code}"})
        except httpx.HTTPError as e:
            out.append({"label": EDITOR_LABEL, "ok": False, "message": type(e).__name__})
        if mode != "cloudflare_only":
            return out
        tests = [("/api/whatsapp/webhook/", "GET", "/api/whatsapp/webhook/wizard-check"),
                 ("/api/wa-relay/webhook/", "GET", "/api/wa-relay/webhook/wizard-check"),
                 ("/api/integrations/fortigate/push", "POST", "/api/integrations/fortigate/push/status"),
                 ("/api/integrations/ad/sync", "POST", "/api/integrations/ad/sync")]
        for key, method, path in tests:
            label = MACHINE_LABEL[key]
            try:
                r = await c.request(method, f"https://{host}{path}", content=b"cloudapps-token: wizard-check" if method == "POST" else None)
                ctype = r.headers.get("content-type", "")
                ours = "application/json" in ctype or "text/plain" in ctype
                if r.status_code in (301, 302, 303):
                    out.append({"label": label, "ok": False, "message": "Cloudflare מפנה לכניסה — הנתיב לא פטור (Bypass)"})
                elif r.status_code == 403 and "text/html" in ctype:
                    out.append({"label": label, "ok": False, "message": "Cloudflare חוסם (403 HTML) — Bot Fight Mode / WAF"})
                elif r.status_code in (502, 530):
                    out.append({"label": label, "ok": False, "message": f"{r.status_code}: Cloudflare לא מגיע לשרת"})
                elif ours and r.status_code in (400, 401, 403, 404, 405, 422, 429):
                    out.append({"label": label, "ok": True, "message": f"הפורטל ענה ({r.status_code}) — הדרך פתוחה, הטוקן נבדק בפורטל"})
                else:
                    out.append({"label": label, "ok": False, "message": f"תשובה לא צפויה {r.status_code} ({ctype or 'בלי סוג'})"})
            except httpx.HTTPError as e:
                out.append({"label": label, "ok": False, "message": f"{type(e).__name__}"})
    finally:
        if own:
            await c.aclose()
    return out
