"""
FortiOS firmware vulnerabilities (docs/FIREWALL.md «קושחה ופגיעויות»): Fortinet PSIRT advisories.

Sources (public, read-only):
  RSS  https://filestore.fortinet.com/fortiguard/rss/ir.xml — the latest 50 advisories, each with its CSAF link
  CSAF the advisory's machine-readable file: product_status (known_affected per product: «FortiOS 7.4 all versions»,
       «FortiOS >=7.4.0|<=7.4.8», «FortiOS 7.2.5»), remediations («FortiOS 7.4: Upgrade to 7.4.9 or above» /
       «Migrate to a fixed release»), CVEs and CVSS
  KEV  https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json — exploited in the wild

Only FortiOS is kept (not FortiOS-6K7K, FortiProxy…). The feed holds the latest 50 only — the table accumulates; an older
advisory that never appeared since the module started is not known. Refreshed by Celery (tasks/firewall_tasks.py).
"""
import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

log = logging.getLogger(__name__)
RSS = "https://filestore.fortinet.com/fortiguard/rss/ir.xml"
KEV = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
UA = {"User-Agent": "Mozilla/5.0 (CloudApps service portal; FortiOS advisories)"}
NAME = re.compile(r"^FortiOS(?:[/\s]+)(.*)$")          # «FortiOS 7.4 …» / «FortiOS/ 8.0 …» — not «FortiOS-6K7K …»


def ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) + (0,) * (3 - len(re.findall(r"\d+", v or "")[:3]))


def branch(v: str) -> str:
    p = re.findall(r"\d+", v or "")
    return ".".join(p[:2]) if len(p) >= 2 else ""


def severity(cvss: Optional[float]) -> Optional[str]:
    if cvss is None:
        return None
    return "critical" if cvss >= 9 else "high" if cvss >= 7 else "medium" if cvss >= 4 else "low"


def matches(version: str, spec: str) -> bool:
    """Is FortiOS `version` (7.4.12) inside one affected spec of a CSAF?"""
    s = spec.strip()
    v = ver(version)
    m = re.match(r"^(\d+\.\d+)\s+all versions", s, re.I)
    if m:
        return branch(version) == m.group(1)
    rng = re.findall(r"(>=|<=|>|<)\s*(\d+\.\d+\.\d+)", s)
    if rng:
        ok = True
        for op, x in rng:
            x = ver(x)
            ok &= {">=": v >= x, "<=": v <= x, ">": v > x, "<": v < x}[op]
        return ok
    m = re.match(r"^(\d+\.\d+\.\d+)\s*(?:through|-|to)\s*(\d+\.\d+\.\d+)", s, re.I)
    if m:
        return ver(m.group(1)) <= v <= ver(m.group(2))
    m = re.match(r"^(\d+\.\d+\.\d+)$", s)
    if m:
        return v == ver(m.group(1))
    return False


def parse_csaf(d: dict) -> dict:
    """CVEs, the highest CVSS, the FortiOS affected specs and the fix of every FortiOS branch."""
    cves, scores, affected, fixed = set(), [], [], {}
    for v in d.get("vulnerabilities") or []:
        if v.get("cve"):
            cves.add(v["cve"])
        for s in v.get("scores") or []:
            b = (s.get("cvss_v3") or {}).get("baseScore")
            if b is not None:
                scores.append(float(b))
        for name in (v.get("product_status") or {}).get("known_affected") or []:
            m = NAME.match(name.strip())
            if m and m.group(1).strip() not in affected:
                affected.append(m.group(1).strip())
        for r in v.get("remediations") or []:
            for line in (r.get("details") or "").splitlines():
                m = re.match(r"^\s*FortiOS\s+(\d+\.\d+)\s*:\s*(.+)$", line)
                if not m:
                    continue
                b, what = m.group(1), m.group(2)
                up = re.search(r"Upgrade to (\d+\.\d+\.\d+)", what, re.I)
                if up:
                    fixed[b] = up.group(1)
                elif re.search(r"Migrate", what, re.I):
                    fixed.setdefault(b, "migrate")
    return {"cves": sorted(cves), "cvss": max(scores) if scores else None, "affected": affected, "fixed": fixed}


def vulns_for(version: Optional[str], advisories: list) -> list[dict]:
    """The advisories that concern this FortiOS version (newest first), with the fix in its branch."""
    if not version:
        return []
    out = []
    b = branch(version)
    for a in advisories:
        if any(matches(version, s) for s in a.affected or []):
            fix = (a.fixed or {}).get(b)
            if fix and fix != "migrate" and ver(version) >= ver(fix):
                continue                       # already on the fixed release
            out.append({"id": a.id, "title": a.title, "url": a.url, "cvss": float(a.cvss) if a.cvss else None, "severity": a.severity,
                        "exploited": a.exploited, "cves": a.cves or [], "fix": fix,
                        "published": a.published.isoformat() if a.published else None})
    out.sort(key=lambda x: (not x["exploited"], -(x["cvss"] or 0)))
    return out


