"""
DNS inventory of a domain: which names exist and where they point.

A zone's full list of names cannot be read from outside (servers refuse AXFR), so names are
collected from several sources and then resolved: the apex and www, a wordlist of common names,
Certificate Transparency logs (crt.sh, Cert Spotter), HackerTarget, AXFR when a server allows it,
and the optional integrations (Cloudflare gives the exact zone, SecurityTrails / VirusTotal / OTX
add passive data). Names seen by a passive source that no longer resolve are kept as "stale".
"""
import asyncio
import secrets

import dns.query
import dns.rdatatype
import dns.zone

from . import integrations as ig
from .common import gather_limited, resolve, short_error

WORDLIST = """
www mail webmail smtp pop pop3 imap mx mx1 mx2 email autodiscover autoconfig remote rdp rds rdweb rdgw rdg
gateway vpn sslvpn vpn2 fw firewall portal owa exchange ex mail2 secure admin api app apps dev test staging
stage beta demo shop store blog cdn static img images media files ftp sftp cloud drive share sharepoint
intranet extranet crm erp hr git gitlab jenkins jira confluence wiki help support helpdesk ticket tickets
status monitor grafana zabbix backup nas storage db sql cpanel whm plesk panel webdisk ns ns1 ns2 ns3 dns
dns1 dns2 m mobile login sso auth adfs sts id accounts pay billing office lyncdiscover sip meet teams video
voip pbx sbc citrix ts terminal horizon vdi proxy relay spam antispam filter mailgw securemail bounce news
newsletter lists forms docs calendar chat mdm enterpriseenrollment enterpriseregistration msoid old new www2
web web1 server srv host cp control o365 eset av update camera cam nvr dvr alarm printer scan ntp radius wifi
guest link scall files1 erp2 sap bi report reports analytics track click go
""".split()

SRV_NAMES = [
    "_autodiscover._tcp", "_sip._tls", "_sipfederationtls._tcp", "_sip._tcp", "_sip._udp", "_xmpp-server._tcp",
    "_xmpp-client._tcp", "_caldavs._tcp", "_carddavs._tcp", "_imaps._tcp", "_submission._tcp", "_ldap._tcp",
    "_kerberos._tcp", "_minecraft._tcp",
]
APEX_TYPES = ["A", "AAAA", "MX", "NS", "TXT", "SOA", "CAA"]
MAX_NAMES = 400


def _in_zone(name: str, domain: str) -> bool:
    return name == domain or name.endswith("." + domain)


class NameBook:
    """name -> set of sources that reported it."""

    def __init__(self, domain: str):
        self.domain = domain
        self.names: dict[str, set[str]] = {}
        self.wildcard_cert = False

    def add(self, name: str, source: str):
        n = (name or "").strip().lower().rstrip(".")
        if n.startswith("*."):
            self.wildcard_cert = True
            n = n[2:]
        if not n or "*" in n or " " in n or not _in_zone(n, self.domain):
            return
        if len(self.names) >= MAX_NAMES and n not in self.names:
            return
        self.names.setdefault(n, set()).add(source)


async def try_axfr(domain: str, ns_ips: list[str]) -> dict:
    """Zone transfer attempt against each authoritative server; success is a security finding."""
    def xfr(ip):
        z = dns.zone.from_xfr(dns.query.xfr(ip, domain, timeout=5, lifetime=10))
        out = []
        for name, node in z.nodes.items():
            fq = z.origin.to_text().rstrip(".") if name.to_text() == "@" else f"{name.to_text()}.{domain}"
            for rds in node.rdatasets:
                for rd in rds:
                    out.append({"name": fq.lower(), "type": dns.rdatatype.to_text(rds.rdtype), "value": rd.to_text(), "ttl": rds.ttl})
        return out

    result = {"attempted": [], "open": [], "records": []}
    for ip in ns_ips[:6]:
        try:
            records = await asyncio.wait_for(asyncio.to_thread(xfr, ip), 12)
            result["open"].append(ip)
            if not result["records"]:
                result["records"] = records[:3000]
        except Exception as e:
            result["attempted"].append({"ip": ip, "error": type(e).__name__})
    return result


async def detect_wildcard(resolver, domain: str) -> set[str]:
    probe = f"zz-{secrets.token_hex(6)}.{domain}"
    ans = await resolve(resolver, probe, "A")
    return set(ans.values) if ans.ok else set()


