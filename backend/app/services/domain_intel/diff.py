"""
Changes between two scans of a domain: name servers, MX, DNS records, discovered names,
registration (registrar, owner, expiry, status), the main certificate and blacklist listings.
For names that are a CNAME only the CNAME target is compared: the addresses behind a SaaS or
load balancer rotate and would be noise.
"""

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
        records.add(f"{r['name']} {r['type']} {r['value']}")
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
        "hosts": {h["name"] for h in dns.get("hosts", [])},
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


def diff_reports(old: dict, new: dict) -> list[dict]:
    """[{category, kind: added|removed|changed, subject, old_value, new_value, severity}]"""
    if not old or not new:
        return []
    a, b = fingerprint(old), fingerprint(new)
    changes = []
    for cat in ("ns", "mx", "dns", "hosts", "blacklist"):
        # an empty side usually means that stage failed in one of the scans, not a real change
        if not a[cat] and not b[cat] or (cat in ("dns", "hosts") and (not a[cat] or not b[cat])):
            continue
        if cat in ("ns", "mx") and (not a[cat] or not b[cat]) and (old.get("errors") or new.get("errors")):
            continue
        for v in sorted(b[cat] - a[cat]):
            changes.append({"category": cat, "kind": "added", "subject": v, "old_value": None, "new_value": v})
        for v in sorted(a[cat] - b[cat]):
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
