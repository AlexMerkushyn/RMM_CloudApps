"""
Changes between two scans of a domain: name servers, MX, DNS records, discovered names,
registration (registrar, owner, expiry, status), the main certificate and blacklist listings.
For names that are a CNAME only the CNAME target is compared: the addresses behind a SaaS or
load balancer rotate and would be noise.

Noise control (2026-10-11 — 2126 «changes» on 52 domains, the same records added / removed up to 10 times):
- DNS records and names are compared over THREE scans: «removed» only after two scans in a row without it, «added»
  only when it was not there two scans ago either (a record that blinked out and back is not a change);
- addresses inside Cloudflare's proxy ranges are one value «Cloudflare proxy» (the proxy rotates them);
- names are only those that resolved (a passive-only name that comes and goes is not a change).
"""
import ipaddress

CLOUDFLARE_NETS = [ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18",
    "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32")]


def _cdn(ip: str) -> str | None:
    try:
        a = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    return "Cloudflare proxy" if any(a.version == n.version and a in n for n in CLOUDFLARE_NETS) else None


# notification setting key -> categories that trigger it (domain_settings.notify_types)
CHANGE_NOTIFY = {
    "ns_change": {"ns"},
    "mx_change": {"mx"},
    "registration_change": {"registration"},
    "dns_change": {"dns"},
    "new_host": {"hosts"},
    "blacklist": {"blacklist"},
    "ssl_invalid": {"ssl_status"},
}
CATEGORY_SEVERITY = {"ns": "warn", "mx": "warn", "registration": "warn", "blacklist": "warn", "ssl_status": "warn",
                     "dns": "info", "hosts": "info", "ssl": "info"}


def fingerprint(report: dict) -> dict[str, set[str] | dict]:
    dns = report.get("dns") or {}
    cname_names = {h["name"] for h in dns.get("hosts", []) if h.get("cname")}
    records = set()
    for r in dns.get("records", []):
        if r["type"] == "SOA":
            continue
        if r["type"] in ("A", "AAAA") and r["name"] in cname_names:
            continue
        value = (_cdn(r["value"]) or r["value"]) if r["type"] in ("A", "AAAA") else r["value"]
        records.add(f"{r['name']} {r['type']} {value}")
    reg = report.get("registration") or {}
    registrant = reg.get("registrant") or {}
    primary = next((t for t in report.get("tls", []) if t["host"] == report.get("primary_host")), None) or {}
    listed = set()
    bl = (report.get("mail") or {}).get("blacklists") or {}
    for ip, rows in (bl.get("ips") or {}).items():
        listed |= {f"{ip} @ {x['list']}" for x in rows if x.get("listed")}
    listed |= {f"{report.get('zone')} @ {x['list']}" for x in bl.get("domain") or [] if x.get("listed")}
    return {
        "ns": set((report.get("nameservers") or {}).get("ns") or []),
        "mx": {f"{m.get('preference')} {m.get('host')}" for m in (report.get("mail") or {}).get("mx") or []},
        "dns": records,
        "hosts": {h["name"] for h in dns.get("hosts", []) if h.get("a") or h.get("aaaa") or h.get("cname")},
        "blacklist": listed,
        "registration": {
            "רשם": reg.get("registrar"),
            "בעלים": registrant.get("name") or registrant.get("organization"),
            "תאריך תפוגה": (str(reg.get("expires")) or "")[:10] if reg.get("expires") else None,
            "סטטוס": ", ".join(sorted(reg.get("statuses") or [])) or None,
        } if reg.get("source") else {},
        "ssl": {"תעודה": f"{(primary.get('cert') or {}).get('issuer')} עד {((primary.get('cert') or {}).get('not_after') or '')[:10]}"}
        if primary.get("cert") else {},
        "ssl_status": {"סטטוס תעודה": primary.get("status")} if primary else {},
    }


def diff_reports(old: dict, new: dict, older: dict | None = None) -> list[dict]:
    """[{category, kind: added|removed|changed, subject, old_value, new_value, severity}]. `older` = the scan before
    `old`: DNS records / names need two scans in a row to count (see the module doc); without it none is removed."""
    if not old or not new:
        return []
    a, b = fingerprint(old), fingerprint(new)
    c = fingerprint(older) if older else None
    changes = []
    for cat in ("ns", "mx", "dns", "hosts", "blacklist"):
        # an empty side usually means that stage failed in one of the scans, not a real change
        if not a[cat] and not b[cat] or (cat in ("dns", "hosts") and (not a[cat] or not b[cat])):
            continue
        if cat in ("ns", "mx") and (not a[cat] or not b[cat]) and (old.get("errors") or new.get("errors")):
            continue
        if cat in ("dns", "hosts"):
            before = c[cat] if c and c[cat] else set()
            added = b[cat] - a[cat] - before
            removed = (before - a[cat] - b[cat]) if c and c[cat] else set()
        else:
            added, removed = b[cat] - a[cat], a[cat] - b[cat]
        for v in sorted(added):
            changes.append({"category": cat, "kind": "added", "subject": v, "old_value": None, "new_value": v})
        for v in sorted(removed):
            changes.append({"category": cat, "kind": "removed", "subject": v, "old_value": v, "new_value": None})
    for cat in ("registration", "ssl", "ssl_status"):
        if not a[cat] or not b[cat]:
            continue
        for key, new_v in b[cat].items():
            old_v = a[cat].get(key)
            if old_v and new_v and old_v != new_v:
                changes.append({"category": cat, "kind": "changed", "subject": key, "old_value": old_v, "new_value": new_v})
    for c in changes:
        sev = CATEGORY_SEVERITY.get(c["category"], "info")
        if c["category"] == "ssl_status" and c["new_value"] == "valid":
            sev = "info"
        if c["category"] == "blacklist" and c["kind"] == "removed":
            sev = "info"
        c["severity"] = sev
    return changes[:500]


def notify_keys(change: dict) -> set[str]:
    keys = {k for k, cats in CHANGE_NOTIFY.items() if change["category"] in cats}
    if change["category"] == "ssl_status" and change["new_value"] == "valid":
        return set()
    if change["category"] == "blacklist" and change["kind"] == "removed":
        return set()
    return keys
