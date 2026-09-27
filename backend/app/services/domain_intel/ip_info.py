"""
Who owns each IP (Team Cymru: ASN, prefix, country, AS name), reverse DNS, exposed ports and
known vulnerabilities (Shodan InternetDB, passive) and optional AbuseIPDB reputation.
"""
import ipaddress

from . import integrations as ig
from .common import gather_limited, resolve, reverse_name, short_error

MAX_IPS = 40
RISKY_PORTS = {
    21: "FTP", 23: "Telnet", 135: "MS-RPC", 139: "NetBIOS", 445: "SMB", 1433: "MS SQL", 1521: "Oracle",
    2049: "NFS", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL", 5900: "VNC", 6379: "Redis",
    9200: "Elasticsearch", 11211: "Memcached", 27017: "MongoDB", 161: "SNMP", 5985: "WinRM", 5986: "WinRM",
}


def is_public(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


async def _cymru(resolver, ip: str) -> dict:
    addr = ipaddress.ip_address(ip)
    if addr.version == 4:
        q = ".".join(reversed(ip.split("."))) + ".origin.asn.cymru.com"
    else:
        nibbles = addr.exploded.replace(":", "")
        q = ".".join(reversed(nibbles)) + ".origin6.asn.cymru.com"
    ans = await resolve(resolver, q, "TXT")
    if not ans.values:
        return {}
    parts = [p.strip() for p in ans.values[0].split("|")]
    asn = parts[0].split()[0] if parts and parts[0] else None
    out = {"asn": asn, "prefix": parts[1] if len(parts) > 1 else None, "country": parts[2] if len(parts) > 2 else None}
    if asn:
        name = await resolve(resolver, f"AS{asn}.asn.cymru.com", "TXT")
        if name.values:
            out["as_name"] = name.values[0].split("|")[-1].strip()
    return out


async def collect_ip_info(ips: list[str], resolver, ctx, client, sources: dict) -> dict:
    ips = [ip for ip in dict.fromkeys(ips) if is_public(ip)][:MAX_IPS]
    info: dict[str, dict] = {ip: {} for ip in ips}

    async def ptr(ip):
        ans = await resolve(resolver, reverse_name(ip), "PTR")
        info[ip]["ptr"] = ans.values[0] if ans.values else None

    await gather_limited([ptr(ip) for ip in ips], 20)

    if ctx.source_enabled("cymru"):
        res = await gather_limited([_cymru(resolver, ip) for ip in ips], 20)
        for ip, r in zip(ips, res):
            if isinstance(r, dict):
                info[ip].update(r)
        sources["cymru"] = {"status": "ok", "count": len(ips)}
    else:
        sources["cymru"] = {"status": "disabled"}

    if ctx.source_enabled("internetdb"):
        res = await gather_limited([ig.internetdb(client, ip) for ip in ips], 5)
        errors = 0
        for ip, r in zip(ips, res):
            if isinstance(r, Exception):
                errors += 1
            elif r:
                info[ip]["internetdb"] = r
                info[ip]["risky_ports"] = [f"{p} ({RISKY_PORTS[p]})" for p in r["ports"] if p in RISKY_PORTS]
        sources["internetdb"] = {"status": "ok" if errors < len(ips) or not ips else "error", "count": len(ips), "errors": errors}
    else:
        sources["internetdb"] = {"status": "disabled"}

    for acc in ctx.accounts("abuseipdb"):
        res = await gather_limited([ig.abuseipdb_check(client, acc["secret"], ip) for ip in ips[:15]], 3)
        errors = [r for r in res if isinstance(r, Exception)]
        for ip, r in zip(ips[:15], res):
            if isinstance(r, dict):
                info[ip]["abuseipdb"] = r
        sources["abuseipdb"] = {"status": "error", "error": short_error(errors[0])} if errors and len(errors) == len(res) \
            else {"status": "ok", "count": len(res)}
        break
    return info
