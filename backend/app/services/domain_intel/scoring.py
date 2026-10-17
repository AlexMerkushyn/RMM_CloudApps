"""
What a domain's findings mean for the person looking at the list (docs/PROJECT_STATE.md §5.7, owner 2026-10-11):
three levels instead of «N warnings» — «דורש טיפול» (action: something is broken or about to break), «מומלץ לשפר»
(improve: best practice missing, nothing breaks) and «תקין» — a score 0–100, and one line «the main issue».

Before this, 45 of 52 domains were simply «warn» (mostly DMARC / old TLS), so the list could not show what is urgent.
Findings that repeat per host (the same certificate on host and www, the same TLS versions on many names) are merged.
"""
import re

# warnings that need action (the rest of the warnings are improvements); every «fail» is action
ACTION = {
    "reg.expiring", "reg.hold", "reg.ns_mismatch", "tls.expiring", "tls.expired", "tls.hostname_mismatch", "tls.self_signed",
    "tls.incomplete_chain", "tls.untrusted", "tls.not_yet_valid", "tls.unreachable", "web.error", "ns.dead", "ns.dead_address",
    "ns.lame", "ns.delegation", "ns.serial", "ns.none", "dns.dangling_cname", "dns.axfr_open", "dnssec.invalid", "mail.blacklisted",
    "domain.blacklisted", "mail.spf_error", "mail.spf_multiple", "mail.spf_lookups", "mail.dmarc_invalid", "mail.dmarc_multiple",
    "mail.mx_unresolved", "mail.dkim_revoked", "sec.risky_ports", "mail.smtp_unreachable", "sec.vt_malicious", "sec.safebrowsing", "sec.abuseipdb",
    "reg.expired",
}
# sec.vulns (Shodan InternetDB) is NOT action: its CVEs are guessed from service banners (CVE-2014-4078 on every IIS)
PENALTY = {"fail": 30, "action": 15, "improve": 4}
# bumped whenever findings / levels change: the digest tick then re-applies the rules to every stored scan once
# (domain_service.rescore_all) — e.g. 2026-10-17: CNAME targets without an address (DKIM) are not «dangling» any more
RULES_VERSION = "2026-10-17"
HOST_PREFIX = re.compile(r"^([a-z0-9][a-z0-9.-]*\.[a-z]{2,}):\s+(.*)$", re.I)


# certificate / site problems count as «action» only on the domain's own site (host, www, the primary host); on
# other names (cam., brc1., crm. — devices and internal systems, often self-signed on purpose) they are «improve»
SITE_ONLY = ("tls.", "web.")
SOFT = {"ns.dead_address"}       # one address of several of a name server — the zone still answers


def tier(f: dict, site: set[str]) -> str:
    hosts = set(f.get("hosts") or [])
    off_site = f["id"].startswith(SITE_ONLY) and hosts and not hosts & site
    if f["severity"] == "fail":
        return "improve" if off_site and f["id"] != "tls.expired" else "action"
    if f["severity"] == "warn":
        return "action" if f["id"] in ACTION and not off_site and f["id"] not in SOFT else "improve"
    return f["severity"]          # info | ok


def merge(items: list[dict]) -> list[dict]:
    """«a.com: X» + «www.a.com: X» (same id / severity / advice) → «a.com, www.a.com: X»."""
    out, seen = [], {}
    for f in items:
        m = HOST_PREFIX.match(f["title"] or "")
        if not m:
            out.append(f)
            continue
        key = (f["id"], f["severity"], f.get("advice") or "", m.group(2))
        if key in seen:
            g = seen[key]
            g["hosts"].append(m.group(1))
            if f.get("detail") and f["detail"] not in (g.get("detail") or ""):
                g["detail"] = ((g.get("detail") or "") + " · " + f["detail"]).strip(" ·")[:600]
            continue
        g = {**f, "hosts": [m.group(1)], "_rest": m.group(2)}
        seen[key] = g
        out.append(g)
    for g in out:
        if "_rest" in g:
            hosts = g["hosts"]
            g["title"] = f"{', '.join(hosts[:3])}{f' ועוד {len(hosts) - 3}' if len(hosts) > 3 else ''}: {g.pop('_rest')}"
    return out


def summarize(findings: list[dict], site: set[str] | None = None, overrides: dict | None = None) -> dict:
    """{findings (merged, with tier), score, health, top_issue, action, improve}; `site` = the domain's own web names;
    `overrides` = domains.finding_overrides (services/domain_overrides.py): «accepted» leaves the level and the score,
    «level» sets another tier, «mute» only marks it (the e-mails leave it out)."""
    from app.services.domain_overrides import active, fingerprint
    items = merge(findings)
    for f in items:
        f["tier"] = tier(f, site or set())
        f["fp"] = fingerprint(f)
        o = (overrides or {}).get(f["fp"])
        if active(o):
            f["override"] = {k: o.get(k) for k in ("mode", "level", "note", "until", "by", "at")}
            if o["mode"] == "accepted":
                f["tier"] = "accepted"
            elif o["mode"] == "level" and o.get("level") in ("action", "improve", "info"):
                f["tier"] = o["level"]
            elif o["mode"] == "mute":
                f["muted"] = True
    order = {"action": 0, "improve": 1, "info": 2, "ok": 3, "accepted": 4}
    items.sort(key=lambda f: (order[f["tier"]], f["severity"] != "fail"))
    score, counted = 100, set()
    for f in items:
        if f["tier"] in ("action", "improve") and f["id"] not in counted:
            counted.add(f["id"])
            levelled = (f.get("override") or {}).get("mode") == "level"
            score -= PENALTY["fail"] if f["severity"] == "fail" and not levelled else PENALTY[f["tier"]]
    action = [f for f in items if f["tier"] == "action"]
    improve = [f for f in items if f["tier"] == "improve"]
    top = (action or improve or [None])[0]
    return {"findings": items, "score": max(0, score), "health": "fail" if action else "warn" if improve else "ok",
            "top_issue": top["title"][:500] if top else None, "action": len(action), "improve": len(improve)}
