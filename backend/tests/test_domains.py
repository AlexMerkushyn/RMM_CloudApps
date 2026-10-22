"""
Domain monitoring: address normalization, WHOIS/RDAP parsers, SPF, findings, change diff,
notification rules (no network), and the API (permissions, normalization, integrations) against the
configured database with temporary users rbactest_dm* and domains *.rbactest-dm.example.
"""
import asyncio
import io
from datetime import datetime, timedelta

import openpyxl
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.domain import Domain
from app.models.domain_scan import DomainIntegration
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import domain_service as svc
from app.services.domain_email_service import render_template
from app.services.domain_intel import mail as mail_mod
from app.services.domain_intel.common import DnsAnswer, InvalidDomain, normalize_domain, registrable_domain
from app.services.domain_intel.diff import diff_reports, notify_keys
from app.services.domain_intel.findings import build_findings
from app.services.domain_intel.registration import parse_date, parse_generic_whois, parse_il_whois, parse_rdap
from app.utils.excel_utils import parse_domain_excel

# --- normalization -------------------------------------------------------------------------------


@pytest.mark.parametrize("raw,expected", [
    ("example.com", "example.com"),
    ("  HTTPS://WWW.Example.CO.IL/path?q=1 ", "www.example.co.il"),
    ("http://user@example.org:8080/", "example.org"),
    ("example.com.", "example.com"),
    ("שלום.co.il", "xn--9dbne9b.co.il"),
])
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


@pytest.mark.parametrize("bad", ["", "localhost", "1.2.3.4", "exa mple.com", "-bad.com", "a..b.com"])
def test_normalize_domain_rejects(bad):
    with pytest.raises(InvalidDomain):
        normalize_domain(bad)


def test_registrable_domain():
    assert registrable_domain("mail.kdel.co.il") == "kdel.co.il"
    assert registrable_domain("tzh.org.il") == "tzh.org.il"
    assert registrable_domain("a.b.example.com") == "example.com"


# --- registration parsers ------------------------------------------------------------------------

IL_WHOIS = """% The data in the WHOIS database of the .il registry
query:        example.co.il

reg-name:     example
domain:       example.co.il

registrant:   Example Ltd
e-mail:       owner AT example.co.il
nserver:      ns1.example.net
nserver:      ns2.example.net
assigned:     01-02-2012
validity:     01-02-2027
DNSSEC:       unsigned
status:       Transfer Locked
changed:      domain-registrar AT isoc.org.il 20120201 (Assigned)
changed:      domain-registrar AT isoc.org.il 20250112 (Changed)

admin e-mail: admin AT example.co.il
tech e-mail:  tech AT example.co.il

registrar name: Domain The Net Technologies Ltd
registrar info: https://www.domainthenet.com
"""


def test_parse_il_whois():
    r = parse_il_whois(IL_WHOIS)
    assert r["registrant"]["name"] == "Example Ltd"
    assert r["registrant"]["email"] == "owner@example.co.il"
    assert r["registrar"] == "Domain The Net Technologies Ltd"
    assert r["expires"] == datetime(2027, 2, 1) and r["created"] == datetime(2012, 2, 1)
    assert r["nameservers"] == ["ns1.example.net", "ns2.example.net"]
    assert r["statuses"] == ["Transfer Locked"] and r["dnssec"] == "unsigned"
    assert [h["action"] for h in r["history"]] == ["Assigned", "Changed"]
    assert {c["role"] for c in r["contacts"]} == {"admin", "tech"}


def test_parse_il_whois_without_expiry():
    """'validity: N/A' crashed the old checker ('str' object has no attribute 'tzinfo', M3)."""
    r = parse_il_whois(IL_WHOIS.replace("validity:     01-02-2027", "validity:     N/A"))
    assert r["expires"] is None and r["expires_raw"] == "N/A"


def test_parse_generic_whois():
    raw = """Domain Name: EXAMPLE.COM
Registrar: Example Registrar, Inc.
Registrar IANA ID: 1234
Registry Expiry Date: 2027-02-16T19:12:51Z
Creation Date: 2001-02-16T19:12:51Z
Name Server: NS1.EXAMPLE.NET
Name Server: NS2.EXAMPLE.NET
Domain Status: clientTransferProhibited https://icann.org/epp#clientTransferProhibited
Registrant Organization: Example Org
Registrant Country: IL
DNSSEC: unsigned
"""
    r = parse_generic_whois(raw)
    assert r["registrar"] == "Example Registrar, Inc." and r["registrar_iana_id"] == "1234"
    assert r["expires"] == datetime(2027, 2, 16, 19, 12, 51)
    assert r["nameservers"] == ["ns1.example.net", "ns2.example.net"]
    assert r["statuses"] == ["clientTransferProhibited"]
    assert r["registrant"]["organization"] == "Example Org" and r["registrant"]["country"] == "IL"


def test_parse_rdap():
    data = {
        "status": ["client transfer prohibited"],
        "events": [{"eventAction": "registration", "eventDate": "2001-02-16T19:12:51Z"},
                   {"eventAction": "expiration", "eventDate": "2027-02-16T19:12:51Z"}],
        "nameservers": [{"ldhName": "JAKE.NS.CLOUDFLARE.COM"}],
        "secureDNS": {"delegationSigned": False},
        "entities": [{"roles": ["registrar"], "publicIds": [{"type": "IANA Registrar ID", "identifier": "146"}],
                      "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "GoDaddy.com, LLC"]]],
                      "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@godaddy.com"]]]}]},
                     {"roles": ["registrant"], "vcardArray": ["vcard", [["org", {}, "text", "Example Org"],
                                                                         ["adr", {"cc": "IL"}, "text", ["", "", "1 Main St", "Tel Aviv", "", "", ""]]]]}],
    }
    r = parse_rdap(data)
    assert r["registrar"] == "GoDaddy.com, LLC" and r["registrar_iana_id"] == "146"
    assert r["registrar_abuse_email"] == "abuse@godaddy.com"
    assert r["expires"] == datetime(2027, 2, 16, 19, 12, 51)
    assert r["nameservers"] == ["jake.ns.cloudflare.com"] and r["dnssec"] == "unsigned"
    assert r["registrant"]["organization"] == "Example Org" and r["registrant"]["country"] == "IL"


