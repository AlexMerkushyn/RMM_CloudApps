"""
What a FortiGate pushes (docs/FIREWALL.md): the company is found by the token (first line of the body, SHA-256 in
fw_sources), the device by its serial number («get system status» in the same output). Every push is logged in fw_pushes
(a configuration never gets a preview — it holds secrets). A configuration is stored only when it changed: gzip + Fernet.
"""
import gzip
import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_cipher_suite
from app.models.firewall import FwConfig, FwDevice, FwEvent, FwLink, FwPush, FwPushReject, FwSource
from app.services.firewall import parse

KINDS = ("status", "config", "event", "test")
PREVIEW = 4000
KEEP_CONFIGS = 400        # changed versions kept per device (old ones beyond that are removed)
MAX_REJECTS = 2000        # fw_push_rejects rows at most (the push URL is public — a flood of wrong tokens cannot grow it)
REJECTS_DAYS = 30


class PushError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def source_for(db: AsyncSession, token: Optional[str]) -> tuple[FwSource, Optional[FwLink]]:
    """The company of a token: its first connection (fw_sources) or one more FortiGate of it (fw_links)."""
    if not token or len(token) < 20:
        raise PushError(401, "invalid token")
    h = token_hash(token)
    src = (await db.execute(select(FwSource).where(FwSource.token_hash == h))).scalars().first()
    link = None
    if src is None:
        link = (await db.execute(select(FwLink).where(FwLink.token_hash == h))).scalars().first()
        if link is not None and link.enabled:
            src = await db.get(FwSource, link.company_id)
    if src is None or not src.enabled:
        raise PushError(401, "invalid token")
    return src, link


def encrypt(text: str) -> bytes:
    return get_cipher_suite().encrypt(gzip.compress(text.encode("utf-8", "replace")))


def decrypt(blob: bytes) -> str:
    return gzip.decompress(get_cipher_suite().decrypt(bytes(blob))).decode("utf-8", "replace")


async def _device(db: AsyncSession, src: FwSource, st: dict, now: datetime, ip: str) -> Optional[FwDevice]:
    serial = (st.get("serial") or "").strip()
    if not serial:
        return None
    d = (await db.execute(select(FwDevice).where(FwDevice.serial == serial))).scalars().first()
    if d is None:
        d = FwDevice(company_id=src.company_id, serial=serial, first_seen=now)
        db.add(d)
    elif d.company_id != src.company_id:
        raise PushError(409, "this FortiGate belongs to another company")    # a token of another company cannot take it over
    for k in ("hostname", "model", "version", "build", "release"):
        if st.get(k):
            setattr(d, k, st[k][:250])
    d.last_ip = ip
    return d


def identify(text: str) -> dict:
    """«get system status» of the output (serial, hostname, model…), or of an event log line: devid="FGT…" devname="…"."""
    st = parse.status(text)
    if not st.get("serial"):
        m = re.search(r'\bdevid="?([A-Z0-9]{8,})"?', text)
        if m:
            st["serial"] = m.group(1)
            n = re.search(r'\bdevname="?([^"\s]+)"?', text)
            if n:
                st["hostname"] = n.group(1)
    return st


async def record_reject(db: AsyncSession, reason: str, text: str, ip: str, kind: str, token: Optional[str],
                        company_id=None) -> None:
    """A refused push (fw_push_rejects): which FortiGate (serial from the first 64 KB, else the IP), when, how many times,
    the first 8 characters of the token it sent. The caller commits; the FortiGate still gets only «invalid token»."""
    st = identify(text[:65536]) if kind in ("status", "test", "event") else {}
    serial = (st.get("serial") or "").strip()[:64] or None
    now = datetime.now(timezone.utc)
    key = f"{reason}:{serial or 'ip:' + (ip or '?')}"[:160]
    hint = re.sub(r"[^A-Za-z0-9_-]", "", (token or "")[:8]) or None
    row = (await db.execute(select(FwPushReject).where(FwPushReject.key == key))).scalars().first()
    if row is None:
        if (await db.execute(select(func.count()).select_from(FwPushReject))).scalar() >= MAX_REJECTS:
            return
        row = FwPushReject(key=key, reason=reason, serial=serial, first_at=now, count=0)
        db.add(row)
    row.count = (row.count or 0) + 1
    row.last_at, row.ip, row.kind, row.token_hint = now, (ip or "")[:64] or None, kind[:20], hint
    row.hostname = (st.get("hostname") or row.hostname or "")[:255] or None
    if company_id is not None:
        row.company_id = company_id


