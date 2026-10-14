"""
Parsing what a FortiGate sends (docs/FIREWALL.md): the text output of its CLI commands — tolerant: every part is optional,
the raw text is always kept. Formats of FortiOS 7.x:

  get system status              Version: FortiGate-60F v7.2.8,build1639,240313 (GA.M) · Serial-Number: … · Hostname: …
  get system performance status  CPU states … idle · Memory: …k total, …k used (51.6%) · Average sessions: … · Uptime: …
  get system ha status           Mode: HA A-P · Primary / Secondary serials (or standalone)
  get vpn ipsec tunnel summary   'name' 1.2.3.4:0  selectors(total,up): 1/1  rx(pkt,err): …
  get system interface physical  ==[wan1] mode / ip / status / speed
  diagnose autoupdate versions   blocks «AV Engine / ----- / Contract Expiry Date: …»
  show (configuration)           security checks of the configuration (`checks`)
"""
import re
from datetime import datetime
from typing import Optional

TOKEN_LINE = re.compile(r"^\s*(?:cloudapps-token|token)\s*[:=]\s*(\S+)\s*$", re.I)


def unwrap(body: str) -> str:
    """FortiOS puts %%results%% / %%log%% in as a JSON value: a quoted string with \\n — or an object. Plain text stays."""
    import json
    b = body.strip()
    if not b or b[0] not in '"{[':
        return body
    try:
        v = json.loads(b)
    except ValueError:
        return body
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        for k in ("output", "result", "results", "stdout", "log", "msg"):
            if isinstance(v.get(k), str):
                return v[k]
        return "\n".join(f'{k}="{val}"' for k, val in v.items())
    if isinstance(v, list):
        return "\n".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in v)
    return body


def split_token(text: str) -> tuple[Optional[str], str]:
    """The first non-empty line «cloudapps-token: …» (the generated stitch puts it there) and the rest."""
    lines = text.split("\n")
    for i, line in enumerate(lines[:5]):
        m = TOKEN_LINE.match(line)
        if m:
            return m.group(1), unwrap("\n".join(lines[i + 1:]))
        if line.strip():
            break
    return None, text


