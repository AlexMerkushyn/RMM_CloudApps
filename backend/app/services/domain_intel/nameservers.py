"""
Name server checks: each NS answers authoritatively, same SOA serial everywhere, the parent zone
delegates to the same set, no open recursion, network diversity, DNSSEC (DS at the parent,
DNSKEY in the zone, signature validation).
"""
import asyncio

import dns.dnssec
import dns.flags
import dns.message
import dns.name
import dns.rdatatype
import dns.asyncquery

from .common import registrable_domain, resolve, short_error


async def _query(ip: str, name: str, rtype: str, rd: bool = False, dnssec: bool = False, timeout: float = 4.0):
    q = dns.message.make_query(name, rtype, want_dnssec=dnssec)
    if not rd:
        q.flags &= ~dns.flags.RD
    try:
        resp = await dns.asyncquery.udp(q, ip, timeout=timeout)
        if resp.flags & dns.flags.TC:
            resp = await dns.asyncquery.tcp(q, ip, timeout=timeout)
        return resp
    except Exception:
        return None


def _parent_zone(domain: str) -> str:
    """'kdel.co.il' -> 'co.il'; the zone that holds the delegation."""
    return domain.split(".", 1)[1] if "." in domain else domain


async def _ns_ips(resolver, names: list[str]) -> dict[str, list[str]]:
    async def one(n):
        a = await resolve(resolver, n, "A")
        aaaa = await resolve(resolver, n, "AAAA")
        return n, a.values + aaaa.values
    return dict(await asyncio.gather(*(one(n) for n in names)))


async def check_nameservers(resolver, domain: str) -> dict:
    zone = registrable_domain(domain)
    ns = await resolve(resolver, zone, "NS")
    names = sorted(ns.values)
    ns_ips = await _ns_ips(resolver, names)
    servers = []

    async def probe(name, ip):
        soa = await _query(ip, zone, "SOA")
        row = {"name": name, "ip": ip, "responds": soa is not None, "authoritative": False, "serial": None,
               "ns_set": [], "recursion": False}
        if soa is not None:
            row["authoritative"] = bool(soa.flags & dns.flags.AA)
            for rr in soa.answer:
                if rr.rdtype == dns.rdatatype.SOA:
                    row["serial"] = rr[0].serial
            nsr = await _query(ip, zone, "NS")
            if nsr is not None:
                for rr in nsr.answer:
                    if rr.rdtype == dns.rdatatype.NS:
                        row["ns_set"] = sorted(r.target.to_text().rstrip(".").lower() for r in rr)
            rec = await _query(ip, "example.com", "A", rd=True)
            row["recursion"] = bool(rec is not None and rec.flags & dns.flags.RA and rec.answer)
        return row

    probes = [probe(n, ip) for n, ips in ns_ips.items() for ip in ips if ":" not in ip][:12]
    servers = list(await asyncio.gather(*probes))

    # delegation at the parent zone
    parent = {"zone": _parent_zone(zone), "ns": [], "error": None}
    parent_ds: list[str] | None = None
    try:
        pns = await resolve(resolver, parent["zone"], "NS")
        if pns.values:
            pip = (await resolve(resolver, pns.values[0], "A")).values
            if pip:
                resp = await _query(pip[0], zone, "NS")
                if resp is not None:
                    found = set()
                    for section in (resp.authority, resp.answer):
                        for rr in section:
                            if rr.rdtype == dns.rdatatype.NS and rr.name.to_text().rstrip(".").lower() == zone:
                                found |= {r.target.to_text().rstrip(".").lower() for r in rr}
                    parent["ns"] = sorted(found)
                # DS lives in the parent zone; asked directly because some local resolvers
                # (systemd-resolved) answer DS queries with SERVFAIL
                ds_resp = await _query(pip[0], zone, "DS")
                if ds_resp is not None:
                    parent_ds = [r.to_text() for rr in ds_resp.answer if rr.rdtype == dns.rdatatype.DS for r in rr]
    except Exception as e:
        parent["error"] = short_error(e)

    # DNSSEC
    dnssec = {"ds": [], "dnskey": 0, "signed": False, "valid": None, "error": None}
    ds = await resolve(resolver, zone, "DS")
    if parent_ds is not None and not ds.values:
        ds.values = parent_ds
    dnssec["ds"] = ds.values
    auth_ip = next((s["ip"] for s in servers if s["authoritative"]), None)
    if auth_ip:
        resp = await _query(auth_ip, zone, "DNSKEY", dnssec=True, timeout=5)
        if resp is not None:
            keys = sigs = None
            for rr in resp.answer:
                if rr.rdtype == dns.rdatatype.DNSKEY:
                    keys = rr
                elif rr.rdtype == dns.rdatatype.RRSIG:
                    sigs = rr
            if keys is not None:
                dnssec["dnskey"] = len(keys)
                dnssec["signed"] = True
                name = dns.name.from_text(zone)
                try:
                    dns.dnssec.validate(keys, sigs, {name: keys})
                    sig_ok = True
                except Exception as e:
                    # dnspython needs a newer `cryptography` for signature checks: unknown, not invalid
                    sig_ok = None if "requires" in str(e) else False
                    if sig_ok is False:
                        dnssec["error"] = short_error(e)
                try:
                    ok = sig_ok is not False
                    if ds.values:
                        ok = False
                        for key in keys:
                            if key.flags & 0x0001:  # SEP / KSK
                                for alg in ("SHA256", "SHA384", "SHA1"):
                                    try:
                                        if dns.dnssec.make_ds(name, key, alg).to_text() in ds.values:
                                            ok = True
                                    except Exception:
                                        pass
                    if not ds.values:
                        dnssec["valid"] = None       # no DS at the parent: DNSSEC is not in effect
                    else:
                        dnssec["valid"] = ok
                        if not ok and not dnssec["error"]:
                            dnssec["error"] = "רשומת ה-DS אצל הרשם לא תואמת למפתח (DNSKEY) באזור"
                except Exception as e:
                    dnssec["valid"] = False
                    dnssec["error"] = short_error(e)

    serials = {s["serial"] for s in servers if s["serial"] is not None}
    subnets = {".".join(s["ip"].split(".")[:3]) for s in servers}
    return {
        "zone": zone,
        "ns": names,
        "ns_ips": ns_ips,
        "servers": servers,
        "serials": sorted(serials),
        "consistent_serial": len(serials) <= 1,
        "parent": parent,
        "subnets": len(subnets),
        "dnssec": dnssec,
        "error": ns.error,
    }
