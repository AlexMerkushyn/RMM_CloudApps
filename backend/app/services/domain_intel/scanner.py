"""
Full domain scan and the quick expiry check.

full_scan() runs every module with per-stage timeouts and returns one JSON-able report
(stored in domain_scans.result). A failing stage never fails the scan: its error goes to
report['errors'] and the rest is still returned.
"""
import asyncio
import json
import time
from datetime import date, datetime
from dataclasses import dataclass, field

import httpx

from . import integrations as ig
from .common import USER_AGENT, iso, registrable_domain, resolve, short_error, utcnow, make_resolver
from .dns_scan import scan_dns
from .findings import build_findings
from .ip_info import collect_ip_info
from .mail import check_mail
from .nameservers import check_nameservers
from .registration import lookup_registration
from .tls import check_tls
from .web import check_web

REPORT_VERSION = 1
MAX_TLS_HOSTS = 25
DNS_PROVIDERS = [
    ("cloudflare.com", "Cloudflare"), ("awsdns", "Amazon Route 53"), ("azure-dns", "Azure DNS"),
    ("domaincontrol.com", "GoDaddy"), ("googledomains.com", "Google"), ("google.com", "Google Cloud DNS"),
    ("interspace.net", "InterSpace"), ("wix", "Wix"), ("nsone.net", "NS1"), ("dnsmadeeasy", "DNS Made Easy"),
    ("ultradns", "UltraDNS"), ("digitalocean.com", "DigitalOcean"), ("hostinger", "Hostinger"),
    ("registrar-servers.com", "Namecheap"), ("dns.co.il", "Domain The Net"), ("livedns.co.il", "LiveDNS"),
    ("ns.cloudns.net", "ClouDNS"), ("hetzner", "Hetzner"), ("ovh.net", "OVH"),
]


def jsonable(value):
    """The report goes to JSONB: datetimes become ISO strings, sets and tuples lists."""
    def default(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if isinstance(o, (set, tuple)):
            return list(o)
        if isinstance(o, bytes):
            return o.decode("utf-8", "replace")
        return str(o)
    return json.loads(json.dumps(value, default=default))


@dataclass
class ScanContext:
    """Which keyless sources are on and which integrations (with decrypted secrets) are usable."""
    sources: dict = field(default_factory=dict)
    integrations: list = field(default_factory=list)   # [{id, provider, name, secret, config}]
    scheduled: bool = False                              # periodic run: skip integrations with scheduled=False

    def source_enabled(self, key: str) -> bool:
        return bool(self.sources.get(key, True))

    def accounts(self, provider: str) -> list[dict]:
        out = []
        for i in self.integrations:
            if i["provider"] != provider or not i.get("secret"):
                continue
            if self.scheduled and not (i.get("config") or {}).get("scheduled", True):
                continue
            out.append(i)
        return out


def dns_provider(ns: list[str]) -> str | None:
    for host in ns:
        for needle, name in DNS_PROVIDERS:
            if needle in host:
                return name
    return registrable_domain(ns[0]) if ns else None


async def _stage(name: str, coro, errors: dict, timeout: float):
    try:
        return await asyncio.wait_for(coro, timeout)
    except Exception as e:
        errors[name] = short_error(e) or "timeout"
        return None


async def primary_web_host(resolver, host: str) -> str | None:
    """Host whose certificate represents the domain: the host itself, else www.<host> (M2)."""
    for h in (host, f"www.{host}"):
        a = await resolve(resolver, h, "A")
        if a.values:
            return h
        aaaa = await resolve(resolver, h, "AAAA")
        if aaaa.values:
            return h
    return None


async def quick_check(host: str, with_registration: bool = True) -> dict:
    """Expiry data for the list and the notifications: primary certificate + registration."""
    resolver = make_resolver()
    out = {"ssl_host": None, "tls": None, "registration": None}
    primary = await primary_web_host(resolver, host)
    out["ssl_host"] = primary
    if primary:
        out["tls"] = await check_tls(primary)
    if with_registration:
        out["registration"] = await lookup_registration(registrable_domain(host))
    return out


async def full_scan(host: str, ctx: ScanContext) -> dict:
    t0 = time.monotonic()
    started = utcnow()
    resolver = make_resolver()
    errors: dict[str, str] = {}
    sources: dict[str, dict] = {}
    extra: dict = {}
    zone = registrable_domain(host)

    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=20) as client:
        registration, nameservers = await asyncio.gather(
            _stage("registration", lookup_registration(zone, client), errors, 60),
            _stage("nameservers", check_nameservers(resolver, host), errors, 60),
        )
        ns_ips = [ip for ips in ((nameservers or {}).get("ns_ips") or {}).values() for ip in ips if ":" not in ip]
        dns = await _stage("dns", scan_dns(host, resolver, ctx, client, sources, extra, ns_ips), errors, 150) or {
            "records": [], "hosts": [], "stale": [], "apex": {}, "srv": [], "wildcard": [], "axfr": None, "cloudflare": None}

        primary = await primary_web_host(resolver, host)
        tls_hosts = [h["name"] for h in dns["hosts"] if h.get("a") or h.get("aaaa")]
        tls_hosts = sorted(set(tls_hosts), key=lambda n: (n != host, n != f"www.{host}", n))[:MAX_TLS_HOSTS]

        async def tls_one(h):
            return await check_tls(h, versions=(h == primary))
        tls_task = _stage("tls", asyncio.gather(*(tls_one(h) for h in tls_hosts)), errors, 90)
        web_targets = [h for h in (host, f"www.{host}") if h in tls_hosts]
        web_task = _stage("web", asyncio.gather(*(check_web(h) for h in web_targets)), errors, 60)
        mail_task = _stage("mail", check_mail(host, resolver, ctx, client, dns["apex"], sources), errors, 120)
        tls_list, web_list, mail = await asyncio.gather(tls_task, web_task, mail_task)
        tls_list = [t for t in (tls_list or []) if t["status"] != "unreachable" or t["host"] in (host, f"www.{host}")]

        ips = [ip for h in dns["hosts"] for ip in h.get("a", []) + h.get("aaaa", [])]
        ips += [ip for m in (mail or {}).get("mx", []) for ip in m.get("addresses", [])]
        ip_info = await _stage("ip_info", collect_ip_info(ips, resolver, ctx, client, sources), errors, 90) or {}

        reputation = {"virustotal": extra.get("virustotal"), "safebrowsing": None}
        for acc in ctx.accounts("safebrowsing"):
            try:
                reputation["safebrowsing"] = await ig.safebrowsing_check(client, acc["secret"], web_targets or [host])
                sources["safebrowsing"] = {"status": "ok"}
            except Exception as e:
                sources["safebrowsing"] = {"status": "error", "error": short_error(e)}
            break
        for p in ig.PROVIDERS:
            if p not in sources and not ctx.accounts(p):
                sources[p] = {"status": "not_configured"}

    report = {
        "version": REPORT_VERSION,
        "domain": host,
        "zone": zone,
        "is_subdomain": zone != host,
        "started_at": iso(started),
        "finished_at": iso(utcnow()),
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "registration": registration,
        "nameservers": nameservers,
        "dns": dns,
        "primary_host": primary,
        "tls": tls_list,
        "web": web_list or [],
        "mail": mail,
        "ips": ip_info,
        "reputation": reputation,
        "history": {"securitytrails": extra.get("securitytrails"), "otx": extra.get("otx")},
        "sources": sources,
        "errors": errors,
        "dns_provider": dns_provider((nameservers or {}).get("ns") or []),
    }
    report = jsonable(report)
    return finish(report)