def _num(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def status(text: str) -> dict:
    out: dict = {}
    m = re.search(r"Version:\s*(Forti\S+)\s+v(\d+\.\d+\.\d+),build(\d+),?\d*\s*(?:\(([^)]*)\))?", text)
    if m:
        out.update(model=m.group(1).replace("FortiGate-", "FortiGate "), version=m.group(2), build=m.group(3), release=m.group(4))
    for key, label in (("serial", "Serial-Number"), ("hostname", "Hostname"), ("op_mode", "Operation Mode"), ("ha_mode", "Current HA mode"),
                       ("bios", "BIOS version"), ("signature", "Firmware Signature"), ("last_reboot", "Last reboot reason"),
                       ("vdom_mode", "Virtual domain configuration"), ("system_time", "System time"), ("log_disk", "Log hard disk"),
                       ("av_db", "Virus-DB"), ("ips_db", "IPS-DB"), ("app_db", "APP-DB"), ("release_info", "Release Version Information"),
                       ("security_level", "Security Level")):
        m = re.search(rf"^\s*{re.escape(label)}\s*:\s*(.+?)\s*$", text, re.M)
        if m:
            out[key] = m.group(1)
    return out


def perf(text: str) -> dict:
    out: dict = {}
    m = re.search(r"CPU states:.*?(\d+)%\s*idle", text)
    if m:
        out["cpu"] = 100 - int(m.group(1))
    m = re.search(r"Memory:\s*(\d+)k total,\s*(\d+)k used\s*\(([\d.]+)%\)", text)
    if m:
        out.update(mem_total_mb=round(int(m.group(1)) / 1024), mem_pct=_num(m.group(3)))
    m = re.search(r"Average sessions:\s*(\d+)\s*sessions", text)
    if m:
        out["sessions"] = int(m.group(1))
    m = re.search(r"Uptime:\s*(.+?)\s*$", text, re.M)
    if m:
        out["uptime"] = re.sub(r"\s+", " ", m.group(1))
        d = re.search(r"(\d+)\s*days?", m.group(1))
        out["uptime_days"] = int(d.group(1)) if d else 0
    m = re.search(r"Average network usage:\s*(\d+)\s*/\s*(\d+)\s*kbps", text)
    if m:
        out.update(net_in_kbps=int(m.group(1)), net_out_kbps=int(m.group(2)))
    return out


_SERIAL = re.compile(r"[A-Z][A-Z0-9]{9,}")


def ha(text: str) -> dict:
    """Older FortiOS: «Primary: <name>, <serial>, HA cluster index = 1»; 7.4: «Primary: <serial>, HA operating index = 0» with
    the names in the member list «<name> , <serial>, HA cluster index = 1» (a FG100F on 7.4.12, 2026-10-14)."""
    out: dict = {}
    m = re.search(r"^\s*Mode:\s*(.+?)\s*$", text, re.M)
    if m:
        out["mode"] = m.group(1)
    m = re.search(r"HA Health Status:\s*(.+?)\s*$", text, re.M)
    if m:
        out["health"] = m.group(1)
    names = {serial: name.strip() for name, serial in re.findall(r"^\s*([^,\n:]+?)\s*,\s*([A-Z][A-Z0-9]{9,})\s*,\s*HA cluster index", text, re.M)}
    members = []
    for role, a, rest in re.findall(r"^\s*(Primary|Secondary|Master|Slave)\s*:\s*([^,\n]+?)\s*,\s*([^\n]*)$", text, re.M):
        b = rest.split(",")[0].strip()
        if _SERIAL.fullmatch(a.strip()):
            serial, name = a.strip(), names.get(a.strip(), a.strip())
        else:
            serial, name = b, a.strip()
        members.append({"role": "primary" if role in ("Primary", "Master") else "secondary", "name": name, "serial": serial})
    if members:
        out["members"] = members
    return out


def vpn(text: str) -> list[dict]:
    """The tunnels; on a multi-VDOM FortiGate each VDOM's list follows its «Current virtual domain: <name>» (cli.parts)."""
    chunks = re.split(r"^\s*Current virtual domain:\s*(\S+)\s*$", text, flags=re.M)
    out = _vpn(chunks[0])
    for i in range(1, len(chunks) - 1, 2):
        out += [{**t, "vdom": chunks[i]} for t in _vpn(chunks[i + 1])]
    return out


def vdom_names(text: str) -> list[str]:
    """«diagnose sys vd list»: name=root/root … — the VDOMs (FortiOS's own vsys_* left out)."""
    out = []
    for n in re.findall(r"^name=([^/\s]+)/", text, re.M):
        if not n.startswith("vsys_") and n not in out:
            out.append(n)
    return out


def _vpn(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"^'([^']+)'\s+(\S+?):\d+\s+selectors\(total,up\):\s*(\d+)/(\d+)(?:\s+rx\(pkt,err\):\s*(\d+)/(\d+))?(?:\s+tx\(pkt,err\):\s*(\d+)/(\d+))?", text, re.M):
        total, up = int(m.group(3)), int(m.group(4))
        out.append({"name": m.group(1), "remote": m.group(2), "selectors": total, "up": up, "status": "up" if up and up >= total else "partial" if up else "down",
                    "rx": int(m.group(5) or 0), "tx": int(m.group(7) or 0)})
    return out


def interfaces(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"==\s*\[([^\]]+)\]\s*\n((?:[ \t]+(?!==)\S.*\n?)*)", text):
        body = m.group(2)
        item = {"name": m.group(1).strip()}
        for k in ("mode", "ip", "status", "speed"):
            f = re.search(rf"^\s*{k}:\s*(.+?)\s*$", body, re.M)
            if f:
                item[k] = f.group(1)
        if item["name"] in ("onboard",) or len(item) == 1:
            continue
        ip = (item.get("ip") or "").split()
        item["ip"] = ip[0] if ip and ip[0] != "0.0.0.0" else None
        out.append(item)
    return out


def licenses(text: str) -> list[dict]:
    """«diagnose autoupdate versions»: every block with its contract expiry date."""
    out = []
    for m in re.finditer(r"^([^\n]+)\n-{3,}\n(.*?)(?=\n\n[^\n]+\n-{3,}\n|\Z)", text, re.M | re.S):
        name, body = m.group(1).strip(), m.group(2)
        exp = re.search(r"Contract Expiry Date:\s*(.+?)\s*$", body, re.M)
        ver = re.search(r"^Version:\s*(.+?)\s*$", body, re.M)
        if not exp:
            continue
        out.append({"name": name, "version": ver.group(1) if ver else None, "expires_text": exp.group(1), "expires": _date(exp.group(1))})
    seen, uniq = set(), []
    for l in out:                 # the same contract is printed for many databases — one row per service and date
        key = (l["name"].split()[0], l["expires"])
        if key not in seen:
            seen.add(key)
            uniq.append(l)
    return uniq


def _date(s: str) -> Optional[str]:
    s = s.strip()
    for fmt in ("%a %b %d %Y", "%a %b %d %H:%M:%S %Y", "%Y-%m-%d", "%b %d %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def config_body(text: str) -> str:
    """The configuration itself: from «#config-version» or the first «config …» line (the stitch also prints a status first)."""
    m = re.search(r"^#config-version=.*$", text, re.M) or re.search(r"^config \S", text, re.M)
    return text[m.start():] if m else text


def config_header(text: str) -> Optional[str]:
    m = re.search(r"^#config-version=(.+)$", text, re.M)
    return m.group(1)[:250] if m else None


def _blocks(cfg: str, section: str) -> list[tuple[str, str]]:
    """The «edit» entries of one «config <section>» (top level): [(name, body)]."""
    m = re.search(rf"^config {re.escape(section)}\n(.*?)^end$", cfg, re.M | re.S)
    if not m:
        return []
    return [(e.group(1), e.group(2)) for e in re.finditer(r'^\s*edit "?([^"\n]+)"?\n(.*?)^\s*next$', m.group(1), re.M | re.S)]


def _set(body: str, key: str) -> Optional[str]:
    m = re.search(rf"^\s*set {re.escape(key)} (.+)$", body, re.M)
    return m.group(1).strip().strip('"') if m else None


def split_vdoms(cfg: str) -> Optional[tuple[str, dict]]:
    """A multi-VDOM configuration (header vdom=1: «config global … end», then «config vdom / edit <name> … next … end»)
    → (the global part, {vdom: its part}), each re-based so its sections start at the line start; None = one VDOM.
    Only «config» / «end» lines count for the nesting, so it works with or without indentation."""
    import textwrap
    lines = cfg.split("\n")
    if not any(l.strip() == "config global" for l in lines) or not any(l.strip() == "config vdom" for l in lines):
        return None
    depth, mode, cur = 0, None, None
    glob: list = []
    vds: dict = {}
    for line in lines:
        st = line.strip()
        if depth == 0:
            if st in ("config global", "config vdom"):
                mode, cur, depth = st.split()[1], None, 1
            elif st.startswith("config "):
                mode, depth = None, 1
            continue
        if depth == 1 and st == "end":
            depth, mode, cur = 0, None, None
            continue
        if mode == "vdom" and depth == 1:
            if st.startswith("edit "):
                cur = st[5:].strip().strip('"')
                vds.setdefault(cur, [])
                continue
            if st == "next":
                cur = None
                continue
        if st.startswith("config "):
            depth += 1
        elif st == "end":
            depth -= 1
        if mode == "global":
            glob.append(line)
        elif mode == "vdom" and cur:
            vds[cur].append(line)
    return textwrap.dedent("\n".join(glob)), {k: textwrap.dedent("\n".join(v)) for k, v in vds.items()}


def interface_vdoms(cfg: str) -> dict:
    """{interface: vdom} from «config system interface» (in the global part of a multi-VDOM configuration)."""
    sp = split_vdoms(cfg)
    if sp is None:
        return {}
    return {n: (_set(b, "vdom") or "") for n, b in _blocks(sp[0], "system interface") if _set(b, "vdom")}


def checks(cfg: str) -> list[dict]:
    """Security checks; a multi-VDOM configuration: the global part (interfaces, admins, global settings) and every VDOM
    (policies, VIPs, SSL-VPN) — the findings of a VDOM carry its name."""
    sp = split_vdoms(cfg)
    if sp is None:
        return _checks(cfg)
    glob, vds = sp
    out = _checks(glob)
    for name, text in vds.items():
        if text.strip():
            out += [{**c, "key": f"{name}:{c['key']}", "title": f"{c['title']} · VDOM {name}", "vdom": name} for c in _checks(text)]
    return out


def _checks(cfg: str) -> list[dict]:
    """Security checks of the configuration (read from the text, nothing is changed). Each: key, severity, title, detail."""
    out = []
    ifaces = _blocks(cfg, "system interface")
    wan = {n for n, b in ifaces if (_set(b, "role") or "") == "wan" or n.startswith("wan")}
    for n, b in ifaces:
        acc = set((_set(b, "allowaccess") or "").split())
        if n in wan:
            bad = acc & {"http", "https", "ssh", "telnet", "snmp", "fgfm"} - {"fgfm"}
            if bad:
                out.append({"key": f"wan_admin:{n}", "severity": "high", "title": f"ניהול פתוח מהאינטרנט בממשק {n}",
                            "detail": f"allowaccess: {' '.join(sorted(bad))} — ממשק הניהול של FortiGate הוא יעד תקיפה נפוץ"})
        if {"http", "telnet"} & acc:
            out.append({"key": f"cleartext:{n}", "severity": "medium", "title": f"גישת ניהול לא מוצפנת (HTTP / Telnet) בממשק {n}", "detail": ""})
    for n, b in _blocks(cfg, "system admin"):
        trusted = re.search(r"^\s*set trusthost\d+ ", b, re.M)
        twofa = _set(b, "two-factor")
        if not trusted:
            out.append({"key": f"admin_trust:{n}", "severity": "medium", "title": f"מנהל «{n}» בלי Trusted hosts", "detail": "אפשר להתחבר אליו מכל כתובת"})
        if not twofa or twofa == "disable":
            out.append({"key": f"admin_2fa:{n}", "severity": "medium", "title": f"מנהל «{n}» בלי אימות דו-שלבי", "detail": ""})
        if n == "admin":
            out.append({"key": "admin_default", "severity": "low", "title": "שם המשתמש «admin» בשימוש", "detail": "שם ברירת המחדל — היעד הראשון של ניחוש סיסמאות"})
    m = re.search(r"^config vpn ssl settings\n(.*?)^end$", cfg, re.M | re.S)
    if m and (_set(m.group(1), "status") != "disable") and re.search(r"set source-interface", m.group(1)):
        out.append({"key": "sslvpn", "severity": "medium", "title": "SSL-VPN פעיל", "detail": "SSL-VPN היה יעד לפרצות חמורות רבות — לעדכן קושחה, להגביל ולשקול IPsec / ZTNA"})
    for n, b in _blocks(cfg, "firewall policy"):
        if (_set(b, "action") == "accept" and _set(b, "srcaddr") == "all" and _set(b, "dstaddr") == "all"
                and (_set(b, "service") or "") in ("ALL", "\"ALL\"") and (_set(b, "status") != "disable")):
            out.append({"key": f"any_any:{n}", "severity": "medium", "title": f"מדיניות {n} מתירה הכול (all → all, ALL)",
                        "detail": f"{_set(b, 'name') or ''} {_set(b, 'srcintf') or ''} → {_set(b, 'dstintf') or ''}".strip()})
    vips = _blocks(cfg, "firewall vip")
    if vips:
        out.append({"key": "vips", "severity": "info", "title": f"{len(vips)} פורטים / שירותים פתוחים לאינטרנט (VIP)",
                    "detail": ", ".join(f"{n} → {_set(b, 'mappedip') or ''}{(':' + _set(b, 'mappedport')) if _set(b, 'mappedport') else ''}" for n, b in vips[:15])})
    g = re.search(r"^config system global\n(.*?)^end$", cfg, re.M | re.S)
    if g:
        port = _set(g.group(1), "admin-sport")
        if port in (None, "443"):
            out.append({"key": "admin_port", "severity": "low", "title": "ממשק הניהול על הפורט הרגיל 443", "detail": "פורט אחר מקטין סריקות אוטומטיות"})
        if (_set(g.group(1), "admin-lockout-threshold") or "3") in ("0",):
            out.append({"key": "lockout", "severity": "medium", "title": "אין נעילה אחרי ניסיונות כניסה כושלים", "detail": ""})
    return out


def sections(text: str) -> dict:
    """Everything a status push can carry."""
    return {"status": status(text), "perf": perf(text), "ha": ha(text), "vpn": vpn(text), "interfaces": interfaces(text), "licenses": licenses(text)}


def config_complete(cfg: str) -> bool:
    """A whole configuration ends with the «end» of its last section; a body cut by the webhook limit stops in the middle."""
    lines = [l for l in cfg.rstrip().split("\n") if l.strip()]
    return bool(lines) and lines[-1].strip() == "end" and cfg.count("\nconfig ") <= cfg.count("\nend") + 1


OFFER_CMDS = ("forticldd", "fdsm")
# `diagnose fdsm image-list` (seen on a FGT60F, FortiOS 7.4.12, 2026-10-10):
#   07006000FIMG0024206007<TAB>v7.6 MR6-GA-M P7 b3704 (upgrade)      → 7.6.7, Mature, build 3704
#   07004000FIMG0024204000<TAB>v7.4 MR4-GA-F b2360 (downgrade)       → 7.4.0 (no «P» = patch 0), Feature
#   06004000FIMG0024204009<TAB>v6.4 MR4-GA- P9 b1966 (downgrade)     → old images carry no M / F
_FDSM = re.compile(r"\bv(\d+)\.(\d+)\s+(?:MR\d+-)?GA-?([MF]?)\s+(?:P(\d+)\s+)?b(\d+)\s*(?:\((upgrade|downgrade)\))?", re.I)
_VER = re.compile(r"(?<![\d.])v?(\d)\.(\d{1,2})\.(\d{1,2})(?!\d|\.\d)")


def offered(text: str) -> list[dict]:
    """The FortiOS images FortiGuard offers this FortiGate (cli.STATUS_PARTS["firmware"]: `diagnose test application forticldd 14`,
    `diagnose fdsm image-list`). The exact layout of these outputs is not documented, so every line with a FortiOS version
    (5.x – 9.x, not an IP / a signature number) counts: {version, build, type M|F|None, upgrade True|False|None}."""
    out: dict[str, dict] = {}
    for line in text.splitlines():
        m = _FDSM.search(line)
        if m:
            v = f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(4) or 0)}"
            out.setdefault(v, {"version": v, "build": m.group(5), "type": (m.group(3) or "").upper() or None,
                               "upgrade": None if not m.group(6) else m.group(6).lower() == "upgrade"})
            continue
        low = line.lower()
        if any(c in low for c in OFFER_CMDS) and ("diag" in low or "#" in line):
            continue                                 # the echoed command line
        if re.search(r"serial-number|\bversion:\s*fortigate", low):
            continue                                 # the serial line / the device's own version
        for m in _VER.finditer(line):
            if not 5 <= int(m.group(1)) <= 9:
                continue
            v = f"{m.group(1)}.{m.group(2)}.{m.group(3)}"
            b = re.search(r"(?:build|\bb)\s*0*(\d{2,5})", line[m.end():] + " " + line[:m.start()], re.I)
            t = "M" if "mature" in low or re.search(r"\bGA\.M\b|\(M\)", line) else \
                "F" if "feature" in low or re.search(r"\bGA\.F\b|\(F\)", line) else None
            up = True if "upgrade" in low else False if "downgrade" in low else None
            cur = out.get(v) or {"version": v, "build": None, "type": None, "upgrade": None}
            cur["build"] = cur["build"] or (b.group(1) if b else None)
            cur["type"] = cur["type"] or t
            cur["upgrade"] = cur["upgrade"] if cur["upgrade"] is not None else up
            out[v] = cur
    return sorted(out.values(), key=lambda x: tuple(int(p) for p in x["version"].split(".")), reverse=True)
