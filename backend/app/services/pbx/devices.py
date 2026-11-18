"""What the portal can tell about a registered device and its address (owner 2026-11-18): the «שלוחות» tab and «our address was banned».

Everything comes from what the PBX already gives read-only — the `status` registrations (IP, User-Agent, expiry; the helper drops the port),
the portal's own MAC list (`pbx_phones`) and the history of where each number registered from (`pbx_reg_seen`). Nothing here calls the PBX.

  parse_agent(ua)      the User-Agent → kind (desk / mobile / desktop / softphone / other), brand, model, app, version, MAC, device name, OS
  ip_kind(ip, ours)    our address (a label) / an internal address / the internet
  our_addresses(...)   the addresses that are «ours»: the owner's list (security settings `known_ips`) + where our numbers registered from lately
"""
import ipaddress
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pbx import PbxRegSeen

RECENT_DAYS = 14                     # an address our numbers registered from in this time counts as ours
_MAC = re.compile(r"\b([0-9a-fA-F]{12})\b")
_LINPHONE = re.compile(r"^(Linphone[\w\- ]*?)/([\w.\-]+)\s*(?:\(([^)]*)\))?\s*(.*)$", re.IGNORECASE)
_SLASH = re.compile(r"^([A-Za-z][\w\- .]*?)/([\w.\-]+)\s*(?:\(([^)]*)\))?\s*(.*)$")
_DESK_BRANDS = ("ALE", "Alcatel", "Yealink", "Grandstream", "Fanvil", "Snom", "Polycom", "Cisco", "Gigaset", "Panasonic", "Htek", "Akuvox")
_OS = re.compile(r"\b(windows|win32|win64|macos|mac os|darwin|linux|ubuntu|debian|fedora|android|ios|ipados)\b[/ ]?([\w.]*)", re.IGNORECASE)
KIND_LABEL = {"desk": "טלפון שולחני", "mobile": "אפליקציה בנייד", "desktop": "אפליקציה במחשב", "softphone": "תוכנה במחשב", "other": "מכשיר אחר"}


def parse_agent(ua: Optional[str]) -> dict:
    """«ALE M7 2.14.26.000.2646 3c28a620dc74» → desk / ALE / M7 / 2.14.26.000.2646 / MAC; «Linphone-Desktop/5.2.6 (alex-pc) windows/10 Qt/5.15»
    → desktop / Linphone / 5.2.6 / device «alex-pc» / OS «windows 10». Unknown agents keep the text only."""
    ua = (ua or "").strip()[:200]
    out = {"kind": "other", "brand": "", "model": "", "app": "", "version": "", "mac": "", "device_name": "", "os": "", "agent": ua}
    if not ua:
        return out
    m = _MAC.search(ua)
    if m and not re.fullmatch(r"\d{12}", m.group(1)):
        out["mac"] = m.group(1).lower()
    os_m = _OS.search(ua)
    if os_m:
        out["os"] = (os_m.group(1) + (" " + os_m.group(2) if os_m.group(2) else "")).strip()
    lin = _LINPHONE.match(ua)
    if lin:
        app, ver, dev, rest = lin.groups()
        low = app.lower()
        out.update(brand="Linphone", app=app, version=ver, device_name=(dev or "").strip())
        mobile = any(x in low for x in ("android", "ios", "iphone")) or re.search(r"\b(android|ios)\b", rest or "", re.IGNORECASE)
        out["kind"] = "mobile" if mobile else "desktop"
        if mobile and not out["os"]:
            out["os"] = "Android" if "android" in low else "iOS"
        return out
    words = ua.split()
    if words and "-" in words[0] and any(words[0].lower().startswith(b.lower() + "-") for b in _DESK_BRANDS):
        words = words[0].split("-", 1) + words[1:]                                    # «ALE-M7» → ALE / M7
    first = words[0] if words else ""
    if any(first.lower().startswith(b.lower()) for b in _DESK_BRANDS):
        out.update(kind="desk", brand=first)
        if len(words) > 1:
            out["model"] = words[1]
        ver = next((w for w in words[2:] if re.match(r"^\d+(\.\d+)+", w)), "")
        out["version"] = ver
        return out
    sl = _SLASH.match(ua)
    if sl:
        app, ver, dev, _rest = sl.groups()
        out.update(kind="softphone", app=app.strip(), brand=app.strip().split()[0], version=ver, device_name=(dev or "").strip() if dev and len(dev) < 60 else "")
        if re.search(r"android|iphone|ios", ua, re.IGNORECASE):
            out["kind"] = "mobile"
        return out
    if first in ("Z", "Zoiper"):
        out.update(kind="softphone", brand="Zoiper", app="Zoiper", version=words[1] if len(words) > 1 else "")
    return out


def _net(v: str):
    try:
        return ipaddress.ip_network(v.strip(), strict=False)
    except ValueError:
        return None


def ip_kind(ip: Optional[str], ours: dict) -> dict:
    """{kind: ours / internal / internet, label}. `ours` = {ip or CIDR: label} (our_addresses)."""
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return {"kind": "unknown", "label": ""}
    for k, label in ours.items():
        n = _net(k)
        if n is not None and a in n:
            return {"kind": "ours", "label": label}
    if a.is_private or a.is_loopback or a.is_link_local:
        return {"kind": "internal", "label": "רשת פנימית"}
    return {"kind": "internet", "label": "אינטרנט"}


def normalize_known(raw) -> list[dict]:
    """The owner's addresses (security settings `known_ips`): [{ip: an address or a CIDR, label}] — at most 20, valid networks only."""
    out, seen = [], set()
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict):
            continue
        n = _net(str(r.get("ip") or ""))
        if n is None or str(n) in seen or len(out) >= 20:
            continue
        seen.add(str(n))
        ip = str(n.network_address) if n.num_addresses == 1 else str(n)
        out.append({"ip": ip, "label": re.sub(r"\s+", " ", str(r.get("label") or "")).strip()[:40] or "כתובת שלנו"})
    return out


async def our_addresses(db: AsyncSession, cfg: dict, now: Optional[datetime] = None) -> dict:
    """{ip or CIDR: label}: the owner's list first, then every address one of our numbers registered from in RECENT_DAYS days."""
    now = now or datetime.now(timezone.utc)
    ours = {k["ip"]: k["label"] for k in cfg.get("known_ips") or []}
    rows = (await db.execute(select(PbxRegSeen.ip, PbxRegSeen.ext).where(PbxRegSeen.last_seen >= now - timedelta(days=RECENT_DAYS)))).all()
    exts: dict[str, set] = {}
    for ip, ext in rows:
        exts.setdefault(ip, set()).add(ext)
    for ip, es in exts.items():
        if ip_kind(ip, {k: v for k, v in ours.items()})["kind"] != "ours":
            ours[ip] = "נרשמו ממנה " + ", ".join(sorted(es)[:5])
    return ours