async def handle(db: AsyncSession, src: FwSource, kind: str, text: str, ip: str, trigger: Optional[str] = None,
                 event: Optional[str] = None, link: Optional[FwLink] = None) -> dict:
    now = datetime.now(timezone.utc)
    if kind not in KINDS:
        raise PushError(400, "unknown kind")
    if link is not None:
        link.last_push_at, link.last_ip = now, ip
    log = FwPush(company_id=src.company_id, kind=kind, size=len(text.encode("utf-8", "replace")), ip=ip, received_at=now)
    db.add(log)
    src.last_push_at, src.last_ip = now, ip
    st = identify(text)
    dev = await _device(db, src, st, now, ip)
    await db.flush()
    log.device_id = dev.id if dev else None
    if link is not None and dev is not None:
        link.device_id = dev.id                 # the FortiGate of this connection (its SFTP backups go to it)
    result: dict = {"ok": True, "kind": kind, "serial": dev.serial if dev else None}
    if kind in ("status", "test"):
        log.preview = text[:PREVIEW]
        if dev is None:
            log.ok, log.result = False, "לא נמצא מספר סידורי («get system status») בפלט"
            await db.commit()
            return {**result, "ok": False, "result": log.result}
        sec = parse.sections(text)
        d = dev
        got = []           # a status comes in parts (cli.STATUS_PARTS): each one updates only what it carries
        if "CPU states" in text or "Uptime:" in text:
            d.perf = sec["perf"]
            got.append("עומס")
        if "HA Health" in text or re.search(r"^\s*Mode:", text, re.M) or "get system ha status" in text:
            d.ha = sec["ha"]
            got.append("HA")
        # multi-VDOM: the tunnels of every VDOM follow «Current virtual domain: …» (cli.parts) — the status part has it too,
        # with «Version:» (no tunnels there)
        if "ipsec tunnel summary" in text or "selectors(total,up)" in text or (
                re.search(r"^\s*Current virtual domain:", text, re.M) and "Version:" not in text):
            d.vpn = sec["vpn"]
            got.append(f"{len(sec['vpn'])} מנהרות")
        if "interface physical" in text or "==[" in text:
            d.interfaces = sec["interfaces"]
            got.append(f"{len(sec['interfaces'])} ממשקים")
        if "autoupdate versions" in text or "Contract Expiry" in text:
            d.licenses = sec["licenses"]
            got.append(f"{len(sec['licenses'])} רישיונות")
        if any(c in text for c in parse.OFFER_CMDS):       # cli.FIRMWARE_PART: what FortiGuard offers this device
            imgs = parse.offered(text)
            d.offered = {"at": now.isoformat(), "versions": imgs[:200], "raw": text[:20000]}
            got.append(f"{len(imgs)} גרסאות קושחה מוצעות" if imgs else "אין רשימת קושחה מ-FortiGuard")
        mode = sec["status"].get("vdom_mode")
        names = parse.vdom_names(text)
        if mode or names:
            vd = dict(d.vdoms or {})
            if mode:
                vd["mode"] = "multi" if mode.lower().startswith("multi") else "single"
            if names:
                vd["names"] = names
            vd["at"] = now.isoformat()
            d.vdoms = vd if vd.get("mode") == "multi" or names else {}
        info = {k: v for k, v in sec["status"].items() if k not in ("model", "version", "build", "release", "serial", "hostname")}
        if len(info) > 1:
            d.info = info
        d.raw_status = ((d.raw_status or "") if d.last_status_at and d.last_status_at > now - timedelta(minutes=10) else "")[:150000] + "\n\n" + text[:150000]
        d.last_status_at = now
        log.result = f"{d.model or '?'} v{d.version or '?'}" + (f" · {' · '.join(got)}" if got else "")
    elif kind == "config":
        cfg = parse.config_body(text)
        if dev is None:
            log.ok, log.result = False, "לא נמצא מספר סידורי — הגיבוי לא נשמר"
            await db.commit()
            return {**result, "ok": False, "result": log.result}
        if not cfg.strip().startswith(("#config-version", "config ")):
            log.ok, log.result = False, f"הפלט לא נראה כמו תצורה ({len(cfg)} תווים) — הגיבוי לא נשמר"
            log.preview = cfg[:300]
            await db.commit()
            return {**result, "ok": False, "result": log.result}
        res = await store_config(db, src, dev, cfg, trigger, now)
        log.ok, log.result = res["ok"], res["result"]
        result["changed"] = res.get("changed", False)
        if not res["ok"]:
            await db.commit()
            return {**result, "ok": False, "result": log.result}
    else:   # event
        log.preview = text[:PREVIEW]
        desc = re.search(r'\blogdesc="([^"]+)"', text) or re.search(r'\bmsg="([^"]+)"', text)
        title = {"reboot": "הפיירוול אותחל", "ha": "החלפה בצמד HA", "license": "רישיון עומד לפוג"}.get(event or "") or (desc.group(1)[:200] if desc else "אירוע")
        db.add(FwEvent(company_id=src.company_id, device_id=dev.id if dev else None, kind=(event or "event")[:40], title=title,
                       details={"log": text[:4000]}, received_at=now))
        if dev:
            dev.last_event_at = now
        log.result = title
    await db.commit()
    return {**result, "result": log.result}