def firmware(version: Optional[str], advisories: list, seen_versions: list[str]) -> dict:
    """What the portal knows about this version: vulnerabilities, the least version that fixes them in the branch, the
    latest version it knows in the branch (from the advisories' fixes and the versions the FortiGates report)."""
    vs = vulns_for(version, advisories)
    b = branch(version or "")
    fixes = [x["fix"] for x in vs if x["fix"] and x["fix"] != "migrate"]
    known = [f for a in advisories for br, f in (a.fixed or {}).items() if br == b and f != "migrate"] + [v for v in seen_versions if branch(v) == b]
    latest = max(known, key=ver) if known else None
    migrate = [x for x in vs if x["fix"] in (None, "migrate")]
    migrate_to = None
    if migrate:     # no fix in this branch: the first newer branch where every one of them is fixed (or not affected)
        by_id = {a.id: a for a in advisories}
        branches = sorted({br for a in advisories for br in (a.fixed or {}) if ver(br + ".0") > ver(b + ".0")}, key=lambda x: ver(x + ".0"))
        for br in branches:
            fx = [(by_id[x["id"]].fixed or {}).get(br) for x in migrate]
            if all(f and f != "migrate" for f in fx):
                migrate_to = max(fx, key=ver)
                break
    return {"version": version, "branch": b, "vulns": vs, "count": len(vs), "exploited": len([x for x in vs if x["exploited"]]),
            "critical": len([x for x in vs if x["severity"] in ("critical", "high")]),
            "upgrade_to": max(fixes, key=ver) if fixes else None, "migrate": bool(migrate), "migrate_to": migrate_to,
            "latest_known": latest, "newer_known": bool(latest and version and ver(latest) > ver(version))}


async def refresh(db, client=None) -> dict:
    """RSS → new / changed advisories → their CSAF → fw_advisories (FortiOS only); then the CISA KEV flags."""
    import httpx
    from sqlalchemy import select
    from app.models.firewall import FwAdvisory
    own = client is None
    client = client or httpx.AsyncClient(timeout=30, headers=UA, follow_redirects=True)
    added = 0
    try:
        r = await client.get(RSS)
        r.raise_for_status()
        xml = r.text
        items = re.findall(r"<item>(.*?)</item>", xml, re.S)
        have = {a.id: a for a in (await db.execute(select(FwAdvisory))).scalars().all()}
        for it in items:
            link = (re.search(r"<link>([^<]+)</link>", it) or [None, ""])[1]
            aid = (re.search(r"(FG-IR-\d+-\d+)", link) or [None, None])[1]
            csaf = (re.search(r"<csaf:link>([^<]+)</csaf:link>", it) or [None, None])[1]
            if not aid or not csaf or aid in have:
                continue
            title = re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, aid])[1]).strip()
            pub = (re.search(r"<pubDate>([^<]+)</pubDate>", it) or [None, None])[1]
            try:
                d = (await client.get(csaf)).json()
            except Exception as e:          # one advisory never stops the rest
                log.warning("psirt %s: %s", aid, e)
                continue
            p = parse_csaf(d)
            if not p["affected"] and not any(True for _ in p["fixed"]):
                have[aid] = None                # not about FortiOS
                continue
            db.add(FwAdvisory(id=aid, title=title[:2000], url=link, csaf_url=csaf, published=parsedate_to_datetime(pub) if pub else None,
                              cvss=str(p["cvss"]) if p["cvss"] is not None else None, severity=severity(p["cvss"]), cves=p["cves"],
                              affected=p["affected"], fixed=p["fixed"]))
            added += 1
        await db.flush()
        kev = 0
        try:
            k = (await client.get(KEV)).json()
            exploited = {v.get("cveID") for v in k.get("vulnerabilities") or [] if (v.get("vendorProject") or "").lower() == "fortinet"}
            for a in (await db.execute(select(FwAdvisory))).scalars().all():
                flag = bool(set(a.cves or []) & exploited)
                if a.exploited != flag:
                    a.exploited = flag
                kev += flag
        except Exception as e:
            log.warning("CISA KEV: %s", e)
        await db.commit()
        return {"added": added, "items": len(items), "exploited": kev}
    finally:
        if own:
            await client.aclose()


def now() -> datetime:
    return datetime.now(timezone.utc)