async def resolve_host(resolver, name: str) -> dict:
    a, aaaa = await asyncio.gather(resolve(resolver, name, "A"), resolve(resolver, name, "AAAA"))
    chain = a.cname_chain or aaaa.cname_chain
    status = "ok" if (a.values or aaaa.values or chain) else ("nxdomain" if a.error == "NXDOMAIN" else (a.error or "noanswer").lower())
    out = {"name": name, "a": a.values, "aaaa": aaaa.values, "cname": chain, "ttl": a.ttl or aaaa.ttl, "status": status}
    if chain and not (a.values or aaaa.values):
        # the CNAME target does not exist (NXDOMAIN) — or exists without an address (DKIM / ACME targets hold only TXT)
        out["target"] = "nxdomain" if a.error == "NXDOMAIN" else "noaddr"
    return out


async def collect_names(domain: str, book: NameBook, ctx, client, sources: dict, extra: dict):
    """Fill the NameBook from every enabled passive source. `sources` gets a status per source."""
    async def run(key, coro_fn):
        if not ctx.source_enabled(key):
            sources[key] = {"status": "disabled"}
            return
        try:
            count = await coro_fn()
            sources[key] = {"status": "ok", "count": count}
        except Exception as e:
            sources[key] = {"status": "error", "error": short_error(e)}

    async def crtsh():
        names = await ig.crtsh_names(client, domain)
        for n in names:
            book.add(n, "crt.sh")
        return len(names)

    async def certspotter():
        names = await ig.certspotter_names(client, domain)
        for n in names:
            book.add(n, "certspotter")
        return len(names)

    async def hackertarget():
        rows = await ig.hackertarget_hosts(client, domain)
        for host, _ip in rows:
            book.add(host, "hackertarget")
        return len(rows)

    tasks = [run("crtsh", crtsh), run("certspotter", certspotter), run("hackertarget", hackertarget)]

    for acc in ctx.accounts("securitytrails"):
        async def st(acc=acc):
            data = await ig.securitytrails_data(client, acc["secret"], domain)
            for n in data["subdomains"]:
                book.add(n, "securitytrails")
            extra["securitytrails"] = {"a_history": data["a_history"]}
            return len(data["subdomains"])
        tasks.append(run("securitytrails", st))
    for acc in ctx.accounts("virustotal"):
        async def vt(acc=acc):
            data = await ig.virustotal_data(client, acc["secret"], domain)
            for n in data.get("subdomains", []):
                book.add(n, "virustotal")
            extra["virustotal"] = data
            return len(data.get("subdomains", []))
        tasks.append(run("virustotal", vt))
    for acc in ctx.accounts("otx"):
        async def otx(acc=acc):
            data = await ig.otx_passive_dns(client, acc["secret"], domain)
            for rec in data["records"]:
                book.add(rec["hostname"], "otx")
            extra["otx"] = data
            return len(data["records"])
        tasks.append(run("otx", otx))
    await asyncio.gather(*tasks)


async def cloudflare_zone(domain: str, ctx, client, sources: dict) -> dict | None:
    accounts = ctx.accounts("cloudflare")
    if not accounts:
        sources["cloudflare"] = {"status": "not_configured"}
        return None
    errors, denied = [], []
    for acc in accounts:
        try:
            zone = await ig.cloudflare_find_zone(client, acc["secret"], domain)
            if zone:
                data = await ig.cloudflare_zone_records(client, acc["secret"], zone)
                data["account_name"] = acc["name"]
                sources["cloudflare"] = {"status": "ok", "count": len(data["records"]), "account": acc["name"]}
                return data
        except Exception as e:
            msg = short_error(e)
            if "(403)" in msg:          # the zone is in the account, but the token has no DNS:Read on it
                denied.append(acc["name"])
                continue
            errors.append(f"{acc['name']}: {msg}")
    if errors:
        sources["cloudflare"] = {"status": "error", "error": "; ".join(errors)}
    elif denied:
        sources["cloudflare"] = {"status": "no_access", "error": f"לטוקן של {', '.join(denied)} אין הרשאת DNS:Read לאזור הזה"}
    else:
        sources["cloudflare"] = {"status": "not_found"}
    return None