def test_parse_date_formats():
    assert parse_date("16-10-1996") == datetime(1996, 10, 16)
    assert parse_date("2027-02-16T19:12:51Z") == datetime(2027, 2, 16, 19, 12, 51)
    assert parse_date("N/A") is None and parse_date("") is None


# --- SPF -----------------------------------------------------------------------------------------

def test_spf_analyze(monkeypatch):
    zone = {
        "_spf.provider.test": ["v=spf1 include:a.provider.test include:b.provider.test ~all"],
        "a.provider.test": ["v=spf1 ip4:1.2.3.0/24 -all"],
        "b.provider.test": ["v=spf1 a mx -all"],
    }

    async def fake_resolve(_resolver, name, rtype):
        return DnsAnswer(zone.get(name, []), error=None if name in zone else "NXDOMAIN")
    monkeypatch.setattr(mail_mod, "resolve", fake_resolve)
    r = asyncio.run(mail_mod.spf_analyze(None, "example.test",
                                         ["v=spf1 mx include:_spf.provider.test include:missing.test -all", "other"]))
    assert r["all"] == "-all"
    # mx, include x3 (_spf, a, b), a, mx in b, include missing
    assert r["lookups"] == 7
    assert r["void_lookups"] == 1 and any("missing.test" in e for e in r["errors"])
    assert mail_mod.parse_tags("v=DMARC1; p=reject; rua=mailto:x@y.z")["p"] == "reject"


# --- findings ------------------------------------------------------------------------------------

def _report(**over):
    now = datetime.utcnow()
    base = {
        "domain": "example.co.il", "zone": "example.co.il", "is_subdomain": False, "primary_host": None,
        "registration": {"source": "whois", "registrar": "R", "expires": (now + timedelta(days=300)).isoformat(),
                         "statuses": ["Transfer Locked"], "nameservers": ["ns1.x", "ns2.x"], "registrant": {}},
        "nameservers": {"ns": ["ns1.x", "ns2.x"], "servers": [
            {"name": "ns1.x", "ip": "1.1.1.1", "responds": True, "authoritative": True, "serial": 1, "recursion": False},
            {"name": "ns2.x", "ip": "2.2.2.2", "responds": True, "authoritative": True, "serial": 1, "recursion": False}],
            "consistent_serial": True, "subnets": 2, "parent": {}, "dnssec": {}},
        "dns": {"apex": {"A": {"values": []}, "AAAA": {"values": []}, "MX": {"values": ["0 mx.example.net"]}},
                "hosts": [], "stale": [], "wildcard": [], "axfr": {"open": []}},
        "tls": [], "web": [],
        "mail": {"mx": [{"host": "mx.example.net", "preference": 0, "addresses": ["3.3.3.3"], "provider": "Microsoft 365"}],
                 "spf": {"records": ["v=spf1 -all"], "record": "v=spf1 -all", "all": "-all", "lookups": 0, "errors": []},
                 "dmarc": {"record": "v=DMARC1; p=reject; rua=mailto:a@b.c", "count": 1, "tags": {"p": "reject", "rua": "x"}},
                 "dkim": [{"selector": "selector1"}], "mta_sts": {}, "smtp": [], "blacklists": {}},
        "ips": {}, "reputation": {}, "errors": {},
    }
    base.update(over)
    return base


def _by_id(report):
    return {f.id: f for f in build_findings(report).items}


def test_findings_mail_only_domain_is_not_an_error():
    """A domain without A records (mail only) was marked as an error by the old checker (M2)."""
    f = _by_id(_report())
    assert f["dns.apex_no_address"].severity == "info"
    assert not [x for x in f.values() if x.severity == "fail"]


def test_findings_expired_certificate_and_registration():
    now = datetime.utcnow()
    tls = [{"host": "example.co.il", "status": "expired",
            "cert": {"issuer": "CA", "not_after": (now - timedelta(days=3)).isoformat(), "days_left": -3}}]
    reg = {**_report()["registration"], "expires": (now - timedelta(days=2)).isoformat()}
    f = _by_id(_report(primary_host="example.co.il", tls=tls, registration=reg))
    assert f["tls.expired"].severity == "fail"
    assert f["reg.expired"].severity == "fail"


def test_findings_spf_and_dmarc_problems():
    m = _report()["mail"]
    m = {**m, "spf": {"records": ["v=spf1 +all", "v=spf1 -all"], "record": "v=spf1 +all", "all": "+all", "lookups": 0, "errors": []},
         "dmarc": {"record": None, "count": 0, "tags": {}}}
    f = _by_id(_report(mail=m))
    assert f["mail.spf_multiple"].severity == "fail"
    assert f["mail.dmarc_missing"].severity == "warn"


def test_findings_security():
    dns = {**_report()["dns"], "axfr": {"open": ["1.1.1.1"]},
           "hosts": [{"name": "old.example.co.il", "a": [], "aaaa": [], "cname": ["gone.azurewebsites.net"], "target": "nxdomain"}]}
    ns = {**_report()["nameservers"]}
    ns["servers"] = [dict(s, recursion=True) for s in ns["servers"]]
    ips = {"5.5.5.5": {"risky_ports": ["3389 (RDP)"], "internetdb": {"vulns": ["CVE-2020-0001"]}}}
    f = _by_id(_report(dns=dns, nameservers=ns, ips=ips))
    assert f["dns.axfr_open"].severity == "fail"
    assert f["dns.dangling_cname"].severity == "fail"       # takeover-prone target

    # 2026-10-17: a target that exists without an address is not «dangling» — a DKIM / ACME name holds only TXT (the owner's
    # s761703._domainkey → dkim.smtp2go.net was flagged as critical); another name is only information. Reports from before
    # (no «target») were always this case.
    dns2 = {**_report()["dns"], "hosts": [
        {"name": "s761703._domainkey.example.co.il", "a": [], "aaaa": [], "cname": ["dkim.smtp2go.net"], "target": "noaddr"},
        {"name": "old2._domainkey.example.co.il", "a": [], "aaaa": [], "cname": ["dkim.old.net"]},
        {"name": "app.example.co.il", "a": [], "aaaa": [], "cname": ["app.vendor.net"], "target": "noaddr"}]}
    f2 = _by_id(_report(dns=dns2))
    assert "dns.dangling_cname" not in f2 and f2["dns.cname_noaddr"].severity == "info"
    assert "app.example.co.il" in f2["dns.cname_noaddr"].title
    assert f["ns.recursion"].severity == "fail"
    assert f["sec.risky_ports"].severity == "warn" and f["sec.vulns"].severity == "warn"


