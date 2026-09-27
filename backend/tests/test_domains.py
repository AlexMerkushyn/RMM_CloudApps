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
           "hosts": [{"name": "old.example.co.il", "a": [], "aaaa": [], "cname": ["gone.azurewebsites.net"]}]}
    ns = {**_report()["nameservers"]}
    ns["servers"] = [dict(s, recursion=True) for s in ns["servers"]]
    ips = {"5.5.5.5": {"risky_ports": ["3389 (RDP)"], "internetdb": {"vulns": ["CVE-2020-0001"]}}}
    f = _by_id(_report(dns=dns, nameservers=ns, ips=ips))
    assert f["dns.axfr_open"].severity == "fail"
    assert f["dns.dangling_cname"].severity == "fail"       # takeover-prone target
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