async def store_config(db: AsyncSession, src: FwSource, dev: FwDevice, cfg: str, trigger: Optional[str], now: datetime,
                       via: str = "webhook") -> dict:
    """A configuration of `dev` (webhook or the SFTP receiver): security checks; a backup only when it is whole and changed
    (gzip + Fernet), at most KEEP_CONFIGS versions; a change after the first one → event config_change."""
    dev.checks = parse.checks(cfg)
    dev.last_config_at = now
    sp = parse.split_vdoms(cfg)
    if sp is not None:                       # multi-VDOM: which VDOM every interface is in, and the VDOMs themselves
        names = [n for n in sp[1] if not n.startswith("vsys_")]
        dev.vdoms = {**(dev.vdoms or {}), "mode": "multi", "names": (dev.vdoms or {}).get("names") or names,
                     "interfaces": parse.interface_vdoms(cfg), "at": now.isoformat()}
    if not parse.config_complete(cfg):      # cut by the webhook size limit — never kept as a backup
        return {"ok": False, "changed": False,
                "result": (f"התצורה הגיעה חתוכה ({len(cfg) // 1024} KB) — לא נשמרה כגיבוי. "
                           "הבדיקות חושבו על החלק שהגיע; גיבוי מלא — דרך SFTP (הגדרות המודול)")}
    sha = hashlib.sha256(cfg.encode("utf-8", "replace")).hexdigest()
    last = (await db.execute(select(FwConfig).where(FwConfig.device_id == dev.id).order_by(FwConfig.id.desc()).limit(1))).scalars().first()
    if last is not None and last.sha256 == sha:
        last.last_seen_at = now
        return {"ok": True, "changed": False, "result": "התצורה לא השתנתה (הגיבוי האחרון נשאר)"}
    db.add(FwConfig(device_id=dev.id, sha256=sha, size=len(cfg), header=parse.config_header(cfg), data_enc=encrypt(cfg),
                    received_at=now, last_seen_at=now, trigger=(trigger or "schedule")[:20]))
    if last is not None and trigger == "change":
        db.add(FwEvent(company_id=src.company_id, device_id=dev.id, kind="config_change", title="התצורה שונתה", received_at=now))
    await db.flush()
    old = (await db.execute(select(FwConfig.id).where(FwConfig.device_id == dev.id).order_by(FwConfig.id.desc()).offset(KEEP_CONFIGS))).scalars().all()
    for oid in old:
        await db.delete(await db.get(FwConfig, oid))
    return {"ok": True, "changed": True,
            "result": f"גיבוי {'מלא ' if via == 'sftp' else ''}חדש נשמר ({len(cfg) // 1024} KB){' — אחרי שינוי' if trigger == 'change' else ''}"}