# --- diff / notifications -----------------------------------------------------------------------

def test_diff_reports():
    old = _report()
    old["dns"] = {**old["dns"], "records": [{"name": "example.co.il", "type": "MX", "value": "0 mx.example.net"},
                                            {"name": "www.example.co.il", "type": "CNAME", "value": "lb.host.net"},
                                            {"name": "www.example.co.il", "type": "A", "value": "9.9.9.9"}],
                  "hosts": [{"name": "www.example.co.il", "cname": ["lb.host.net"]}]}
    new = _report()
    new["nameservers"] = {**new["nameservers"], "ns": ["ns1.x", "ns3.x"]}
    new["dns"] = {**old["dns"], "records": [{"name": "example.co.il", "type": "MX", "value": "0 mx.example.net"},
                                            {"name": "www.example.co.il", "type": "CNAME", "value": "lb.host.net"},
                                            {"name": "www.example.co.il", "type": "A", "value": "8.8.8.8"}]}
    new["registration"] = {**new["registration"], "registrar": "Other"}
    changes = diff_reports(old, new)
    cats = {(c["category"], c["kind"], c["subject"]) for c in changes}
    assert ("ns", "added", "ns3.x") in cats and ("ns", "removed", "ns2.x") in cats
    assert ("registration", "changed", "רשם") in cats
    assert not [c for c in changes if c["category"] == "dns"]   # A behind a CNAME rotates: ignored
    assert notify_keys(next(c for c in changes if c["category"] == "ns")) == {"ns_change"}
    assert diff_reports(None, new) == []


def test_expiry_due():
    assert svc.expiry_due(7, [1, 2, 7]) and not svc.expiry_due(5, [1, 2, 7])
    assert svc.expiry_due(0, []) and svc.expiry_due(-7, []) and not svc.expiry_due(-3, [])
    assert not svc.expiry_due(-63, [])


def test_apply_quick_mail_only_and_invalid_cert():
    d = Domain(url="example.co.il", ssl_expiry_date=datetime(2020, 1, 1), ssl_status="valid")
    now = datetime.utcnow()
    prev = svc.apply_quick(d, {"ssl_host": None, "tls": None, "registration": None}, now)
    assert prev == "valid" and d.ssl_status == "none" and d.ssl_expiry_date is None
    assert d.last_check_status == "success" and d.error_message is None
    svc.apply_quick(d, {"ssl_host": "example.co.il", "tls": {"status": "expired", "cert": {
        "not_after": "2026-01-01T00:00:00", "issuer": "CA"}}, "registration": {"error": "no whois"}}, now)
    assert d.ssl_status == "expired" and d.ssl_expiry_date == datetime(2026, 1, 1)   # M1: date kept for an invalid cert
    assert d.last_check_status == "error" and "no whois" in d.error_message


def test_render_template_escapes():
    html = render_template(None, domain="<b>x</b>.com", expiry_type="Test", days_left=3)
    assert "&lt;b&gt;x&lt;/b&gt;.com" in html and "<b>x</b>" not in html


def test_parse_domain_excel_without_header():
    wb = openpyxl.Workbook()
    ws = wb.active
    for v in ("first.example", "https://second.example/path", None, "third.example"):
        ws.append([v])
    buf = io.BytesIO()
    wb.save(buf)
    assert sorted(parse_domain_excel(buf.getvalue())) == ["first.example", "second.example", "third.example"]


# --- API -----------------------------------------------------------------------------------------

PREFIX = "rbactest_dm"
SUFFIX = ".rbactest-dm.example"