async def scan_dns(domain: str, resolver, ctx, client, sources: dict, extra: dict, ns_ips: list[str]) -> dict:
    book = NameBook(domain)
    book.add(domain, "apex")
    book.add("www." + domain, "common")

    cf_task = asyncio.create_task(cloudflare_zone(domain, ctx, client, sources))
    passive_task = asyncio.create_task(collect_names(domain, book, ctx, client, sources, extra))
    axfr = None
    if ctx.source_enabled("axfr") and ns_ips:
        axfr = await try_axfr(domain, ns_ips)
        sources["axfr"] = {"status": "ok", "open": bool(axfr["open"])}
        for r in axfr["records"]:
            book.add(r["name"], "axfr")
    else:
        sources["axfr"] = {"status": "disabled" if not ctx.source_enabled("axfr") else "skipped"}
    wildcard = await detect_wildcard(resolver, domain)
    if ctx.source_enabled("wordlist"):
        for w in WORDLIST:
            book.add(f"{w}.{domain}", "wordlist")
        sources["wordlist"] = {"status": "ok", "count": len(WORDLIST)}
    else:
        sources["wordlist"] = {"status": "disabled"}
    cf = await cf_task
    await passive_task
    if cf:
        for r in cf["records"]:
            book.add(r["name"], "cloudflare")

    # apex records + SRV
    apex_answers = await asyncio.gather(*(resolve(resolver, domain, t) for t in APEX_TYPES))
    srv_answers = await gather_limited([resolve(resolver, f"{s}.{domain}", "SRV") for s in SRV_NAMES], 10)

    names = sorted(book.names)
    hosts = await gather_limited([resolve_host(resolver, n) for n in names], 30)

    records: list[dict] = []
    host_rows: list[dict] = []
    stale: list[dict] = []
    for name, h in zip(names, hosts):
        if isinstance(h, Exception):
            continue
        src = sorted(book.names[name])
        only_wordlist = src == ["wordlist"]
        if h["status"] != "ok":
            if not only_wordlist and name != domain:
                stale.append({"name": name, "sources": src, "status": h["status"]})
            continue
        if wildcard and only_wordlist and set(h["a"]) <= wildcard and not h["cname"]:
            continue  # the wildcard answers everything; a wordlist hit is not a real name
        host_rows.append({**h, "sources": src})
        if h["cname"]:
            records.append({"name": name, "type": "CNAME", "value": h["cname"][0], "ttl": h["ttl"], "sources": src})
        for ip in h["a"]:
            records.append({"name": name, "type": "A", "value": ip, "ttl": h["ttl"], "sources": src})
        for ip in h["aaaa"]:
            records.append({"name": name, "type": "AAAA", "value": ip, "ttl": h["ttl"], "sources": src})

    apex = {}
    for t, ans in zip(APEX_TYPES, apex_answers):
        apex[t] = {"values": ans.values, "ttl": ans.ttl, "error": ans.error}
        if t in ("A", "AAAA"):
            continue
        for v in ans.values:
            records.append({"name": domain, "type": t, "value": v, "ttl": ans.ttl, "sources": ["dns"]})
    srv = []
    for s, ans in zip(SRV_NAMES, srv_answers):
        if isinstance(ans, Exception) or not ans.values:
            continue
        for v in ans.values:
            srv.append({"name": f"{s}.{domain}", "value": v})
            records.append({"name": f"{s}.{domain}", "type": "SRV", "value": v, "ttl": ans.ttl, "sources": ["dns"]})

    # Cloudflare's own list adds record types we did not query (TXT on subdomains, etc.) and proxy status
    if cf:
        seen = {(r["name"], r["type"], r["value"].rstrip(".").lower()) for r in records}
        for r in cf["records"]:
            key = (r["name"], r["type"], str(r["value"]).rstrip(".").lower())
            match = next((x for x in records if (x["name"], x["type"], x["value"].rstrip(".").lower()) == key), None)
            if match:
                match["sources"] = sorted(set(match["sources"]) | {"cloudflare"})
                match["proxied"] = r.get("proxied")
            elif key not in seen:
                records.append({"name": r["name"], "type": r["type"], "value": r["value"], "ttl": r["ttl"],
                                "sources": ["cloudflare"], "proxied": r.get("proxied"), "comment": r.get("comment")})
        proxied_names = {r["name"] for r in cf["records"] if r.get("proxied")}
        for h in host_rows:
            if h["name"] in proxied_names:
                h["proxied"] = True

    type_order = {t: i for i, t in enumerate(["SOA", "NS", "A", "AAAA", "CNAME", "MX", "TXT", "CAA", "SRV"])}
    records.sort(key=lambda r: (r["name"] != domain, r["name"], type_order.get(r["type"], 99), r["value"]))
    return {
        "records": records,
        "hosts": host_rows,
        "stale": stale,
        "apex": apex,
        "srv": srv,
        "wildcard": sorted(wildcard),
        "wildcard_certificate": book.wildcard_cert,
        "axfr": axfr,
        "cloudflare": {k: v for k, v in cf.items() if k != "records"} if cf else None,
        "names_checked": len(names),
    }
