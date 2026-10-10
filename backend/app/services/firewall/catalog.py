"""
Which FortiOS releases exist for a FortiGate model and which one to install (docs/FIREWALL.md «עדכוני קושחה»).

Source (public, read-only, no account): the JSON behind Fortinet's Upgrade Path Tool (docs.fortinet.com/upgrade-tool/fortigate)
  …/api/tools/upgrade-path/models?product=fortigate              the models: {name: FortiGate-60F, value: FGT60F}
  …/api/tools/upgrade-path?product=fortigate&model=FGT60F         availableTo: every release of the model {version, type M|F, build}
  …&from=7.4.12&to=7.6.7                                          path: the recommended upgrade steps, with release-notes links
It is not a documented API — when it fails or changes the module keeps working on the PSIRT data and shows «no data».
The model code is the first 6 characters of the serial number (FGT60FTK25009700 → FGT60F).

Fallback (parse.offered): the daily stitch's 4th part asks the FortiGate itself what FortiGuard offers it
(`diagnose test application forticldd 14`, `diagnose fdsm image-list`) — needs the device's FortiCare contract.

Read by Celery (tasks/firewall_tasks.py) once a day: one call for the models, one per model, one per needed path.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from app.services.firewall import psirt

log = logging.getLogger(__name__)
API = "https://docs.fortinet.com/api/tools/upgrade-path"
UA = {"User-Agent": "Mozilla/5.0 (CloudApps service portal; FortiOS releases)", "Accept": "application/json"}
LINKS = ("upgrade-information", "special-notices", "known-issues", "resolved-issues", "changes-in-default-behavior", "new-features")


def model_code(serial: Optional[str]) -> Optional[str]:
    s = (serial or "").strip().upper()
    return s[:6] if len(s) >= 6 else None


def _risky(version: str, advisories: list) -> list:
    return [x for x in psirt.vulns_for(version, advisories) if x["exploited"] or x["severity"] in ("critical", "high")]


def advise(version: Optional[str], versions: list[dict], advisories: list) -> dict:
    """The newest release of the device's branch, the newest at all, the newest Mature one and the recommended one: of the
    newest Mature release of every branch from the device's own — the lowest one without known advisories; when none is
    clean, the one with the fewest serious (high / critical / exploited), then fewest at all."""
    out = {"latest_in_branch": None, "newest": None, "latest_mature": None, "recommended": None, "reason": None,
           "update": False, "branch_update": False, "known": False}
    if not version or not versions:
        return out
    cur, b = psirt.ver(version), psirt.branch(version)
    vs = sorted((v for v in versions if v.get("version")), key=lambda v: psirt.ver(v["version"]))
    if not vs:
        return out
    out["known"] = any(v["version"] == version for v in vs)
    in_branch = [v for v in vs if psirt.branch(v["version"]) == b]
    mature = [v for v in vs if v.get("type") == "M"]
    out["latest_in_branch"] = in_branch[-1] if in_branch else None
    out["newest"] = vs[-1]
    out["latest_mature"] = mature[-1] if mature else None
    out["branch_update"] = bool(in_branch and psirt.ver(in_branch[-1]["version"]) > cur)
    branches = sorted({psirt.branch(v["version"]) for v in mature if psirt.ver(v["version"]) >= cur}, key=lambda x: psirt.ver(x + ".0"))
    cands = []                      # the newest Mature release of every branch from the device's own, lowest branch first
    for i, br in enumerate(branches):
        top = [v for v in mature if psirt.branch(v["version"]) == br][-1]
        vs_ = psirt.vulns_for(top["version"], advisories)
        cands.append(((len(_risky(top["version"], advisories)), len(vs_), i), top, br))
    if cands:
        clean = [c for c in cands if c[0][1] == 0]
        (risky, total, _), top, br = clean[0] if clean else min(cands, key=lambda c: c[0])
        out["recommended"] = top
        same = top["version"] == version
        out["reason"] = (("הגרסה הנוכחית — " if same else "הגרסה הבשלה (Mature) העדכנית בענף הנוכחי — " if br == b else
                          f"הגרסה הבשלה (Mature) העדכנית בענף {br} — ")
                         + ("ללא פגיעויות ידועות" if total == 0 else
                            f"הכי מעט פגיעויות ידועות ({total}, מהן {risky} חמורות)" if risky else f"עם {total} פגיעויות ידועות לא חמורות"))
    if out["recommended"] is None and out["latest_mature"] and psirt.ver(out["latest_mature"]["version"]) >= cur:
        out["recommended"] = out["latest_mature"]
        out["reason"] = "הגרסה הבשלה (Mature) העדכנית ביותר"
    out["update"] = bool(out["recommended"] and psirt.ver(out["recommended"]["version"]) > cur)
    return out


def path_key(a: str, b: str) -> str:
    return f"{a}>{b}"


def for_device(d, row, advisories: list) -> dict:
    """What the screens show about updates of one FortiGate: the catalog of its model + what FortiGuard offers it."""
    code = model_code(d.serial)
    a = advise(d.version, (row.versions if row else []) or [], advisories)
    paths = (row.paths if row else {}) or {}
    rec, new = a["recommended"], a["newest"]
    return {"model": code, "model_name": row.name if row else None, "fetched_at": row.fetched_at.isoformat() if row and row.fetched_at else None,
            "error": row.error if row else None, "versions": len((row.versions if row else []) or []), **a,
            "path": paths.get(path_key(d.version, rec["version"])) if rec and d.version else None,
            "newest_path": paths.get(path_key(d.version, new["version"])) if new and d.version and a["newest"] != rec else None,
            "offered": d.offered or {}}


async def _get(client, params: dict):
    from urllib.parse import urlencode
    r = await client.get(f"{API}{'/models' if params.pop('_models', False) else ''}?{urlencode(params)}")
    r.raise_for_status()
    return r.json()


def _slim(step: dict) -> dict:
    links = step.get("links") or {}
    return {"version": step.get("version"), "type": step.get("type"), "build": step.get("build"),
            "links": {k: links[k] for k in LINKS if isinstance(links.get(k), str) and links[k].startswith("https://docs.fortinet.com/")}}


async def refresh(db, client=None, serial_like: Optional[str] = None) -> dict:
    """Every model of our FortiGates: its releases; then the upgrade path of every device to its recommended / newest release.
    `serial_like` limits it to some devices (the tests)."""
    import httpx
    from sqlalchemy import select
    from app.models.firewall import FwAdvisory, FwDevice, FwFirmware
    own = client is None
    client = client or httpx.AsyncClient(timeout=30, headers=UA, follow_redirects=True)
    now = datetime.now(timezone.utc)
    stats = {"models": 0, "paths": 0, "errors": 0}
    try:
        q = select(FwDevice)
        if serial_like:
            q = q.where(FwDevice.serial.like(serial_like))
        devices = (await db.execute(q)).scalars().all()
        codes = sorted({c for c in (model_code(d.serial) for d in devices) if c})
        if not codes:
            return stats
        names = {m.get("value"): m.get("name") for m in await _get(client, {"product": "fortigate", "_models": True}) if isinstance(m, dict)}
        rows = {r.model: r for r in (await db.execute(select(FwFirmware))).scalars().all()}
        for code in codes:
            row = rows.get(code) or FwFirmware(model=code)
            if code not in rows:
                db.add(row)
                rows[code] = row
            row.name = names.get(code) or row.name
            if code not in names:
                row.error, row.fetched_at = "הדגם לא נמצא בכלי מסלולי השדרוג של Fortinet", now
                stats["errors"] += 1
                continue
            try:
                d = await _get(client, {"product": "fortigate", "model": code})
                row.versions = [{"version": v["version"], "type": v.get("type"), "build": v.get("build")}
                                for v in d.get("availableTo") or [] if isinstance(v, dict) and v.get("version")]
                row.error, row.fetched_at = None, now
                stats["models"] += 1
            except Exception as e:          # one model never stops the rest; the old list stays
                log.warning("fortios releases %s: %s", code, e)
                row.error, row.fetched_at = str(e)[:300], now
                stats["errors"] += 1
        advisories = (await db.execute(select(FwAdvisory))).scalars().all()
        wanted: dict[str, set] = {}
        for dv in devices:
            row = rows.get(model_code(dv.serial))
            if not row or not row.versions or not dv.version:
                continue
            a = advise(dv.version, row.versions, advisories)
            for t in (a["recommended"], a["newest"]):
                if t and psirt.ver(t["version"]) > psirt.ver(dv.version):
                    wanted.setdefault(row.model, set()).add((dv.version, t["version"]))
        for code, pairs in wanted.items():
            row = rows[code]
            old, paths = row.paths or {}, {}
            for a_, b_ in sorted(pairs):
                k = path_key(a_, b_)
                if k in old and row.error is None and old[k]:
                    paths[k] = old[k]
                    continue
                try:
                    d = await _get(client, {"product": "fortigate", "model": code, "from": a_, "to": b_})
                    paths[k] = [_slim(s) for s in d.get("path") or [] if isinstance(s, dict)]
                    stats["paths"] += 1
                except Exception as e:
                    log.warning("fortios path %s %s: %s", code, k, e)
            row.paths = paths
        await db.commit()
        return stats
    finally:
        if own:
            await client.aclose()