async def _setup():
    async with AsyncSessionLocal() as db:
        writer_g = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"domains": "write"}))
        reader_g = UserGroup(name=PREFIX + "_r", permissions=normalize_permissions({"domains": "read"}))
        none_g = UserGroup(name=PREFIX + "_n", permissions=normalize_permissions({}))
        db.add_all([writer_g, reader_g, none_g])
        await db.flush()
        users = {}
        for name, g in (("w", writer_g), ("r", reader_g), ("n", none_g)):
            u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[name] = u
        await db.commit()
        return {k: security.create_user_token(u) for k, u in users.items()}


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Domain).where(Domain.url.like("%" + SUFFIX)))
        await db.execute(delete(DomainIntegration).where(DomainIntegration.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    client = app_client
    try:
        client.portal.call(_cleanup)
        tokens = client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    client.portal.call(_cleanup)


def test_domain_api_crud_and_normalization(ctx):
    client, h = ctx
    r = client.post("/api/domains", headers=h["w"], json={"urls": [
        f"HTTPS://A{SUFFIX}/x", f"a{SUFFIX}", f"b{SUFFIX}", "not a domain", ""]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(d["url"] for d in body["created"]) == [f"a{SUFFIX}", f"b{SUFFIX}"]
    assert {s["reason"] for s in body["skipped"]} == {"כבר קיים", "כתובת לא תקינה"}
    a = next(d for d in body["created"] if d["url"] == f"a{SUFFIX}")
    b = next(d for d in body["created"] if d["url"] == f"b{SUFFIX}")
    assert a["scan_status"] == "idle"

    # renaming onto an existing domain is a 400, not a 500 (M8)
    r = client.put(f"/api/domains/{a['id']}", headers=h["w"], json={"url": f"b{SUFFIX}"})
    assert r.status_code == 400
    r = client.put(f"/api/domains/{a['id']}", headers=h["w"], json={"url": f"https://c{SUFFIX}/"})
    assert r.status_code == 200 and r.json()["url"] == f"c{SUFFIX}" and r.json()["last_check_status"] == "pending"

    assert client.get(f"/api/domains/{a['id']}/report", headers=h["r"]).json() is None
    assert client.get(f"/api/domains/{a['id']}/scans", headers=h["r"]).json() == []
    assert client.get(f"/api/domains/{a['id']}/changes", headers=h["r"]).status_code == 200
    assert client.get(f"/api/domains/{a['id']}/notifications", headers=h["r"]).status_code == 200
    assert client.get("/api/domains/changes/recent", headers=h["r"]).status_code == 200

    assert client.delete(f"/api/domains/{b['id']}", headers=h["w"]).status_code == 200
    assert client.get(f"/api/domains/{b['id']}", headers=h["r"]).status_code == 404


def test_domain_api_permissions(ctx):
    client, h = ctx
    d = client.post("/api/domains", headers=h["w"], json={"urls": [f"perm{SUFFIX}"]}).json()["created"][0]
    assert client.get("/api/domains", headers=h["r"]).status_code == 200
    assert client.get("/api/domains", headers=h["n"]).status_code == 403
    for method, path in (("post", "/api/domains"), ("post", f"/api/domains/{d['id']}/check"),
                         ("post", f"/api/domains/{d['id']}/scan"), ("post", f"/api/domains/{d['id']}/notify"),
                         ("put", f"/api/domains/{d['id']}"), ("delete", f"/api/domains/{d['id']}"),
                         ("post", "/api/domains/scan-all"), ("put", "/api/domain-settings"),
                         ("post", "/api/domain-integrations")):
        kwargs = {"json": {}} if method in ("post", "put") else {}
        assert getattr(client, method)(path, headers=h["r"], **kwargs).status_code == 403, path
    assert client.get("/api/domain-settings", headers=h["r"]).status_code == 200
    assert client.get("/api/domain-integrations", headers=h["r"]).status_code == 200


def test_domain_scan_is_queued(ctx, monkeypatch):
    client, h = ctx
    from app.tasks import domain_tasks
    queued = []
    monkeypatch.setattr(domain_tasks, "queue_scan", lambda domain_id: queued.append(domain_id))
    d = client.post("/api/domains", headers=h["w"], json={"urls": [f"scan{SUFFIX}"]}).json()["created"][0]
    r = client.post(f"/api/domains/{d['id']}/scan", headers=h["w"])
    assert r.status_code == 200 and r.json()["scan_status"] == "queued" and queued == [d["id"]]
    # a second click while queued does not queue again
    client.post(f"/api/domains/{d['id']}/scan", headers=h["w"])
    assert queued == [d["id"]]


def test_domain_settings_api(ctx):
    client, h = ctx
    s = client.get("/api/domain-settings", headers=h["r"]).json()
    assert "smtp_password" not in s and "smtp_password_enc" not in s
    assert set(s["notify_types"]) >= {"domain_expiry", "ssl_expiry", "ns_change"}
    assert s["sources"]["crtsh"] in (True, False) and s["default_template"]
    r = client.put("/api/domain-settings", headers=h["w"], json={"notify_types": {"nope": True}})
    assert r.status_code == 422
    r = client.put("/api/domain-settings", headers=h["w"], json={"notify_days_before": [500]})
    assert r.status_code == 422


def test_domain_integrations_api(ctx):
    client, h = ctx
    listing = client.get("/api/domain-integrations", headers=h["r"]).json()
    assert {p["key"] for p in listing["providers"]} >= {"cloudflare", "virustotal", "securitytrails"}
    assert {k["key"] for k in listing["keyless"]} >= {"crtsh", "wordlist", "dnsbl"}

    assert client.post("/api/domain-integrations", headers=h["w"],
                       json={"provider": "nope", "name": PREFIX, "secret": "x"}).status_code == 422
    r = client.post("/api/domain-integrations", headers=h["w"],
                    json={"provider": "cloudflare", "name": PREFIX + "_cf1", "secret": "secret-token-123"})
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["has_secret"] and "secret" not in item and "secret_enc" not in item
    # Cloudflare allows several accounts
    assert client.post("/api/domain-integrations", headers=h["w"],
                       json={"provider": "cloudflare", "name": PREFIX + "_cf2", "secret": "t2"}).status_code == 201
    r = client.put(f"/api/domain-integrations/{item['id']}", headers=h["w"], json={"enabled": False, "config": {"bad": 1}})
    assert r.status_code == 422
    r = client.put(f"/api/domain-integrations/{item['id']}", headers=h["w"], json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert client.delete(f"/api/domain-integrations/{item['id']}", headers=h["w"]).status_code == 200


def test_apply_quick_unsupported_tld_and_privacy_proxy():
    now = datetime.utcnow()
    d = Domain(url="example.gr")
    svc.apply_quick(d, {"registration": {"error": "no whois", "unsupported": True}}, now)
    assert d.last_check_status == "success" and d.error_message is None
    d = Domain(url="example.com")
    svc.apply_quick(d, {"registration": {"registrar": "GoDaddy", "expires": "2027-01-01T00:00:00", "registrant_redacted": True,
                                         "registrant": {"name": "Registration Private", "organization": "Domains By Proxy, LLC"}}}, now)
    assert d.registrant_name == "מוסתר (שירות פרטיות)" and d.registrar_name == "GoDaddy"


def test_findings_nameserver_partial_outage_and_dnssec_without_ds():
    ns = {**_report()["nameservers"]}
    ns["servers"] = ns["servers"] + [{"name": "ns2.x", "ip": "9.9.9.9", "responds": False, "authoritative": False,
                                      "serial": None, "recursion": False}]
    ns["dnssec"] = {"signed": True, "ds": [], "valid": None, "dnskey": 2}
    f = _by_id(_report(nameservers=ns))
    assert "ns.dead" not in f and f["ns.dead_address"].severity == "warn"
    assert f["dnssec.no_ds"].severity == "warn" and "dnssec.invalid" not in f


def test_domain_excel_export(ctx):
    client, h = ctx
    d = client.post("/api/domains", headers=h["w"], json={"urls": [f"xls{SUFFIX}"]}).json()["created"][0]
    for path in ("/api/domains/export.xlsx", f"/api/domains/{d['id']}/export.xlsx"):
        r = client.get(path, headers=h["r"])
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        assert {"דומיינים", "ממצאים", "רשומות DNS", "MX", "תעודות SSL", "שינויים"} <= set(wb.sheetnames)
        assert wb["דומיינים"].sheet_view.rightToLeft
        urls = [row[0] for row in wb["דומיינים"].iter_rows(min_row=2, values_only=True)]
        assert f"xls{SUFFIX}" in urls
    assert client.get("/api/domains/export.xlsx", headers=h["n"]).status_code == 403


def test_build_workbook_with_report_and_formula_guard():
    from app.services.domain_export import build_workbook
    report = _report()
    report["dns"] = {**report["dns"], "records": [{"name": "example.co.il", "type": "TXT", "value": "=HYPERLINK(\"x\")", "ttl": 60, "sources": ["dns"]}],
                     "hosts": [{"name": "www.example.co.il", "a": ["1.2.3.4"], "aaaa": [], "cname": [], "sources": ["common"]}]}
    report["findings"] = [f.as_dict() for f in build_findings(report).items]
    d = Domain(url="example.co.il", health="warn", health_counts={"fail": 0, "warn": 1})
    wb = openpyxl.load_workbook(io.BytesIO(build_workbook([(d, report, datetime.utcnow())], [])))
    cell = wb["רשומות DNS"]["D2"]
    assert cell.value == '=HYPERLINK("x")' and cell.data_type == "s"
    assert wb["ממצאים"].max_row > 1 and wb["שמות DNS"]["B2"].value == "www.example.co.il"


def test_findings_hostname_mismatch_lists_covered_names():
    tls = [{"host": "example.co.il", "status": "hostname_mismatch",
            "cert": {"issuer": "CA", "subject": "mail.example.co.il", "not_after": "2027-01-01T00:00:00", "days_left": 90,
                     "sans": ["mail.example.co.il", "autodiscover.example.co.il"]}}]
    f = _by_id(_report(primary_host="example.co.il", tls=tls))["tls.hostname_mismatch"]
    assert f.severity == "fail" and "mail.example.co.il, autodiscover.example.co.il" in f.detail and "example.co.il" in f.advice


# --- the 2026-10-11 overhaul: noise, levels, fixes, companies, digest ----------------------------

def test_diff_needs_two_scans_and_ignores_cloudflare_ips():
    def rep(records, hosts):
        r = _report()
        r["dns"] = {**r["dns"], "records": [{"name": n, "type": t, "value": v} for n, t, v in records],
                    "hosts": [{"name": h, "a": ["1.2.3.4"]} for h in hosts]}
        return r
    base = [("example.co.il", "TXT", "v=spf1 -all"), ("_dmarc.example.co.il", "TXT", "v=DMARC1; p=none"), ("x.example.co.il", "A", "104.21.33.153")]
    full = rep(base, ["x.example.co.il", "y.example.co.il"])
    blink = rep(base[:1] + base[2:], ["x.example.co.il"])                    # DMARC and y «gone» for one scan
    # one scan without it: nothing yet (a lost answer is not a removal)
    assert diff_reports(full, blink, full) == []
    # back again: not «added» either (it was there two scans ago)
    assert diff_reports(blink, full, full) == []
    # two scans in a row without it: removed
    gone = diff_reports(blink, blink, full)
    assert {(c["category"], c["kind"]) for c in gone} == {("dns", "removed"), ("hosts", "removed")}
    # a Cloudflare proxy address rotating is no change
    moved = rep([*base[:2], ("x.example.co.il", "A", "172.67.168.161")], ["x.example.co.il", "y.example.co.il"])
    assert diff_reports(full, moved, full) == []
    # a really new record shows at once
    new = rep([*base, ("new.example.co.il", "A", "5.5.5.5")], ["x.example.co.il", "y.example.co.il"])
    assert [c["subject"] for c in diff_reports(full, new, full)] == ["new.example.co.il A 5.5.5.5"]


def test_levels_score_merge_and_fixes():
    from app.services.domain_intel.scanner import finish
    now = datetime.utcnow()
    cert = lambda h, st, d: {"host": h, "status": st, "cert": {"issuer": "Let's Encrypt R10", "not_after": (now + timedelta(days=d)).isoformat(), "days_left": d}}  # noqa: E731
    m = {**_report()["mail"], "dmarc": {"record": None, "count": 0, "tags": {}}, "spf": {"records": [], "record": None, "lookups": 0, "errors": []}}
    r = finish(_report(primary_host="example.co.il", mail=m,
                       tls=[cert("example.co.il", "valid", 5), cert("www.example.co.il", "valid", 5), cert("cam.example.co.il", "self_signed", 300)],
                       registration={**_report()["registration"], "expires": (now + timedelta(days=40)).isoformat()}))
    by = {}
    for f in r["findings"]:
        by.setdefault(f["id"], []).append(f)
    exp = by["tls.expiring"]
    assert len(exp) == 1 and exp[0]["hosts"] == ["example.co.il", "www.example.co.il"]        # merged: host + www
    assert exp[0]["tier"] == "action" and exp[0]["title"].startswith("example.co.il, www.example.co.il:")
    assert by["tls.self_signed"][0]["tier"] == "improve"                                      # a device name, not the site
    assert by["reg.expiring_soon"][0]["tier"] == "improve"                                    # 40 days: plan, not urgent
    assert by["mail.dmarc_missing"][0]["tier"] == "improve"
    assert r["health"] == "fail" and r["counts"]["action"] >= 1 and 0 < r["score"] < 100
    assert r["top_issue"].startswith("example.co.il, www.example.co.il")
    # ready fixes built from the scan
    assert by["mail.dmarc_missing"][0]["fix"]["name"] == "_dmarc.example.co.il" and "p=none" in by["mail.dmarc_missing"][0]["fix"]["value"]
    assert by["mail.spf_missing"][0]["fix"]["value"] == "v=spf1 include:spf.protection.outlook.com ~all"   # Microsoft 365 found in MX
    assert by["dns.no_caa"][0]["fix"]["value"] == '0 issue "letsencrypt.org"'
    assert r["summary"]["dmarc"] == "missing" and "mail.dmarc_missing" in r["summary"]["issues"]
    clean = finish(_report())
    assert clean["health"] in ("ok", "warn") and clean["score"] >= 90


def test_port25_closed_on_our_side_is_not_the_domains_problem(monkeypatch):
    r = _report(sources={"smtp": {"status": "blocked", "error": "x"}})
    f = _by_id(r)
    assert f["mail.smtp_not_checked"].severity == "info" and "mail.smtp_unreachable" not in f
    monkeypatch.setattr(mail_mod, "_port25", {"at": 0.0, "open": None})

    class Sock:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    import socket
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))
    assert mail_mod._port25_open() is False
    monkeypatch.setattr(mail_mod, "_port25", {"at": 0.0, "open": None})
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: Sock())
    assert mail_mod._port25_open() is True


def test_digest_due_hour():
    from types import SimpleNamespace as NS
    from zoneinfo import ZoneInfo
    from app.services import domain_digest as dg
    tz = ZoneInfo("Asia/Jerusalem")
    s = NS(digest_enabled=True, digest_hour=8, digest_last_at=None)
    assert not dg.due(s, datetime(2026, 10, 11, 7, 59, tzinfo=tz))
    assert dg.due(s, datetime(2026, 10, 11, 8, 5, tzinfo=tz))
    s.digest_last_at = datetime(2026, 10, 11, 5, 5)          # 08:05 Israel time, stored UTC
    assert not dg.due(s, datetime(2026, 10, 11, 20, 0, tzinfo=tz))
    assert dg.due(s, datetime(2026, 10, 12, 8, 0, tzinfo=tz))
    assert not dg.due(NS(digest_enabled=False, digest_hour=8, digest_last_at=None), datetime(2026, 10, 11, 9, 0, tzinfo=tz))


def test_overview_company_link_and_portfolio_tab(ctx):
    import uuid
    from app.models.company import Company
    from app.models.employee import Employee
    from app.services import domain_companies
    client, h = ctx
    cid = uuid.uuid4()

    async def setup():
        async with AsyncSessionLocal() as db:
            db.add(Company(id=cid, name=PREFIX + " Co", slug=f"rbdm{cid.hex[:8]}"))
            await db.flush()
            for i in range(5):
                db.add(Employee(company_id=cid, full_name=f"E{i}", email=f"e{i}@shop{SUFFIX}"))
            await db.commit()

    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Domain).where(Domain.url.like("%" + SUFFIX)))
            await db.execute(text("DELETE FROM employees WHERE company_id = :c"), {"c": cid})
            await db.execute(text("DELETE FROM companies WHERE id = :c"), {"c": cid})
            await db.commit()
    client.portal.call(setup)
    try:
        r = client.post("/api/domains", headers=h["w"], json={"urls": [f"shop{SUFFIX}"]})
        d = r.json()["created"][0]
        got = client.get(f"/api/domains/{d['id']}", headers=h["r"]).json()
        assert got["company_suggestion"]["company_id"] == str(cid) and got["company_suggestion"]["confidence"] == "high"
        assert "5 עובדים" in got["company_suggestion"]["reason"]
        ov = client.get("/api/domains/overview", headers=h["r"]).json()
        assert ov["suggestions"] >= 1 and {"action", "improve", "ok", "ssl_30", "common", "avg_score"} <= set(ov)
        assert client.put(f"/api/domains/{d['id']}/company", headers=h["r"], json={"company_id": str(cid)}).status_code == 403
        assert client.post("/api/domains/company-suggestions/accept", headers=h["w"], json={"ids": [d["id"]]}).json()["linked"] == 1   # only ids: never the real domains of this database
        got = client.get(f"/api/domains/{d['id']}", headers=h["r"]).json()
        assert got["company_id"] == str(cid) and got["company"] == PREFIX + " Co" and got["company_suggestion"] is None
        assert [x["url"] for x in client.get(f"/api/domains/by-company/{cid}", headers=h["r"]).json()] == [f"shop{SUFFIX}"]
        assert client.get(f"/api/domains/by-company/{cid}", headers=h["n"]).status_code == 403
        # a domain belongs to one company (owner 2026-10-21): another one only after cancelling (nothing changes here)
        async def other_company():
            async with AsyncSessionLocal() as db:
                return (await db.execute(text("SELECT id FROM companies WHERE id <> :c LIMIT 1"), {"c": cid})).scalar()
        oc = client.portal.call(other_company)
        if oc:
            r = client.put(f"/api/domains/{d['id']}/company", headers=h["w"], json={"company_id": str(oc)})
            assert r.status_code == 409 and "בטלו" in r.json()["detail"]
        # «not this one» hides the suggestion until a person links it
        client.put(f"/api/domains/{d['id']}/company", headers=h["w"], json={"company_id": None})
        client.put(f"/api/domains/{d['id']}/company", headers=h["w"], json={"dismiss": True})

        async def again():
            async with AsyncSessionLocal() as db:
                await domain_companies.refresh(db)
        client.portal.call(again)
        assert client.get(f"/api/domains/{d['id']}", headers=h["r"]).json()["company_suggestion"].get("dismissed") is True
        s = client.put("/api/domain-settings", headers=h["w"], json={"digest_enabled": True, "digest_hour": 9}).json()
        assert s["digest_enabled"] is True and s["digest_hour"] == 9
        assert client.put("/api/domain-settings", headers=h["w"], json={"digest_hour": 24}).status_code == 422
        client.put("/api/domain-settings", headers=h["w"], json={"digest_hour": 8})
    finally:
        client.portal.call(cleanup)


