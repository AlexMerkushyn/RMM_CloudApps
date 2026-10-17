"""
Shared helpers of the domain intelligence engine: address normalization, the async DNS resolver,
findings and small utilities. Every network call in the engine is async with a timeout, so a scan
never blocks the API event loop (the old checker did, docs/DOMAIN_EVALUATION.md M4).
"""
import asyncio
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import dns.asyncresolver
import dns.exception
import dns.name
import dns.rdatatype
import dns.resolver
import tldextract

# Offline Public Suffix List snapshot bundled with tldextract (no download at runtime)
_extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")
USER_AGENT = "Mozilla/5.0 (compatible; CloudAppsDomainMonitor/2.2)"


class InvalidDomain(ValueError):
    pass


def normalize_domain(value: str) -> str:
    """'HTTPS://WWW.Example.co.il/path?x' -> 'www.example.co.il' (IDN -> punycode). Raises InvalidDomain."""
    v = (value or "").strip().lower()
    v = re.sub(r"^[a-z][a-z0-9+.-]*://", "", v)
    v = v.split("/")[0].split("?")[0].split("#")[0]
    v = v.split("@")[-1]
    if v.count(":") == 1:
        v = v.split(":")[0]
    v = v.strip(".")
    try:
        v = v.encode("idna").decode("ascii")
    except UnicodeError:
        raise InvalidDomain(f"כתובת לא תקינה: {value}")
    if not HOSTNAME_RE.match(v) or v.replace(".", "").isdigit():
        raise InvalidDomain(f"כתובת לא תקינה: {value}")
    return v


def registrable_domain(host: str) -> str:
    """'mail.kdel.co.il' -> 'kdel.co.il' (Public Suffix List); unknown suffix -> host itself."""
    parts = _extract(host)
    top = getattr(parts, "top_domain_under_public_suffix", None) or parts.registered_domain
    return top or host


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


# --- findings ------------------------------------------------------------------------------------

SEVERITY_ORDER = {"ok": 0, "info": 1, "warn": 2, "fail": 3}


@dataclass
class Finding:
    id: str                 # stable key, e.g. "mail.spf.missing"
    severity: str           # ok | info | warn | fail
    section: str            # overview | registration | dns | mail | web | nameservers | security
    title: str              # Hebrew, one line
    detail: str = ""        # Hebrew or technical detail
    advice: str = ""        # Hebrew recommendation

    def as_dict(self) -> dict:
        return {"id": self.id, "severity": self.severity, "section": self.section,
                "title": self.title, "detail": self.detail, "advice": self.advice}


@dataclass
class Findings:
    items: list[Finding] = field(default_factory=list)

    def add(self, id: str, severity: str, section: str, title: str, detail: str = "", advice: str = ""):
        self.items.append(Finding(id, severity, section, title, detail, advice))


# --- DNS -----------------------------------------------------------------------------------------

def make_resolver(timeout: float = 3.0, lifetime: float = 6.0, nameservers: list[str] | None = None):
    r = dns.asyncresolver.Resolver()
    r.timeout = timeout
    r.lifetime = lifetime
    if nameservers:
        r.nameservers = nameservers
    return r


@dataclass
class DnsAnswer:
    values: list[str]
    ttl: int | None = None
    cname_chain: list[str] = field(default_factory=list)
    error: str | None = None   # NXDOMAIN | NOANSWER | TIMEOUT | SERVFAIL | ERROR

    @property
    def ok(self) -> bool:
        return self.error is None


def _text(rdata, rtype: str) -> str:
    if rtype == "TXT":
        return b"".join(rdata.strings).decode("utf-8", "replace")
    if rtype in ("CNAME", "NS", "PTR"):
        return rdata.target.to_text().rstrip(".").lower()
    if rtype == "MX":
        return f"{rdata.preference} {rdata.exchange.to_text().rstrip('.').lower()}"
    if rtype == "SRV":
        return f"{rdata.priority} {rdata.weight} {rdata.port} {rdata.target.to_text().rstrip('.').lower()}"
    return rdata.to_text()


async def resolve(resolver, name: str, rtype: str) -> DnsAnswer:
    """One query; a timeout / SERVFAIL is asked once more — a lost packet must not look like a missing record
    (it made DMARC / SPF «disappear» and come back between scans)."""
    ans = await _resolve_once(resolver, name, rtype)
    if ans.error in ("TIMEOUT", "SERVFAIL", "ERROR"):
        again = await _resolve_once(resolver, name, rtype)
        if again.values or again.error in (None, "NXDOMAIN", "NOANSWER"):
            return again
    return ans


async def _resolve_once(resolver, name: str, rtype: str) -> DnsAnswer:
    try:
        ans = await resolver.resolve(name, rtype, raise_on_no_answer=False)
    except dns.resolver.NXDOMAIN as e:
        # a CNAME whose target does not exist answers NXDOMAIN — keep the chain (a dangling CNAME, 2026-10-17;
        # before, it was lost and only a target without an address — a normal DKIM / ACME record — was flagged)
        chain = []
        try:
            for resp in (e.responses() or {}).values():
                for rrset in resp.answer:
                    if rrset.rdtype == dns.rdatatype.CNAME:
                        chain.extend(r.target.to_text().rstrip(".").lower() for r in rrset)
        except Exception:
            chain = []
        return DnsAnswer([], cname_chain=list(dict.fromkeys(chain)), error="NXDOMAIN")
    except dns.resolver.NoNameservers:
        return DnsAnswer([], error="SERVFAIL")
    except (dns.exception.Timeout, dns.resolver.LifetimeTimeout):
        return DnsAnswer([], error="TIMEOUT")
    except Exception:
        return DnsAnswer([], error="ERROR")
    chain = []
    for rrset in ans.response.answer:
        if rrset.rdtype == dns.rdatatype.CNAME:
            chain.extend(r.target.to_text().rstrip(".").lower() for r in rrset)
    if ans.rrset is None:
        return DnsAnswer([], cname_chain=chain, error="NOANSWER")
    return DnsAnswer([_text(r, rtype) for r in ans.rrset], ttl=ans.rrset.ttl, cname_chain=chain)


def reverse_name(ip: str) -> str:
    import dns.reversename
    return dns.reversename.from_address(ip).to_text()


async def gather_limited(coros, limit: int = 20):
    """asyncio.gather with a concurrency limit; exceptions are returned, not raised."""
    sem = asyncio.Semaphore(limit)

    async def run(c):
        async with sem:
            return await c
    return await asyncio.gather(*(run(c) for c in coros), return_exceptions=True)


def short_error(exc: BaseException) -> str:
    text = str(exc) or type(exc).__name__
    return text[:300]