def finish(report: dict, overrides: dict | None = None) -> dict:
    """Findings → merged with levels, the counts, the score and the health (scoring.py)."""
    cf = (report.get("sources") or {}).get("cloudflare") or {}
    if cf.get("status") == "error" and "(403)" in (cf.get("error") or ""):      # reports before 2026-10-11: a zone without DNS:Read
        report["sources"]["cloudflare"] = {"status": "no_access", "error": "לטוקן Cloudflare אין הרשאת DNS:Read לאזור הזה"}
    from .scoring import summarize
    d = report.get("domain") or ""
    site = {d, f"www.{d}", report.get("primary_host") or d}
    s = summarize([f.as_dict() for f in build_findings(report).items], site, overrides)
    from .fixes import attach
    attach(report, s["findings"])
    report["findings"] = s["findings"]
    counts = {k: 0 for k in ("ok", "info", "warn", "fail")}
    counts["accepted"] = 0
    for f in s["findings"]:
        counts["accepted" if f["tier"] == "accepted" else f["severity"]] += 1
    counts.update(action=s["action"], improve=s["improve"])
    report["counts"] = counts
    report.update(health=s["health"], score=s["score"], top_issue=s["top_issue"])
    report["summary"] = summary(report)
    return report


def summary(r: dict) -> dict:
    """The short facts the list shows (domains.summary): mail protection, DNSSEC, HTTPS."""
    m = r.get("mail") or {}
    receives = bool(m.get("mx")) and not m.get("null_mx")
    dm = (m.get("dmarc") or {})
    spf = ((m.get("spf") or {}).get("record") or "").lower()
    ns = (r.get("nameservers") or {}).get("dnssec") or {}
    ids = {f["id"] for f in r.get("findings") or []}
    web = next((w for w in r.get("web") or [] if w.get("host") in (r.get("domain"), f"www.{r.get('domain')}")), None) or {}
    return {
        "mail": receives,
        "dmarc": (dm.get("tags") or {}).get("p", "?").lower() if dm.get("record") else "missing",
        "spf": ("strict" if spf.rstrip().endswith("-all") else "soft" if spf.rstrip().endswith("~all") else "weak") if spf else "missing",
        "dnssec": "on" if ns.get("signed") and ns.get("ds") else "partial" if ns.get("signed") else "off",
        "https_redirect": (web.get("http") or {}).get("redirects_to_https") if web else None,
        "old_tls": "tls.old_versions" in ids,
        # the ids of what needs action / improvement — the list filters by them («30 domains without DMARC»)
        "issues": sorted({f["id"] for f in r.get("findings") or [] if f.get("tier") in ("action", "improve")}),
        # what the e-mails tell as «דורש טיפול» (not muted by a person) — domain_digest.py
        "mail_action": [{"fp": f.get("fp"), "title": (f.get("title") or "")[:300]} for f in r.get("findings") or []
                        if f.get("tier") == "action" and not f.get("muted")][:10],
    }