def test_backup_mx_closed_is_not_broken_mail():
    m = {**_report()["mail"], "smtp": [{"host": "inbound-smtp.eu-west-1.amazonaws.com", "error": None, "starttls": True, "tls": {"status": "valid"}},
                                       {"host": "mail.own.example", "error": "timeout"}]}
    f = _by_id(_report(mail=m))
    assert "mail.smtp_unreachable" not in f and f["mail.smtp_backup_unreachable"].severity == "warn"
    from app.services.domain_intel.scanner import finish
    tiers = {x["id"]: x["tier"] for x in finish(_report(mail=m))["findings"]}
    assert tiers["mail.smtp_backup_unreachable"] == "improve"
    dead = {**m, "smtp": [{"host": "mail.own.example", "error": "timeout"}]}
    tiers = {x["id"]: x["tier"] for x in finish(_report(mail=dead))["findings"]}
    assert tiers["mail.smtp_unreachable"] == "action"           # no MX answers: incoming mail may not arrive


def test_overrides_mutes_digest_and_home_domains(ctx):
    """Owner 2026-10-17: «מקובל» / «שינוי רמה» / «לא לשלוח במייל» on a finding (bound to its text — a changed finding alerts
    again), «ביטול התראה» in the e-mails (expiry until a renewal, a record's changes), and every domain of a company on
    «דף הבית»."""
    import uuid
    from app.models.company import Company
    from app.models.domain_scan import DomainChange, DomainScan
    from app.services import domain_digest, domain_overrides as ov
    from app.services.domain_intel.scanner import finish
    client, h = ctx
    cid = uuid.uuid4()
    dns = {**_report()["dns"], "hosts": [{"name": "old" + SUFFIX, "a": [], "aaaa": [], "cname": ["gone.azurewebsites.net"], "target": "nxdomain"}]}
    report = finish(_report(domain="ovr" + SUFFIX, zone="ovr" + SUFFIX, dns=dns))
    d = client.post("/api/domains", headers=h["w"], json={"urls": [f"ovr{SUFFIX}"]}).json()["created"][0]
    exp = datetime.utcnow() + timedelta(days=3)

    async def setup():
        async with AsyncSessionLocal() as db:
            db.add(Company(id=cid, name=PREFIX + " Ovr", slug=f"rbov{cid.hex[:8]}"))
            dom = await db.get(Domain, uuid.UUID(d["id"]))
            dom.company_id, dom.ssl_expiry_date = cid, exp
            dom.health, dom.score, dom.top_issue, dom.summary = report["health"], report["score"], report["top_issue"], report["summary"]
            db.add(DomainScan(domain_id=dom.id, started_at=datetime.utcnow(), finished_at=datetime.utcnow(), trigger="manual",
                              health=report["health"], counts=report["counts"], result=report))
            db.add(DomainChange(domain_id=dom.id, detected_at=datetime.utcnow(), category="mx", kind="changed", subject="MX ovr" + SUFFIX,
                                old_value="a", new_value="b", severity="info"))
            await db.commit()

    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Domain).where(Domain.url.like("%" + SUFFIX)))
            await db.execute(text("DELETE FROM companies WHERE id = :c"), {"c": cid})
            await db.commit()

    async def digest():
        async with AsyncSessionLocal() as db:
            s = await svc.get_settings(db, create=True)
            out = await domain_digest.build(db, s, datetime.utcnow() - timedelta(days=1), "https://portal.test")
            return out[1] if out else ""
    client.portal.call(setup)
    try:
        rep = client.get(f"/api/domains/{d['id']}/report", headers=h["r"]).json()
        dang = next(f for f in rep["result"]["findings"] if f["id"] == "dns.dangling_cname")
        assert dang["tier"] == "action" and dang["fp"] and client.get(f"/api/domains/{d['id']}", headers=h["r"]).json()["health"] == "fail"
        body = client.portal.call(digest)
        assert f"/domains/{d['id']}?finding={dang['fp']}" in body and f"/domains/{d['id']}?mute=ssl_expiry" in body     # «ביטול התראה»
        key = ov.change_key("mx", "MX ovr" + SUFFIX)
        assert "mute=" + key.replace(":", "%3A") in body

        url = f"/api/domains/{d['id']}/findings/{dang['fp']}"
        assert client.put(url, headers=h["r"], json={"mode": "accepted"}).status_code == 403
        assert client.put(f"/api/domains/{d['id']}/findings/nope", headers=h["w"], json={"mode": "accepted"}).status_code == 404
        # «לא לשלוח במייל»: stays «דורש טיפול», only the e-mail leaves it out
        got = client.put(url, headers=h["w"], json={"mode": "mute"}).json()
        assert got["health"] == "fail" and got["summary"]["mail_action"] == [] and f"finding={dang['fp']}" not in client.portal.call(digest)
        # «שינוי רמה» → information: not counted
        got = client.put(url, headers=h["w"], json={"mode": "level", "level": "info"}).json()
        assert got["health"] != "fail" and got["score"] == 100
        # «מקובל» with a note; the report shows it apart, the score is whole
        got = client.put(url, headers=h["w"], json={"mode": "accepted", "note": "מכוון", "until": "2099-01-01"}).json()
        assert got["score"] == 100 and got["finding_overrides"][dang["fp"]]["note"] == "מכוון"
        f = next(x for x in client.get(f"/api/domains/{d['id']}/report", headers=h["r"]).json()["result"]["findings"] if x["fp"] == dang["fp"])
        assert f["tier"] == "accepted" and f["override"]["by"] == PREFIX + "_w"
        # an expired «until» counts no more; another target = another finding (alerts again)
        got = client.put(url, headers=h["w"], json={"mode": "accepted", "until": "2001-01-01"}).json()
        assert got["health"] == "fail"
        client.put(url, headers=h["w"], json={"mode": "accepted"})
        dns2 = {**dns, "hosts": [{**dns["hosts"][0], "cname": ["other.azurewebsites.net"]}]}
        again = finish(_report(domain="ovr" + SUFFIX, zone="ovr" + SUFFIX, dns=dns2),
                       client.get(f"/api/domains/{d['id']}", headers=h["r"]).json()["finding_overrides"])
        assert again["health"] == "fail"
        got = client.put(url, headers=h["w"], json={"mode": "none"}).json()
        assert got["health"] == "fail" and not got["finding_overrides"]

        # «ביטול התראה» on the expiry: until a renewal; on a record's changes
        assert client.put(f"/api/domains/{d['id']}/mail-mutes", headers=h["w"], json={"key": "bad"}).status_code == 422
        got = client.put(f"/api/domains/{d['id']}/mail-mutes", headers=h["w"], json={"key": "ssl_expiry"}).json()
        assert got["mail_mutes"]["ssl_expiry"]["date"] == exp.date().isoformat()
        got = client.put(f"/api/domains/{d['id']}/mail-mutes", headers=h["w"], json={"key": key}).json()
        assert got["mail_mutes"][key]["subject"] == "MX ovr" + SUFFIX
        body = client.portal.call(digest)
        assert f"/domains/{d['id']}?mute=ssl_expiry" not in body and "mute=" + key.replace(":", "%3A") not in body

        async def renew():
            async with AsyncSessionLocal() as db:
                dom = await db.get(Domain, uuid.UUID(d["id"]))
                was = ov.expiry_muted(dom, "ssl_expiry")
                dom.ssl_expiry_date = exp + timedelta(days=90)
                return was, ov.expiry_muted(dom, "ssl_expiry")
        assert client.portal.call(renew) == (True, False)

        # «דף הבית»: the company's domains, with the expiry marks — only with a domains permission
        async def home_user(perms):
            async with AsyncSessionLocal() as db:
                g = UserGroup(name=f"{PREFIX}_home{len(perms)}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_home{len(perms)}", email=f"{PREFIX}_home{len(perms)}@example.com",
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.commit()
                return {"Authorization": f"Bearer {security.create_user_token(u)}"}
        both = client.portal.call(home_user, {"portfolio.home": "read", "portfolio.domains": "read"})
        only = client.portal.call(home_user, {"portfolio.home": "read"})
        page = client.get(f"/api/portfolio-home/{cid}", headers=both).json()
        assert [x["url"] for x in page["domains"]] == [f"ovr{SUFFIX}"] and page["domains"][0]["ssl_expiry"] == exp.date().isoformat()
        assert page["domains"][0]["muted"] == ["ssl_expiry"] and page["domains_page"] == "portfolio"
        assert "domains" not in client.get(f"/api/portfolio-home/{cid}", headers=only).json()
    finally:
        client.portal.call(cleanup)


def test_home_page_domains_join_the_monitoring(ctx, app_client):
    """The domains of the companies' «בית» pages join «מעקב דומיינים» by themselves (owner 2026-10-22): domain fields and
    the web site, as registrable domains; never a name without a public suffix or one of auto_exclude (defaults
    onmicrosoft.com, .localhost, .inc, .local); linked to the company that lists it (two companies → nobody); the bell
    says so; a deleted one joins the exclusions and does not come back; off = nothing."""
    from app.models.company import Company
    from app.models.domain_settings import DEFAULT_AUTO_EXCLUDE
    from app.services import home_domains
    client, h = ctx
    assert home_domains.excluded("x.onmicrosoft.com", DEFAULT_AUTO_EXCLUDE) and home_domains.excluded("corp.local", DEFAULT_AUTO_EXCLUDE)
    assert not home_domains.excluded("example.co.il", DEFAULT_AUTO_EXCLUDE) and home_domains.excluded("a.b.example", [".example"])
    page = lambda *fields: {"version": 2, "sections": [{"id": "s", "kind": "fields", "title": "x", "fields": [
        {"id": f"f{i}", "label": label, "type": t, "value": v} for i, (label, t, v) in enumerate(fields)]}]}
    a = page(("דומיינים", "text", "rbactest-dm-alpha.co.il, mail.rbactest-dm-alpha.co.il; rbactest-dm.onmicrosoft.com"),
             ("דומיין AD", "text", "corp.local"), ("אתר", "url", "https://www.rbactest-dm-site.com/he"),
             ("Primary domain", "text", "rbactest-dm-shared.com"), ("הערות", "text", "rbactest-dm-notes.com"))
    # corp.local has no public suffix (never); onmicrosoft.com is found here and left out by the exclusions when adding
    assert [d for d, _ in home_domains.page_domains(a)] == ["rbactest-dm-alpha.co.il", "onmicrosoft.com", "rbactest-dm-site.com", "rbactest-dm-shared.com"]
    b = page(("דומיין", "text", "rbactest-dm-shared.com"))

    async def go():
        async with AsyncSessionLocal() as db:
            st = await svc.get_settings(db, create=True)
            keep = (st.auto_add, list(st.auto_exclude or []))
            c1 = Company(name=PREFIX + " בית א", slug=PREFIX + "-home-a", portfolio_data=a)
            c2 = Company(name=PREFIX + " בית ב", slug=PREFIX + "-home-b", portfolio_data=b)
            db.add_all([c1, c2])
            await db.commit()
            ids = [c1.id, c2.id]
            try:
                st.auto_add = False
                await db.commit()
                off = await home_domains.run(db, scan=False, only=ids)
                st = await svc.get_settings(db)
                st.auto_add, st.auto_exclude = True, list(DEFAULT_AUTO_EXCLUDE)
                await db.commit()
                first = await home_domains.run(db, scan=False, only=ids)
                rows = {d.url: d for d in (await db.execute(select(Domain).where(Domain.url.like("rbactest-dm-%")))).scalars()}
                bell = await home_domains.notice(db)
                again = await home_domains.run(db, scan=False, only=ids)
                return off, first, {u: (d.company_id, d.auto_added) for u, d in rows.items()}, bell, again, c1.id
            finally:
                st = await svc.get_settings(db)
                st.auto_add, st.auto_exclude = keep[0], keep[1]
                await db.commit()

    from sqlalchemy import select
    off, first, rows, bell, again, c1 = app_client.portal.call(go)
    assert off == {"added": [], "off": True}
    assert sorted(x["url"] for x in first["added"]) == ["rbactest-dm-alpha.co.il", "rbactest-dm-shared.com", "rbactest-dm-site.com"]
    assert rows["rbactest-dm-alpha.co.il"][0] == c1 and rows["rbactest-dm-alpha.co.il"][1]["field"] == "דומיינים"
    assert rows["rbactest-dm-shared.com"][0] is None                      # two pages list it — a person decides
    assert bell and bell["kind"] == "domains" and bell["link"] == "/domains" and "נוספו" in bell["title"] or "נוסף" in bell["title"]
    assert again["added"] == []
    # the bell of a domains reader
    items = client.get("/api/notifications", headers=h["r"]).json()
    assert any(i["kind"] == "domains" for i in (items.get("items", items) if isinstance(items, dict) else items))
    # deleted by a person → excluded, not added again
    did = client.get("/api/domains", headers=h["r"]).json()
    alpha = next(d["id"] for d in did if d["url"] == "rbactest-dm-alpha.co.il")
    keep_ex = client.get("/api/domain-settings", headers=h["r"]).json()["auto_exclude"]
    assert client.delete(f"/api/domains/{alpha}", headers=h["w"]).status_code == 200
    s = client.get("/api/domain-settings", headers=h["r"]).json()
    assert "rbactest-dm-alpha.co.il" in s["auto_exclude"] and s["auto_add"] is True

    async def rerun():
        async with AsyncSessionLocal() as db:
            ids = [c.id for c in (await db.execute(select(Company).where(Company.slug.like(PREFIX + "-home-%")))).scalars()]
            return await home_domains.run(db, scan=False, only=ids)
    assert app_client.portal.call(rerun)["added"] == []
    assert client.put("/api/domain-settings", headers=h["w"], json={"auto_exclude": ["bad value!"]}).status_code == 422
    r = client.put("/api/domain-settings", headers=h["w"], json={"auto_exclude": keep_ex})
    assert r.status_code == 200 and r.json()["auto_exclude"] == keep_ex

    async def clean():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Domain).where(Domain.url.like("rbactest-dm-%")))
            await db.execute(delete(Company).where(Company.slug.like(PREFIX + "-home-%")))
            await db.commit()
    app_client.portal.call(clean)
