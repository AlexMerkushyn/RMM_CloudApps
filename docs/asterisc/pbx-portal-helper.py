#!/usr/bin/python3 -I
# pbx-portal-helper — narrow provisioning API of the serviceSupport portal on the PBX (contract pbx-portal/1, 08.11.2026).
# Runs as root via sudo for user portalprov (ssh forced command). One JSON request on stdin -> one JSON answer on stdout.
# Touches only provisioning: /etc/ale-prov (phones.csv, common.xml, tls/), /var/www/ale-prov (via ale-prov-gen),
# Linphone one-time links (via linphone-link). No routes, trunks, dialplan, SQL from input, or shell.
# The only FreePBX write (v2, 09.11.2026, owner decision): ext.rotate_secret changes the SIP secret of one extension through the
# BMO API (pbx-portal-setsecret: getDevice -> delDevice(edit) -> addDevice(edit)) + `fwconsole reload`.
# v4 (11.11.2026): security.status — read-only security snapshot (fail2ban, listening ports, config hashes without secret fields,
# admins, sshd policy, versions, last backup). Changes nothing.
# v5 (11.11.2026, stage C step C1): restrictions.get (routes / trunks / PIN sets / extensions, read only) and change.list
# (journal of portal changes, empty until C2). Changes nothing.
# v6 (12.11.2026, stage C step C2, owner decision 11.11): route.patterns.set, trunk.maxchans.set, ext.max_contacts.set with
# preview (dry_run, default true), snapshot, journal (change.list / change.get) and change.rollback; verified after reload, auto-undo.
# v7 (12.11.2026, stage C steps C3 + C4, owner decision 12.11): pin.add / pin.clear (PIN values are never written anywhere: only their
# number), fail2ban.set (keys of one jail section in jail.d/zz-pbx-hardening.local) / fail2ban.unban, lockdown ("red button": the
# dialplan file /etc/asterisk/pbx-portal-lockdown.conf, #tryinclude'd from extensions_custom.conf; FreePBX routes are not touched).
# v8 (18.11.2026, PROMPT_PBX_AGENT_2026-11-18 items 2-3, read only): security.status.firewall (INPUT policy, FreePBX Firewall module state,
# addresses blocked besides fail2ban); status.registrations[].contacts[] + port, status, rtt_ms (qualify). Only new keys; old ones unchanged.
# v9 (19.11.2026, PROMPT_PBX_AGENT_2026-11-19_DIAL_CID part A, owner decision 19.11): call.originate — rings the extension's phone (one
# registered contact or all), and when it is answered dials the number from from-internal exactly as if typed on that phone (same routes,
# PINs, outbound CID, restrictions). Mechanism: an Asterisk call file (pbx_spool), no AMI user, no FreePBX / dialplan change.
# Never prints or logs secrets: SIP passwords, the M7 admin password, Linphone links/tokens, private keys, XML/PEM bodies, PIN values.
import datetime, fcntl, hashlib, sqlite3, glob, gzip, ipaddress, json, os, re, secrets, shutil, signal, string, subprocess, sys, tempfile, time
import xml.etree.ElementTree as ET

VERSION = 9
CONTRACT = "pbx-portal/1"
MAX_IN = 300 * 1024
MAX_XML = 256 * 1024
MAX_PEM = 64 * 1024
MAX_PHONES = 300
MAX_REMOVALS = 3
LINK_LIMIT = 10                      # Linphone links per hour, all extensions together
PROV = "/etc/ale-prov"
PHONES = PROV + "/phones.csv"
COMMON = PROV + "/common.xml"
WWW = "/var/www/ale-prov"
GEN = "/usr/local/sbin/ale-prov-gen"
LINK = "/usr/local/sbin/linphone-link"
TLS = PROV + "/tls"
FULLCHAIN = TLS + "/fullchain.pem"
KEY = TLS + "/privkey.pem"
NEWKEY = TLS + "/privkey.pem.new"
CN = "pbx.cloudapps.co.il"
ACCESS = "/var/log/apache2/ale-prov-access.log"
LOG = "/var/log/pbx-portal-helper.log"
LOCK = "/run/lock/pbx-portal-helper.lock"
STATE = "/var/lib/pbx-portal-helper"
RATE = STATE + "/linphone-rate.json"
ROTATE_RATE = STATE + "/rotate-rate.json"
ROTATE_LIMIT = 10                    # ext.rotate_secret per hour, all extensions together
SETSECRET = "/usr/local/sbin/pbx-portal-setsecret"
ADMIN_PWD = PROV + "/admin.pwd"      # the one M7 admin password (root 600); ale-prov-gen puts it into every phone file
SECRET_LEN = 32                      # = FreePBX SIPSECRETSIZE
UNPROTECT = "/usr/local/sbin/pbx-portal-unprotect"     # v3: fail2ban protection of the phone's address during rotate (root only)
PROTECT_DIR = STATE + "/protect"
NOTIFY_TYPE = "ale-check-sync"                         # [ale-check-sync] in /etc/asterisk/sip_notify_custom.conf (Event: check-sync;reboot=false)
NOTIFY_CONF = "/etc/asterisk/sip_notify_custom.conf"
CA = "/etc/ssl/certs/ca-certificates.crt"
SEC_RATE = STATE + "/security-rate"            # v4: security.status at most once per SEC_RATE_S
SEC_RATE_S = 20
SEC_MAX = 200                                  # every list in security.status is capped
F2B_DB = "/var/lib/fail2ban/fail2ban.sqlite3"
RESTR_RATE = STATE + "/restrictions-rate"      # v5: restrictions.get at most once per RESTR_RATE_S
RESTR_RATE_S = 5
RESTR_MAX_BYTES = 64 * 1024
CHANGES_DIR = STATE + "/changes"              # v5: journal of portal changes (written from step C2)
CHANGES_INDEX = CHANGES_DIR + "/index.jsonl"  # one JSON object per line, oldest first
BACKUP_GLOB = "/var/spool/asterisk/backup/**/*.tar.gz"
SPOOL_OUT = "/var/spool/asterisk/outgoing"     # v9: call.originate (pbx_spool picks a file up on rename)
SPOOL_TMP = "/var/spool/asterisk/tmp"         # same filesystem as SPOOL_OUT, for an atomic rename
DIAL_RATE = STATE + "/dial-rate.json"         # v9: call.originate, all extensions together, sliding hour
DIAL_LIMIT = 60
DIAL_RING_S = 30                              # how long the user's phone rings; not answered = nothing is dialled
DIAL_NAME = "התקשרות"                          # caller name on the user's phone; the number = the number to be dialled
EMERGENCY = {"100", "101", "102", "103", "104", "112", "911"}
ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "HOME": "/root"}
# keys that are personal/secret or written by ale-prov-gen itself: never part of the common template
DROP_IDS = {"Account1RegName", "Account1DisplayName", "Account1UserName", "Account1Label", "Account1Server1Address",
            "Account1Server1Port", "Account1Password", "SipAdminPwd", "Account1Enable", "Account1Server1Transport"}
DROP_RE = re.compile(r"(?i)password|pwd|^DeviceProvision|^Account1Auth")


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(code)
        self.code, self.msg = code, msg


def now_iso(ts=None):
    d = datetime.datetime.fromtimestamp(ts) if ts is not None else datetime.datetime.now()
    return d.astimezone().isoformat(timespec="seconds")


def run(cmd, timeout=15, input=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV, input=input)
    except subprocess.TimeoutExpired:
        raise Err("internal", "timeout")


def log(op, result, detail=""):
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(f"{now_iso()} op={op} result={result}{(' ' + detail) if detail else ''}\n")


def lock(wait=0):
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    end = time.time() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.time() >= end:
                os.close(fd)
                raise Err("locked", "another change is in progress, retry later")
            time.sleep(0.5)


def backup(op, files=(), www=False):
    base = f"/root/backup-portal-{op}-{time.strftime('%Y%m%d-%H%M%S')}"
    d, n = base, 1
    while os.path.exists(d):
        n += 1
        d = f"{base}-{n}"
    os.makedirs(d, mode=0o700)
    for p in files:
        if os.path.exists(p):
            shutil.copy2(p, d)
    if www:
        os.makedirs(d + "/www", mode=0o700)
        for p in glob.glob(WWW + "/config*.xml"):
            shutil.copy2(p, d + "/www")
    return d


def atomic_write(path, data, mode, group=None):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".portal.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.chmod(tmp, mode)
        if group is not None:
            shutil.chown(tmp, "root", group)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def norm_mac(s):
    if not isinstance(s, str):
        return None
    m = re.sub(r"[\s:.\-]", "", s).lower()
    return m if re.fullmatch(r"[0-9a-f]{12}", m) else None


def colon_mac(m):
    return ":".join(m[i:i + 2] for i in range(0, 12, 2))


# ---------- FreePBX (read only) ----------
def extensions():
    """[(ext, name)] for extensions that have a SIP secret — the same rows ale-prov-gen / linphone-link use."""
    r = run(["mysql", "asterisk", "-N", "-B", "-e",
             "SELECT d.id, d.description FROM devices d JOIN sip s ON s.id = d.id AND s.keyword = 'secret' "
             "AND s.data <> '' ORDER BY CAST(d.id AS UNSIGNED), d.id"])
    if r.returncode != 0:
        raise Err("internal", "cannot read the extension list")
    out = []
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if parts and re.fullmatch(r"[0-9]{2,8}", parts[0]):
            out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out


# ---------- phones.csv ----------
def read_phones():
    rows, notes = [], {}
    if not os.path.exists(PHONES):
        return rows, notes
    with open(PHONES, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = [p.strip() for p in s.split(",")]
            mac = norm_mac(parts[0])
            if not mac:
                continue
            rows.append({"mac": mac, "ext": parts[1] if len(parts) > 1 else ""})
            if len(parts) > 2 and ",".join(parts[2:]).strip():
                notes[mac] = ",".join(parts[2:]).strip()
    return rows, notes


def write_phones(rows, notes):
    lines = ["# MAC-адрес телефона,внутренний номер[,комментарий]   (MAC с двоеточиями или без, регистр не важен)",
             "# пример: 3c:28:a6:xx:xx:xx,201",
             f"# файл ведёт портал через pbx-portal-helper (phones.put), {now_iso()}"]
    for r in rows:
        note = notes.get(r["mac"])
        lines.append(f"{colon_mac(r['mac'])},{r['ext']}" + (f",{note}" if note else ""))
    atomic_write(PHONES, "\n".join(lines) + "\n", 0o600)


def generate(timeout=50):
    """Runs ale-prov-gen. Returns (files, last_line, skipped[{mac, reason}]) or raises gen_failed."""
    r = run([GEN], timeout=timeout)
    out = r.stdout.strip().splitlines()
    last = out[-1] if out else ""
    m = re.search(r"config\.xml \+ (\d+) phone file", last)
    if r.returncode != 0 or not m:
        raise Err("gen_failed", "the provisioning generator failed")
    skipped = []
    for line in r.stderr.splitlines():
        sm = re.match(r"skip:? ?([0-9a-f]{12})?:? ?(.*)$", line.strip())
        if sm and sm.group(1):
            skipped.append({"mac": sm.group(1), "reason": sm.group(2).strip() or "skipped by generator"})
    return int(m.group(1)), last, skipped


def generate_or_restore(bdir, restore):
    try:
        return generate()
    except Err:
        for name, dst in restore:
            src = os.path.join(bdir, name)
            if os.path.exists(src):
                shutil.copy2(src, dst)
        try:
            generate()
        except Err:
            pass
        raise


# ---------- access log ----------
LOG_RE = re.compile(r'^\S+ \S+ \S+ \[([^\]]+)\] "(?:GET|HEAD) /config\.([0-9A-Fa-f]{12})\.xml[^"]*" (\d{3}) ')


def access_events(max_age_days=15):
    files = [ACCESS] + sorted(glob.glob(ACCESS + "-*"))
    cutoff = time.time() - max_age_days * 86400
    for p in files:
        try:
            if os.path.getmtime(p) < cutoff:
                continue
            op = gzip.open if p.endswith(".gz") else open
            with op(p, "rt", encoding="utf-8", errors="replace") as f:
                for line in f:
                    m = LOG_RE.match(line)
                    if not m:
                        continue
                    try:
                        ts = datetime.datetime.strptime(m.group(1), "%d/%b/%Y:%H:%M:%S %z").timestamp()
                    except ValueError:
                        continue
                    yield ts, m.group(2).lower(), int(m.group(3))
        except OSError:
            continue


# ---------- certificates ----------
def cert_info(path):
    r = run(["openssl", "x509", "-in", path, "-noout", "-subject", "-issuer", "-enddate", "-nameopt", "RFC2253"])
    if r.returncode != 0:
        raise Err("internal", "cannot read the certificate")
    info = {}
    for line in r.stdout.splitlines():
        k, _, v = line.partition("=")
        info[k.strip()] = v.strip()
    cn = re.search(r"(?:^|,)CN=([^,]+)", info.get("subject", ""))
    na = datetime.datetime.strptime(info["notAfter"], "%b %d %H:%M:%S %Y GMT")
    return {"cn": cn.group(1) if cn else "", "not_after": na.strftime("%Y-%m-%d"), "issuer": info.get("issuer", "")}


PEM_RE = re.compile(r"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+?-----END CERTIFICATE-----")


def served_not_after():
    r = run(["openssl", "s_client", "-connect", "127.0.0.1:8443", "-servername", CN], timeout=10, input="")
    m = PEM_RE.search(r.stdout or "")
    if not m:
        return None
    r2 = run(["openssl", "x509", "-noout", "-enddate"], input=m.group(0) + "\n")
    v = r2.stdout.strip().partition("=")[2]
    return datetime.datetime.strptime(v, "%b %d %H:%M:%S %Y GMT").strftime("%Y-%m-%d") if v else None


# ---------- operations ----------
def contacts_db(ext=None):
    """[{ext, key, ip, user_agent, expiration_time}] from astdb registrar/contact. ip = contact URI host = packet source (rewrite_contact)."""
    out = []
    r = run(["asterisk", "-rx", "database show registrar/contact"])
    for line in r.stdout.splitlines():
        m = re.match(r"^/registrar/contact/([^;\s]+);@(\S+?)\s*:\s*(\{.*\})\s*$", line)
        if not m or (ext is not None and m.group(1) != ext):
            continue
        try:
            d = json.loads(m.group(3))
        except ValueError:
            continue
        host = str(d.get("uri", "")).split("@", 1)[-1].split(";", 1)[0].split(">", 1)[0]
        ip = host[1:host.find("]")] if host.startswith("[") else (host.rsplit(":", 1)[0] if host.count(":") == 1 else host)
        pm = re.search(r"\]:(\d{1,5})$", host) if host.startswith("[") else (re.search(r":(\d{1,5})$", host) if host.count(":") == 1 else None)
        port = int(pm.group(1)) if pm and 0 < int(pm.group(1)) < 65536 else None   # v8
        try:
            ip = str(ipaddress.ip_address(ip))
        except ValueError:
            ip = None
        try:
            exp = int(d.get("expiration_time", 0))
        except (TypeError, ValueError):
            exp = 0
        out.append({"ext": m.group(1), "key": m.group(2), "ip": ip, "user_agent": str(d.get("user_agent", ""))[:200], "expiration_time": exp,
                    "port": port})
    return out


def contacts_qualify():
    """v8: {(aor, hash10): (status, rtt_ms)} from `pjsip show contacts` (the Hash column = first 10 chars of the astdb contact key)."""
    out = {}
    r = run(["asterisk", "-rx", "pjsip show contacts"], timeout=10)
    for line in r.stdout.splitlines():
        m = re.match(r"^\s*Contact:\s+([^/\s]+)/\S+\s+([0-9a-f]{10})\s+(\S+)\s+(\S+)\s*$", line)
        if not m:
            continue
        st = {"Avail": "Avail", "Unavail": "Unavail", "Unknown": "Unknown", "NonQual": "Unknown", "Created": "Unknown", "Removed": "Unavail"}.get(m.group(3), "Unknown")
        try:
            rtt = round(float(m.group(4)), 1)
            rtt = rtt if rtt == rtt and rtt >= 0 else None          # nan -> None
        except ValueError:
            rtt = None
        out[(m.group(1), m.group(2))] = (st, rtt if st == "Avail" else None)
    return out


def op_status(a):
    phones, _ = read_phones()
    known = {p["mac"] for p in phones}
    unknown, last_fetch = {}, {}
    day_ago = time.time() - 86400
    for ts, mac, code in access_events():
        if code in (200, 304):
            if ts > last_fetch.get(mac, 0):
                last_fetch[mac] = ts
        elif code == 404 and ts >= day_ago and mac not in known:
            u = unknown.setdefault(mac, {"mac": mac, "last_seen": 0, "requests": 0})
            u["requests"] += 1
            u["last_seen"] = max(u["last_seen"], ts)
    unknown_list = [dict(u, last_seen=now_iso(u["last_seen"])) for u in sorted(unknown.values(), key=lambda x: -x["last_seen"])]

    exts = [e for e, _ in extensions()]
    contacts = {e: [] for e in exts}
    try:
        qual = contacts_qualify()
    except Err:
        qual = {}
    for c in contacts_db():                     # v3: astdb, full records (the CLI table truncates long contact URIs -> empty fields in v1/v2)
        if c["ext"] in contacts:
            st, rtt = qual.get((c["ext"], c["key"][:10]), ("Unknown", None))
            contacts[c["ext"]].append({"ip": c["ip"] or "", "user_agent": c["user_agent"],
                                       "expires_in": max(0, c["expiration_time"] - int(time.time())),
                                       "port": c["port"], "status": st, "rtt_ms": rtt})       # v8

    backups = sorted(glob.glob(BACKUP_GLOB, recursive=True), key=os.path.getmtime)
    try:
        cert = cert_info(FULLCHAIN)
        cert = {"cn": cert["cn"], "not_after": cert["not_after"]}
    except Err:
        cert = None
    return {
        "helper_version": VERSION, "contract": CONTRACT, "cert": cert,
        "files": len([p for p in glob.glob(WWW + "/config.*.xml") if re.search(r"/config\.[0-9a-f]{12}\.xml$", p)]),
        "unknown_macs": unknown_list,
        "registrations": [{"ext": e, "contacts": contacts[e]} for e in exts],
        "phones": [{"mac": p["mac"], "ext": p["ext"],
                    "last_fetch": now_iso(last_fetch[p["mac"]]) if p["mac"] in last_fetch else None} for p in phones],
        "last_pbx_backup": now_iso(os.path.getmtime(backups[-1])) if backups else None,
    }


def op_ext_list(a):
    return [{"ext": e, "name": n} for e, n in extensions()]


def op_phones_get(a):
    return read_phones()[0]


def op_phones_put(a):
    items = a["phones"]
    confirm = a.get("confirm_removals", False)
    if not isinstance(items, list) or not isinstance(confirm, bool):
        raise Err("bad_request", "phones must be a list, confirm_removals a boolean")
    if not items:
        raise Err("empty_list", "the phone list is empty")
    if len(items) > MAX_PHONES:
        raise Err("too_large", f"at most {MAX_PHONES} phones")
    valid = {e for e, _ in extensions()}
    rows, skipped, seen = [], [], set()
    for i, it in enumerate(items):
        if not isinstance(it, dict) or set(it) != {"mac", "ext"}:
            raise Err("bad_request", f"item {i}: expected exactly mac and ext")
        mac = norm_mac(it["mac"])
        if not mac:
            raise Err("bad_mac", f"item {i}: invalid MAC address")
        ext = str(it["ext"]) if isinstance(it["ext"], (str, int)) and not isinstance(it["ext"], bool) else None
        if ext is None or not re.fullmatch(r"[0-9]{2,8}", ext):
            raise Err("bad_request", f"item {i}: ext must be digits")
        if mac in seen:
            raise Err("bad_request", f"item {i}: duplicate MAC")
        seen.add(mac)
        if ext not in valid:
            skipped.append({"mac": mac, "reason": "unknown extension"})
            continue
        rows.append({"mac": mac, "ext": ext})
    if not rows:
        raise Err("empty_list", "no valid phones left after skipping unknown extensions")
    fd = lock()
    try:
        old, notes = read_phones()
        removed = [p["mac"] for p in old if p["mac"] not in seen]
        if len(removed) > MAX_REMOVALS and not confirm:
            raise Err("too_many_removed", f"{len(removed)} phones would be removed; send confirm_removals=true")
        bdir = backup("phones.put", [PHONES], www=True)
        write_phones(rows, notes)
        files, _, gen_skipped = generate_or_restore(bdir, [("phones.csv", PHONES)])
    finally:
        os.close(fd)
    log("phones.put", "ok", f"phones={len(rows)} skipped={len(skipped) + len(gen_skipped)} removed={','.join(removed) or '-'} backup={os.path.basename(bdir)}")
    return {"files": files, "skipped": skipped + gen_skipped, "removed": removed}


def op_template_get(a):
    with open(COMMON, encoding="utf-8") as f:
        return {"xml": f.read()}


def xml_attr(v):
    return v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def op_template_put(a):
    xml = a["xml"]
    if not isinstance(xml, str) or not xml.strip():
        raise Err("bad_request", "xml must be a non-empty string")
    if len(xml.encode("utf-8")) > MAX_XML:
        raise Err("too_large", "template is larger than 256 KB")
    if re.search(r"<!(DOCTYPE|ENTITY)", xml, re.I):
        raise Err("bad_request", "DOCTYPE/ENTITY are not allowed")
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", xml)
    try:
        root = ET.fromstring("<portal-wrap>" + body + "</portal-wrap>")
    except ET.ParseError:
        raise Err("bad_request", "not well-formed XML")
    kept, dropped, ids = [], [], set()
    for el in root.iter("setting"):
        sid, val = el.get("id"), el.get("value")
        if sid is None or val is None or not re.fullmatch(r"[A-Za-z0-9_.]{1,80}", sid):
            raise Err("bad_request", "every setting needs a valid id and a value")
        if sid in DROP_IDS or DROP_RE.search(sid) or sid in ids:
            dropped.append(sid)
            continue
        ids.add(sid)
        kept.append(f'<setting id="{sid}" value="{xml_attr(val)}" override="true"/>')
    if not kept:
        raise Err("bad_request", "no settings left")
    if len(kept) > 2000:
        raise Err("too_large", "too many settings")
    text = (f"<!-- Общие настройки всех ALE M7: загружено из портала (pbx-portal-helper template.put) {now_iso()}. "
            "Личные Account1*/пароли сюда НЕ попадают: их добавляет ale-prov-gen. -->\n" + "\n".join(kept) + "\n")
    fd = lock()
    try:
        bdir = backup("template.put", [COMMON], www=True)
        atomic_write(COMMON, text, 0o640, group="asterisk")
        files, _, _ = generate_or_restore(bdir, [("common.xml", COMMON)])
    finally:
        os.close(fd)
    log("template.put", "ok", f"settings={len(kept)} dropped={len(dropped)} files={files} backup={os.path.basename(bdir)}")
    return {"settings": len(kept), "dropped": dropped}


def op_prov_generate(a):
    fd = lock()
    try:
        bdir = backup("prov.generate", www=True)
        files, last, _ = generate()
    finally:
        os.close(fd)
    log("prov.generate", "ok", f"files={files} backup={os.path.basename(bdir)}")
    return {"output": last}


def op_linphone_link(a):
    ext = a["ext"]
    ext = str(ext) if isinstance(ext, (str, int)) and not isinstance(ext, bool) else ""
    if not re.fullmatch(r"[0-9]{2,8}", ext):
        raise Err("bad_request", "ext must be digits")
    if ext not in {e for e, _ in extensions()}:
        raise Err("unknown_ext", "no such extension")
    fd = lock()
    try:
        now = time.time()
        try:
            with open(RATE) as f:
                stamps = [t for t in json.load(f) if isinstance(t, (int, float)) and now - t < 3600]
        except (OSError, ValueError):
            stamps = []
        if len(stamps) >= LINK_LIMIT:
            raise Err("rate_limited", f"at most {LINK_LIMIT} links per hour")
        r = run([LINK, ext])
        url = r.stdout.strip()
        if r.returncode != 0 or not re.fullmatch(r"https://pbx\.cloudapps\.co\.il:8443/l/\?t=[0-9a-f]{64}", url):
            raise Err("internal", "link generation failed")
        stamps.append(now)
        atomic_write(RATE, json.dumps(stamps), 0o600)
    finally:
        os.close(fd)
    log("linphone.link", "ok", f"ext={ext}")          # never the link itself
    return {"url": url, "expires_unused_s": 86400}


def take_rate(path, limit):
    """Sliding hour limit; returns the stamps to save after success, or raises rate_limited. Call under lock()."""
    now = time.time()
    try:
        with open(path) as f:
            stamps = [t for t in json.load(f) if isinstance(t, (int, float)) and now - t < 3600]
    except (OSError, ValueError):
        stamps = []
    if len(stamps) >= limit:
        raise Err("rate_limited", f"at most {limit} per hour")
    return stamps + [now]


def sip_secret(ext):
    r = run(["mysql", "asterisk", "-N", "-B", "-e", f"SELECT data FROM sip WHERE id='{ext}' AND keyword='secret'"])  # ext: ^[0-9]{2,6}$
    if r.returncode != 0:
        raise Err("internal", "cannot read the extension")
    return r.stdout.rstrip("\n")


def set_secret(ext, secret):
    """FreePBX write through BMO; the secret goes over stdin only. Returns the RESULT code."""
    r = run([SETSECRET], timeout=40, input=json.dumps({"ext": ext, "secret": secret}))
    lines = [l for l in (r.stdout or "").splitlines() if l.startswith("RESULT:")]
    return lines[-1][7:] if lines else "no_result"


def fw_reload():
    return run(["fwconsole", "reload"], timeout=60).returncode == 0


def unprotect(*args, timeout=40):
    r = run([UNPROTECT] + list(args), timeout=timeout)
    try:
        return r.returncode, json.loads((r.stdout or "").strip().splitlines()[-1]) if r.stdout.strip() else {}
    except ValueError:
        return r.returncode, {}


def notify_ready():
    try:
        with open(NOTIFY_CONF) as f:
            return f"[{NOTIFY_TYPE}]" in f.read()
    except OSError:
        return False


def send_resync(ext):
    """SIP NOTIFY check-sync to every registered contact of ext (only when [ale-check-sync] is configured). Returns how many got it."""
    if not notify_ready():
        return 0
    n = len(contacts_db(ext))
    if not n:
        return 0
    r = run(["asterisk", "-rx", f"pjsip send notify {NOTIFY_TYPE} endpoint {ext}"])
    return n if r.returncode == 0 and "Unable" not in r.stdout and "No such" not in r.stdout else 0


def op_ext_rotate_secret(a):
    ext = a["ext"]
    if not isinstance(ext, (str, int)) or isinstance(ext, bool):
        raise Err("bad_request", "ext must be digits")
    if "protect" in a and a["protect"] is not True:
        raise Err("bad_request", "protect must be true")
    protect = a.get("protect") is True
    ext = str(ext)
    if not re.fullmatch(r"[0-9]{2,6}", ext) or ext not in {e for e, _ in extensions()}:
        raise Err("unknown_ext", "no such extension")
    fd = lock()
    # from here on never stop half way: no global alarm (each step has its own subprocess timeout), survive a dropped ssh session
    signal.alarm(0)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    protected_s, resync = 0, 0
    try:
        stamps = take_rate(ROTATE_RATE, ROTATE_LIMIT)
        bdir = backup("ext.rotate_secret", www=True)
        for table in ("sip", "devices"):              # the old secret stays only here (root 700 / 600), for a manual rollback
            r = run(["mysqldump", "asterisk", table, f"--where=id='{ext}'"], timeout=20)
            if r.returncode != 0:
                raise Err("internal", "backup failed")
            with open(os.open(f"{bdir}/{table}-{ext}.sql", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(r.stdout)
        old = sip_secret(ext)
        if not old:
            raise Err("unknown_ext", "no such extension")
        if protect:                                   # BEFORE the change: the phone's own registration addresses into the jail ignore list
            rc, pr = unprotect("add", ext)
            if rc != 0:
                raise Err("internal", "could not protect the phone address; nothing changed")
            protected_s = int(pr.get("protected_s", 0))
        try:
            new = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(SECRET_LEN))
            res = set_secret(ext, new)
            if res != "ok":
                del new
                log("ext.rotate_secret", "write_failed", f"ext={ext} result={res} backup={os.path.basename(bdir)}")
                raise Err("internal", "the PBX did not accept the change; the old secret is kept" if res != "write_failed_NOT_restored"
                          else "the PBX write failed; restore the extension from the backup")
            del new
            atomic_write(ROTATE_RATE, json.dumps(stamps), 0o600)

            def restore(why):
                back = set_secret(ext, old) if re.fullmatch(r"[A-Za-z0-9]{24,64}", old) else "old_secret_not_alnum"
                reloaded = fw_reload() if back == "ok" else False
                try:
                    generate()
                except Err:
                    pass
                log("ext.rotate_secret", why, f"ext={ext} rollback={'ok' if back == 'ok' and reloaded else 'FAILED:' + back} backup={os.path.basename(bdir)}")
                return back == "ok" and reloaded

            if not fw_reload():
                ok = restore("reload_failed")
                raise Err("internal", "FreePBX reload failed; the old secret is restored" if ok else
                          "FreePBX reload failed and the rollback failed: restore from the backup")
            try:
                files, _, _ = generate()
            except Err:
                ok = restore("gen_failed")
                raise Err("gen_failed", "the provisioning generator failed; the old secret is restored" if ok else
                          "the provisioning generator failed and the rollback failed: restore from the backup")
            del old
        except BaseException:
            if protected_s:
                unprotect("remove", ext, "rotate_failed")      # the change did not happen: drop the exception at once
            raise
        if protected_s:
            unprotect("arm", ext)                     # from now on a larger expiration_time = re-registered with the new secret
            resync = send_resync(ext)
    finally:
        os.close(fd)
    devices = sum(1 for p in read_phones()[0] if p["ext"] == ext)
    log("ext.rotate_secret", "ok", f"ext={ext} devices={devices} files={files} protect={'yes' if protect else 'no'} protected_s={protected_s} "
        f"resync_sent={resync} backup={os.path.basename(bdir)}")   # never the secret
    out = {"ext": ext, "rotated": True, "devices": devices}
    if protect:
        out.update(protected_s=protected_s, resync_sent=resync)
    return out


def op_admin_password_set(a):
    pwd = a["password"]
    if not isinstance(pwd, str) or not re.fullmatch(r"[A-Za-z0-9]{12,32}", pwd):
        raise Err("bad_request", "password must be 12-32 letters and digits")
    fd = lock()
    try:
        had = os.path.exists(ADMIN_PWD)
        bdir = backup("admin.password.set", [ADMIN_PWD], www=True)
        atomic_write(ADMIN_PWD, pwd + "\n", 0o600)
        try:
            files, _, _ = generate()
        except Err:
            if had:
                shutil.copy2(os.path.join(bdir, "admin.pwd"), ADMIN_PWD)
            else:
                os.unlink(ADMIN_PWD)
            try:
                generate()
            except Err:
                pass
            log("admin.password.set", "gen_failed", f"previous password restored backup={os.path.basename(bdir)}")
            raise Err("gen_failed", "the provisioning generator failed; the previous admin password is kept")
    finally:
        os.close(fd)
    log("admin.password.set", "ok", f"phones={files} backup={os.path.basename(bdir)}")   # never the password
    return {"set": True, "phones": files}


def op_admin_password_status(a):
    try:
        st = os.stat(ADMIN_PWD)
        with open(ADMIN_PWD) as f:
            ok = bool(re.fullmatch(r"[A-Za-z0-9]{12,32}", f.read().strip()))
    except OSError:
        return {"set": False, "updated_at": None}
    return {"set": ok, "updated_at": now_iso(st.st_mtime) if ok else None}


def op_cert_status(a):
    return cert_info(FULLCHAIN)


def op_cert_csr(a):
    fd = lock()
    try:
        bdir = backup("cert.csr", [NEWKEY]) if os.path.exists(NEWKEY) else None
        tmp = NEWKEY + ".tmp"
        old = os.umask(0o077)
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
            r = run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", tmp])
            if r.returncode != 0:
                raise Err("internal", "key generation failed")
            os.chmod(tmp, 0o600)
            os.replace(tmp, NEWKEY)
        finally:
            os.umask(old)
        r = run(["openssl", "req", "-new", "-key", NEWKEY, "-subj", f"/CN={CN}", "-addext", f"subjectAltName=DNS:{CN}"])
        if r.returncode != 0 or "BEGIN CERTIFICATE REQUEST" not in r.stdout:
            raise Err("internal", "CSR generation failed")
    finally:
        os.close(fd)
    log("cert.csr", "ok", f"backup={os.path.basename(bdir)}" if bdir else "")
    return {"csr_pem": r.stdout}


def op_cert_install(a):
    pem = a["fullchain_pem"]
    if not isinstance(pem, str) or not pem.strip():
        raise Err("bad_request", "fullchain_pem must be a non-empty string")
    if len(pem.encode()) > MAX_PEM:
        raise Err("too_large", "certificate chain is larger than 64 KB")
    if "PRIVATE KEY" in pem:
        raise Err("bad_request", "private keys are not accepted")
    certs = PEM_RE.findall(pem)
    if not certs:
        raise Err("bad_request", "no certificate in fullchain_pem")
    fd = lock()
    try:
        if not os.path.exists(NEWKEY):
            raise Err("cert_mismatch", "no pending key: call cert.csr first")
        work = tempfile.mkdtemp(prefix="pbx-portal-cert.")
        try:
            leaf, chain = os.path.join(work, "leaf.pem"), os.path.join(work, "chain.pem")
            with open(leaf, "w") as f:
                f.write(certs[0] + "\n")
            with open(chain, "w") as f:
                f.write("\n".join(certs[1:]) + "\n")
            p1 = run(["openssl", "x509", "-in", leaf, "-noout", "-pubkey"])
            p2 = run(["openssl", "pkey", "-in", NEWKEY, "-pubout"])
            if p1.returncode != 0:
                raise Err("bad_request", "certificate cannot be parsed")
            if p1.stdout.strip() != p2.stdout.strip() or p2.returncode != 0:
                raise Err("cert_mismatch", "certificate does not match the pending key")
            san = run(["openssl", "x509", "-in", leaf, "-noout", "-ext", "subjectAltName"]).stdout
            names = re.findall(r"DNS:([^,\s]+)", san)
            subj = run(["openssl", "x509", "-in", leaf, "-noout", "-subject", "-nameopt", "RFC2253"]).stdout
            if CN not in names and not (not names and re.search(rf"CN={re.escape(CN)}(,|$)", subj.strip())):
                raise Err("cert_name", f"certificate is not for {CN}")
            if run(["openssl", "x509", "-in", leaf, "-noout", "-checkend", "0"]).returncode != 0:
                raise Err("cert_expired", "certificate has expired")
            vcmd = ["openssl", "verify", "-CAfile", CA] + (["-untrusted", chain] if len(certs) > 1 else []) + [leaf]
            if run(vcmd).returncode != 0:
                raise Err("cert_mismatch", "certificate chain does not verify")
            new_after = cert_info(leaf)["not_after"]
            bdir = backup("cert.install", [FULLCHAIN, KEY])
            atomic_write(FULLCHAIN, "\n".join(certs) + "\n", 0o644)
            os.replace(NEWKEY, KEY)
            os.chmod(KEY, 0o600)
            ok = run(["apachectl", "configtest"]).returncode == 0 and \
                run(["systemctl", "reload", "apache2"], timeout=15).returncode == 0
            served = None
            if ok:
                for _ in range(8):
                    time.sleep(1)
                    served = served_not_after()
                    if served == new_after:
                        break
            if not ok or served != new_after:
                os.replace(KEY, NEWKEY)                     # keep the new key for a retry
                shutil.copy2(os.path.join(bdir, "privkey.pem"), KEY)
                shutil.copy2(os.path.join(bdir, "fullchain.pem"), FULLCHAIN)
                run(["systemctl", "reload", "apache2"], timeout=15)
                log("cert.install", "reload_failed", f"rolled back backup={os.path.basename(bdir)}")
                raise Err("reload_failed", "Apache did not accept the new certificate; the old one is restored")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    finally:
        os.close(fd)
    log("cert.install", "ok", f"not_after={new_after} backup={os.path.basename(bdir)}")
    return {"not_after": new_after}


# ---------- v4: security.status (read only) ----------
SECRET_RE = re.compile(r"(?i)secret|pass|md5")
TRUNK_DROP = {"username", "auth_username", "contact_user", "from_user", "client_uri", "peerdetails", "userconfig", "register"}


def sql_rows(query, ncols):
    r = run(["mysql", "asterisk", "-N", "-B", "-e", query], timeout=15)
    if r.returncode != 0:
        raise Err("internal", "database read failed")
    rows = []
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == ncols:
            rows.append([None if v == "NULL" else v for v in parts])
    return rows


def chash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def cfg_extensions():
    out = {}
    for ext, name, ocid, vm in sql_rows("SELECT extension, name, outboundcid, voicemail FROM users", 4):
        out.setdefault(ext, {})["user"] = {"name": name, "outboundcid": ocid, "voicemail": vm}
    for did, tech, dial, dtype, user, desc in sql_rows("SELECT id, tech, dial, devicetype, user, description FROM devices", 6):
        out.setdefault(did, {})["device"] = {"tech": tech, "dial": dial, "devicetype": dtype, "user": user, "description": desc}
    for did, kw, data in sql_rows("SELECT id, keyword, data FROM sip", 3):
        if not SECRET_RE.search(kw):
            out.setdefault(did, {}).setdefault("sip", {})[kw] = data
    return out


def cfg_trunks():
    cols = ["trunkid", "tech", "channelid", "name", "outcid", "keepcid", "maxchans", "failscript", "dialoutprefix",
            "usercontext", "provider", "disabled", "`continue`", "routedisplay"]
    out = {}
    for row in sql_rows("SELECT " + ",".join(cols) + " FROM trunks", len(cols)):
        out[row[0]] = {"trunk": dict(zip([c.strip("`") for c in cols], row)), "patterns": [], "pjsip": {}}
    for tid, pre, pas, prep, seq in sql_rows("SELECT trunkid, match_pattern_prefix, match_pattern_pass, prepend_digits, seq FROM trunk_dialpatterns", 5):
        out.setdefault(tid, {"patterns": [], "pjsip": {}})["patterns"].append([seq, pre, pas, prep])
    for tid, kw, data in sql_rows("SELECT id, keyword, data FROM pjsip", 3):
        if kw not in TRUNK_DROP and not SECRET_RE.search(kw):
            out.setdefault(tid, {"patterns": [], "pjsip": {}})["pjsip"][kw] = data
    for t in out.values():
        t["patterns"].sort()
    return out


def cfg_routes():
    cols = ["route_id", "name", "outcid", "outcid_mode", "emergency_route", "intracompany_route", "mohclass", "time_group_id",
            "dest", "time_mode", "timezone", "calendar_id", "calendar_group_id", "notification_on"]
    out = {r[0]: {"route": dict(zip(cols, r)), "patterns": [], "trunks": [], "seq": None, "pinset": None}
           for r in sql_rows("SELECT " + ",".join(cols) + " FROM outbound_routes", len(cols))}
    for rid, pre, pas, cid, prep in sql_rows("SELECT route_id, match_pattern_prefix, match_pattern_pass, match_cid, prepend_digits FROM outbound_route_patterns", 5):
        if rid in out:
            out[rid]["patterns"].append([pre, pas, cid, prep])
    for rid, tid, seq in sql_rows("SELECT route_id, trunk_id, seq FROM outbound_route_trunks", 3):
        if rid in out:
            out[rid]["trunks"].append([seq, tid])
    for rid, seq in sql_rows("SELECT route_id, seq FROM outbound_route_sequence", 2):
        if rid in out:
            out[rid]["seq"] = seq
    for pid, fid in sql_rows("SELECT pinsets_id, foreign_id FROM pinset_usage WHERE dispname = 'routing'", 2):
        if fid in out:
            out[fid]["pinset"] = pid
    for r in out.values():
        r["patterns"].sort()
        r["trunks"].sort()
    return out


def cfg_pinsets():
    return [{"id": i, "description": d, "pins": int(n or 0), "addtocdr": a, "deptname": dep} for i, d, n, a, dep in sql_rows(
        "SELECT pinsets_id, description, IF(passwords = '', 0, LENGTH(passwords) - LENGTH(REPLACE(passwords, '\\n', '')) + 1), addtocdr, deptname FROM pinsets", 5)]


def cfg_pjsip_settings():
    a = [[k, s, t, d] for k, s, t, d in sql_rows("SELECT keyword, seq, type, data FROM sipsettings", 4) if not SECRET_RE.search(k)]
    b = {k: v for k, v in sql_rows("SELECT `key`, val FROM kvstore_Sipsettings", 2) if not SECRET_RE.search(k)}
    return {"sipsettings": sorted(a), "kvstore": b}


def cfg_ampusers():
    return {u: {"sections": s, "extension_low": lo, "extension_high": hi, "deptname": d}
            for u, s, lo, hi, d in sql_rows("SELECT username, sections, extension_low, extension_high, deptname FROM ampusers", 5)}


def sshd_t(spec=None):
    r = run(["sshd", "-T"] + (["-C", spec] if spec else []), timeout=10)
    if r.returncode != 0:
        raise Err("internal", "sshd -T failed")
    return [l for l in r.stdout.splitlines() if l.strip()]


def f2b(*args, timeout=10):
    r = run(["fail2ban-client"] + list(args), timeout=timeout)
    return r.stdout if r.returncode == 0 else None


def sec_fail2ban():
    res = {"running": False, "dbpurgeage_s": None, "jails": [], "bans": [], "ignoreip": []}
    if f2b("ping") is None:
        return res
    res["running"] = True
    m = re.search(r"(\d+)", f2b("get", "dbpurgeage") or "")
    res["dbpurgeage_s"] = int(m.group(1)) if m else None
    cfg = {}
    for line in (f2b("-d", timeout=15) or "").splitlines():
        m = re.match(r"\['set', '([^']+)', '(bantime|findtime|maxretry)', '?(-?\d+)'?\]", line)
        if m:
            cfg.setdefault(m.group(1), {})[m.group(2)] = int(m.group(3))
    m = re.search(r"Jail list:\s*(.*)", f2b("status") or "")
    jails = [j.strip() for j in m.group(1).split(",") if j.strip()] if m else []
    since = {}
    try:
        con = sqlite3.connect(f"file:{F2B_DB}?mode=ro", uri=True, timeout=3)
        for jail, ip, tob in con.execute("SELECT jail, ip, timeofban FROM bips"):
            since[(jail, ip)] = tob
        con.close()
    except sqlite3.Error:
        pass
    for j in jails[:SEC_MAX]:
        st = f2b("status", j) or ""
        g = lambda k: int(re.search(k + r":\s*(\d+)", st).group(1)) if re.search(k + r":\s*(\d+)", st) else None
        c = cfg.get(j, {})
        res["jails"].append({"name": j, "enabled": True, "currently_banned": g("Currently banned"), "total_banned": g("Total banned"),
                             "bantime_s": c.get("bantime"), "findtime_s": c.get("findtime"), "maxretry": c.get("maxretry")})
        m = re.search(r"Banned IP list:\s*(.*)", st)
        for ip in (m.group(1).split() if m else []):
            if len(res["bans"]) < SEC_MAX:
                t = since.get((j, ip))
                res["bans"].append({"jail": j, "ip": ip, "since": now_iso(t) if t else None})
    ig = f2b("get", "asterisk-iptables", "ignoreip") or ""
    res["ignoreip"] = [m.group(1) for m in (re.search(r"[|`]-\s*(\S+)", l) for l in ig.splitlines()) if m][:SEC_MAX]
    return res


def sec_firewall():
    """v8, read only: INPUT policy, FreePBX Firewall module state and single addresses blocked besides fail2ban."""
    res = {"input_policy": None, "freepbx": {"installed": False, "enabled": False, "running": False}, "blocked": []}
    rules = {}
    for fam, cmd in (("4", "iptables"), ("6", "ip6tables")):
        if not shutil.which(cmd):
            continue
        try:
            r = run([cmd, "-w", "5", "-S"], timeout=10)
        except Err:
            continue
        if r.returncode != 0:
            continue
        rules[fam] = r.stdout.splitlines()
        m = re.search(r"^-P INPUT (\S+)$", r.stdout, re.M)
        res["input_policy" if fam == "4" else "input_policy6"] = m.group(1) if m else None
    try:
        mod = sql_rows("SELECT enabled FROM modules WHERE modulename = 'firewall'", 1)
        res["freepbx"]["installed"] = bool(mod)
        st = sql_rows("SELECT val FROM kvstore_FreePBX_modules_Firewall WHERE `key` = 'status' AND id = 'noid'", 1) if mod else []
        res["freepbx"]["enabled"] = bool(st) and str(st[0][0]).strip().strip('"').lower() in ("1", "true", "enabled", "yes")
    except Err:
        pass
    all4 = rules.get("4", []) + rules.get("6", [])
    res["freepbx"]["running"] = any(re.match(r"^-N fpbx", l) for l in all4)
    seen, blocked = set(), []
    def add(ip, source, since=None):
        try:
            ip = str(ipaddress.ip_address(ip))
        except ValueError:
            return
        if (ip, source) not in seen and len(blocked) < SEC_MAX:
            seen.add((ip, source))
            blocked.append({"ip": ip, "source": source, "since": since})
    for l in all4:
        m = re.match(r"^-A (\S+) (.*)$", l)
        if not m or not re.search(r"-j (DROP|REJECT)\b", m.group(2)):
            continue
        s = re.search(r"(?:^| )-s ([0-9a-fA-F.:]+?)(?:/(32|128))?(?: |$)", m.group(2))
        if not s or re.search(r"(?:^| )-s \S+/(?!32\b|128\b)\d+", m.group(2)):
            continue                                            # whole networks are not "an address"
        chain = m.group(1)
        if chain.startswith(("fail2ban-", "f2b-")):
            continue                                            # fail2ban: already in fail2ban.bans
        if chain.startswith("fpbx"):
            add(s.group(1), "blacklist" if "blacklist" in chain.lower() else "responsive")
        else:
            add(s.group(1), "iptables")
    if res["freepbx"]["running"]:
        for name in ("ATTACKER", "CLAMPED"):                    # Responsive Firewall keeps its blocked sources in xt_recent lists
            try:
                with open(f"/proc/net/xt_recent/{name}") as f:
                    for line in f:
                        m = re.match(r"src=(\S+)", line)
                        if m:
                            add(m.group(1), "responsive")
            except OSError:
                pass
    res["blocked"] = blocked
    return res


def sec_ports():
    r = run(["ss", "-ltnupH"], timeout=10)
    seen, out = set(), []
    for line in r.stdout.splitlines():
        f = line.split()
        if len(f) < 5:
            continue
        bind, _, port = f[4].rpartition(":")
        bind = bind.strip("[]") or "*"
        m = re.search(r'users:\(\("([^"]+)"', line)
        key = (f[0], bind, port)
        if key in seen or not port.isdigit():
            continue
        seen.add(key)
        out.append({"proto": f[0], "bind": bind, "port": int(port), "process": m.group(1) if m else None})
    out.sort(key=lambda x: (x["proto"], x["port"], x["bind"]))
    return out[:SEC_MAX]


def sec_ssh(lines):
    kv = {}
    for l in lines:
        k, _, v = l.partition(" ")
        kv.setdefault(k, []).append(v)
    pa = (kv.get("passwordauthentication") or ["yes"])[0]
    if pa == "no":
        files = ["/etc/ssh/sshd_config"] + sorted(glob.glob("/etc/ssh/sshd_config.d/*.conf"))
        in_match = False
        for p in files:
            try:
                for raw in open(p, encoding="utf-8", errors="replace"):
                    t = raw.split("#", 1)[0].strip().lower()
                    if t.startswith("match "):
                        in_match = t != "match all"
                    elif in_match and re.fullmatch(r"passwordauthentication\s+yes", t):
                        pa = "restricted"
            except OSError:
                pass
            in_match = False
    root = (kv.get("permitrootlogin") or [None])[0]
    return {"password_auth": pa, "permit_root": "prohibit-password" if root == "without-password" else root,
            "allow_users": [u for v in kv.get("allowusers", []) for u in v.split()][:SEC_MAX]}


def sec_versions():
    fw = sql_rows("SELECT version FROM modules WHERE modulename = 'framework'", 1)
    r = run(["asterisk", "-rx", "core show version"], timeout=10)
    m = re.search(r"Asterisk (\S+)", r.stdout or "")
    pend = None
    n = sql_rows("SELECT display_text FROM notifications WHERE module = 'freepbx' AND id = 'NEWUPDATES'", 1)
    if n:
        m2 = re.search(r"(\d+)", n[0][0] or "")
        pend = int(m2.group(1)) if m2 else None
    elif sql_rows("SELECT id FROM module_xml WHERE id = 'modules'", 1):
        pend = 0
    return {"freepbx": fw[0][0] if fw else None, "asterisk": m.group(1) if m else None, "helper": VERSION, "pending_module_updates": pend}


def sec_rate(path=None, period=None):
    path, period = path or SEC_RATE, period or SEC_RATE_S
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        last = os.read(fd, 64).decode("ascii", "replace").strip()
        now = time.time()
        if re.fullmatch(r"\d+(\.\d+)?", last) and 0 <= now - float(last) < period:
            raise Err("rate_limited", f"at most once per {period} s")
        os.lseek(fd, 0, 0)
        os.ftruncate(fd, 0)
        os.write(fd, f"{now:.0f}".encode())
    finally:
        os.close(fd)


# ---------- v5: restrictions.get / change.list (read only) ----------
def op_restrictions_get(a):
    sec_rate(RESTR_RATE, RESTR_RATE_S)
    trunk_names = {t: n for t, n in sql_rows("SELECT trunkid, name FROM trunks", 2)}
    rows = sql_rows("SELECT r.route_id, r.name, IFNULL(s.seq, ''), r.emergency_route FROM outbound_routes r "
                    "LEFT JOIN outbound_route_sequence s ON s.route_id = r.route_id", 4)
    pats, rtr, pin = {}, {}, {}
    for rid, pre, pas, cid, prep in sql_rows("SELECT route_id, match_pattern_prefix, match_pattern_pass, match_cid, prepend_digits "
                                             "FROM outbound_route_patterns ORDER BY route_id, match_pattern_pass", 5):
        pats.setdefault(rid, []).append({"pattern": pas or "", "prefix": pre or "", "prepend": prep or "", "cid": cid or ""})
    for rid, tid, seq in sql_rows("SELECT route_id, trunk_id, seq FROM outbound_route_trunks", 3):
        rtr.setdefault(rid, []).append((int(seq or 0), trunk_names.get(tid, tid)))
    for pid, fid in sql_rows("SELECT pinsets_id, foreign_id FROM pinset_usage WHERE dispname = 'routing'", 2):
        pin[fid] = int(pid)
    emergency = {rid for rid, _, _, e in rows if (e or "").upper() == "YES"}
    # strings while FreePBX uses only match_pattern_pass; objects as soon as any non-emergency route uses prefix / prepend / CID
    rich = any(p["prefix"] or p["prepend"] or p["cid"] for rid, lst in pats.items() if rid not in emergency for p in lst)
    routes = []
    for rid, name, seq, e in rows:
        is_em = rid in emergency
        lst = [] if is_em else pats.get(rid, [])
        routes.append({"id": int(rid), "name": name, "order": int(seq) if seq.isdigit() else None, "emergency": is_em,
                       "patterns": (lst if rich else [p["pattern"] for p in lst])[:SEC_MAX],
                       "trunks": [n for _, n in sorted(rtr.get(rid, []))], "pinset": pin.get(rid)})
    routes.sort(key=lambda r: (r["order"] is None, r["order"] if r["order"] is not None else 0, r["id"]))
    trunks = [{"id": int(t), "name": n, "tech": tech, "maxchans": int(m) if (m or "").isdigit() else None, "disabled": (d or "").lower() == "on"}
              for t, n, tech, m, d in sql_rows("SELECT trunkid, name, tech, maxchans, disabled FROM trunks ORDER BY trunkid", 5)]
    pinsets = [{"id": p["id"] if not str(p["id"]).isdigit() else int(p["id"]), "description": p["description"], "pins": p["pins"]} for p in cfg_pinsets()]
    maxc = {i: d for i, d in sql_rows("SELECT id, data FROM sip WHERE keyword = 'max_contacts'", 2)}
    desk = {p["ext"] for p in read_phones()[0]}
    exts = [{"ext": e, "name": n, "max_contacts": int(maxc[e]) if (maxc.get(e) or "").isdigit() else None, "desk_phone": e in desk}
            for e, n in extensions()]
    data = {"routes": routes[:SEC_MAX], "trunks": trunks[:SEC_MAX], "pinsets": pinsets[:SEC_MAX], "extensions": exts[:SEC_MAX],
            "lockdown": lockdown_public()}
    if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > RESTR_MAX_BYTES:
        raise Err("too_large", "answer exceeds 64 KB")
    return data


# ---------- v6: stage C step C2 — writes with preview, snapshot, journal, rollback ----------
WRITE_RATE = STATE + "/restrict-write-rate.json"   # real writes of C2 (all ops together), sliding hour
WRITE_LIMIT = 10
KEEP_DAYS, KEEP_MAX = 90, 200
PAT_RE = re.compile(r"[0-9XZN.+*\[\]\-]{1,32}")
TEST_NUMBERS = ("00441234567", "+441234567", "1900123456", "1919123456")
ALWAYS_UNSAFE = {".", "X.", "Z.", "N."}
PHP_WRITE = r"""
include '/etc/freepbx.conf';   // never assign $db here: needreload() uses FreePBX's global $db
$in = json_decode(stream_get_contents(STDIN), true);
$pdo = \FreePBX::Database();
$reload = true;
switch ($in['action']) {
case 'pinset_get':      // v7: PIN values go only to the helper's memory over this pipe
    $reload = false;
    $st = $pdo->prepare('SELECT passwords FROM pinsets WHERE pinsets_id = ?'); $st->execute(array((int)$in['id']));
    $row = $st->fetch(\PDO::FETCH_NUM);
    echo json_encode(array('exists' => $row !== false, 'passwords' => $row === false ? '' : (string)$row[0])), "\n";
    break;
case 'pinset_put':      // v7: the same UPDATE as pinsets_edit() of the GUI, passwords only
    $st = $pdo->prepare('UPDATE pinsets SET passwords = ? WHERE pinsets_id = ?');
    $st->execute(array((string)$in['passwords'], (int)$in['id']));
    break;
case 'route_patterns':
    $r = new \FreePBX\modules\Core\Components\Outboundrouting();
    $rows = array();
    foreach ($in['rows'] as $p) $rows[] = array('match_pattern_prefix' => $p['prefix'], 'match_pattern_pass' => $p['pattern'], 'match_cid' => $p['cid'], 'prepend_digits' => $p['prepend']);
    $r->updatePatterns((int)$in['route_id'], $rows, true);
    break;
case 'trunk_maxchans':
    $st = $pdo->prepare('UPDATE trunks SET maxchans = ? WHERE trunkid = ?');
    $st->execute(array((string)$in['value'], (int)$in['trunkid']));
    break;
case 'ext_max_contacts':
    if ($in['value'] === null) {
        $pdo->prepare("DELETE FROM sip WHERE id = ? AND keyword = 'max_contacts'")->execute(array($in['ext']));
    } else {
        $st = $pdo->prepare("SELECT COUNT(*) FROM sip WHERE id = ? AND keyword = 'max_contacts'"); $st->execute(array($in['ext']));
        if ($st->fetchColumn() > 0) {
            $pdo->prepare("UPDATE sip SET data = ? WHERE id = ? AND keyword = 'max_contacts'")->execute(array((string)$in['value'], $in['ext']));
        } else {
            $st = $pdo->prepare('SELECT IFNULL(MAX(flags), 0) + 1 FROM sip WHERE id = ?'); $st->execute(array($in['ext']));
            $pdo->prepare("INSERT INTO sip (id, keyword, data, flags) VALUES (?, 'max_contacts', ?, ?)")->execute(array($in['ext'], (string)$in['value'], (int)$st->fetchColumn()));
        }
    }
    break;
default:
    fwrite(STDERR, "unknown action\n"); exit(2);
}
if ($reload) needreload();
echo "OK\n";
"""


def php_write(obj):
    r = run(["php", "-r", PHP_WRITE], timeout=30, input=json.dumps(obj))
    # FreePBX's bootstrap ends every CLI php run with exit code 151 (also on success) -> success = 0/151 and the last line "OK"
    lines = r.stdout.strip().splitlines()
    if r.returncode not in (0, 151) or not lines or lines[-1].strip() != "OK":
        raise Err("internal", "FreePBX write failed")


def ast_rx(pattern):
    """Asterisk extension pattern -> Python regex (X Z N . ! [..]; '-' outside brackets is ignored)."""
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if c == "X": out += "[0-9]"
        elif c == "Z": out += "[1-9]"
        elif c == "N": out += "[2-9]"
        elif c == ".": out += ".+"
        elif c == "!": out += ".*"
        elif c == "-": pass
        elif c == "[":
            j = pattern.find("]", i)
            if j < 0:
                raise Err("bad_request", "unclosed [ in a pattern")
            body = pattern[i + 1:j]
            if not body or not re.fullmatch(r"[0-9\-]+", body):
                raise Err("bad_request", "only digits and - are allowed inside [ ]")
            out += "[" + body + "]"
            i = j
        elif c == "]":
            raise Err("bad_request", "unexpected ] in a pattern")
        else:
            out += re.escape(c)
        i += 1
    return re.compile("^" + out + "$")


def pattern_unsafe(full, with_pin):
    """Reason string if the dialled form (prefix+pattern) lets calls abroad / premium through, else None."""
    if full in ALWAYS_UNSAFE:
        return "matches any number"
    if with_pin:
        return None
    if full.startswith("+") and not full.startswith("+972"):
        return "international (+)"
    if full.startswith("00") and not full.startswith("00972"):
        return "international (00)"
    if full in ("0X.", "0.", "1X."):
        return "too wide"
    if full.startswith("19"):
        return "premium 19xx"
    if full.startswith("*") and len(full) < 3:
        return "operator code too short"
    rx = ast_rx(full)
    for n in TEST_NUMBERS:
        if rx.match(n):
            return "lets " + n[:4] + "… through"
    return None


def write_args(a):
    dry = a.get("dry_run", True)
    if not isinstance(dry, bool):
        raise Err("bad_request", "dry_run must be true or false")
    by = a.get("by", "")
    if not isinstance(by, str) or len(by) > 64:
        raise Err("bad_request", "by must be a string of at most 64 characters")
    by = re.sub(r"[\x00-\x1f\x7f]", "", by).strip() or "portal"
    reason = a.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 200:
        raise Err("bad_request", "reason must be a string of at most 200 characters")
    reason = re.sub(r"[\x00-\x1f\x7f]", " ", reason).strip()
    if not dry and not reason:
        raise Err("bad_request", "reason is required when dry_run is false")
    return dry, by, reason


# --- objects: read current state, apply a state, verify a state ---
def route_rows(rid):
    return [{"prefix": p or "", "pattern": s or "", "cid": c or "", "prepend": d or ""} for p, s, c, d in sql_rows(
        f"SELECT match_pattern_prefix, match_pattern_pass, match_cid, prepend_digits FROM outbound_route_patterns WHERE route_id = {int(rid)}", 4)]


def find_route(name):
    if not isinstance(name, str) or not name or len(name) > 40:
        raise Err("bad_request", "route must be a route name")
    for rid, n, em, pin in sql_rows("SELECT r.route_id, r.name, r.emergency_route, IFNULL(u.pinsets_id, '') FROM outbound_routes r "
                                    "LEFT JOIN pinset_usage u ON u.dispname = 'routing' AND u.foreign_id = r.route_id", 4):
        if n == name:
            if (em or "").upper() == "YES":
                raise Err("emergency_route", "the emergency route is never changed from the portal")
            return {"id": int(rid), "name": n, "pinset": pin or None}
    raise Err("unknown_route", "no such outbound route")


def find_trunk(name):
    if not isinstance(name, str) or not name or len(name) > 64:
        raise Err("bad_request", "trunk must be a trunk name")
    for tid, n in sql_rows("SELECT trunkid, name FROM trunks", 2):
        if n == name:
            return {"id": int(tid), "name": n}
    raise Err("unknown_trunk", "no such trunk")


def find_ext(ext):
    if not isinstance(ext, str) or not re.fullmatch(r"[0-9]{2,8}", ext):
        raise Err("unknown_ext", "no such extension")
    if ext not in {e for e, _ in extensions()}:
        raise Err("unknown_ext", "no such extension")
    return ext


def cur_maxchans(tid):
    v = sql_rows(f"SELECT maxchans FROM trunks WHERE trunkid = {int(tid)}", 1)
    return v[0][0] or "" if v else ""


def cur_max_contacts(ext):
    v = sql_rows(f"SELECT data FROM sip WHERE id = '{ext}' AND keyword = 'max_contacts'", 1)   # ext is validated digits
    return v[0][0] if v else None


def as_num(s):
    return int(s) if isinstance(s, str) and s.isdigit() and int(s) > 0 else None


def state_of(snap):
    """Contract value (as restrictions.get shows it) of a snapshot / target state."""
    if snap["type"] == "route":
        return sorted({r["pattern"] for r in snap["rows"]})
    if snap["type"] == "trunk":
        return as_num(snap["maxchans"])
    if snap["type"] == "jail":
        return dict(snap["values"])
    return as_num(snap["max_contacts"]) if snap["max_contacts"] is not None else None


def read_snap(obj):
    if obj["type"] == "route":
        return dict(obj, rows=route_rows(obj["route_id"]))
    if obj["type"] == "trunk":
        return dict(obj, maxchans=cur_maxchans(obj["trunkid"]))
    if obj["type"] == "jail":
        return dict(obj, keys=jail_keys(f2b_dropin_read(), obj["name"]), values=jail_values(obj["name"]),
                    jails=f2b_jails(), chains=sorted(f2b_chains()))       # list: the snapshot is stored as JSON
    return dict(obj, max_contacts=cur_max_contacts(obj["ext"]))


def apply_snap(s):
    if s["type"] == "route":
        php_write({"action": "route_patterns", "route_id": s["route_id"], "rows": s["rows"]})
    elif s["type"] == "trunk":
        php_write({"action": "trunk_maxchans", "trunkid": s["trunkid"], "value": s["maxchans"]})
    elif s["type"] == "jail":
        atomic_write(F2B_DROPIN, jail_set_keys(f2b_dropin_read(), s["name"], s["keys"]), 0o644)
    else:
        php_write({"action": "ext_max_contacts", "ext": s["ext"], "value": s["max_contacts"]})


def reload_for(s):
    """jail -> fail2ban-client reload; everything else -> fwconsole reload."""
    if s["type"] == "jail":
        return f2b("reload", timeout=40) is not None
    return fw_reload()


def live_ok(s):
    """After fwconsole reload: database AND the running Asterisk show the target state."""
    if s["type"] == "jail":
        # the effective values, every jail still running, no fail2ban chain lost
        return (jail_values(s["name"]) == s["values"] and set(f2b_jails()) >= set(s.get("jails", [s["name"]]))
                and f2b_chains() >= set(s.get("chains", [])))
    now = read_snap(s)
    if s["type"] == "route":
        key = lambda rows: sorted((r["prefix"], r["pattern"], r["cid"], r["prepend"]) for r in rows)
        if key(now["rows"]) != key(s["rows"]):
            return False
        if any(r["cid"] for r in s["rows"]):
            return True
        out = run(["asterisk", "-rx", f"dialplan show outrt-{int(s['route_id'])}"]).stdout
        have = {m.group(1).lstrip("_") for m in re.finditer(r"^\s+'([^'/]+)'\s+=>", out, re.M)}
        return have == {r["prefix"] + r["pattern"] for r in s["rows"]}
    if s["type"] == "trunk":
        if (now["maxchans"] or "") != (s["maxchans"] or ""):
            return False
        out = run(["asterisk", "-rx", "dialplan show globals"]).stdout
        m = re.search(rf"^\s*OUTMAXCHANS_{int(s['trunkid'])}=(.*)$", out, re.M)
        return m is not None and m.group(1).strip() == (s["maxchans"] or "")
    if now["max_contacts"] != s["max_contacts"]:
        return False
    if s["max_contacts"] is None:
        return True
    out = run(["asterisk", "-rx", f"pjsip show aor {s['ext']}"]).stdout
    m = re.search(r"^\s*max_contacts\s*:\s*(\d+)", out, re.M)
    return m is not None and m.group(1) == str(s["max_contacts"])


def obj_key(s):
    return {"route": "route:", "trunk": "trunk:", "ext": "ext:", "jail": "jail:"}[s["type"]] + s["name"]


def field_of(s):
    return {"route": "patterns", "trunk": "maxchans", "ext": "max_contacts"}[s["type"]]


def diff_of(before, after):
    """Contract diff rows; [] when nothing changes (jail: one row per changed field)."""
    b, a = state_of(before), state_of(after)
    if before["type"] == "jail":
        return [{"object": obj_key(before), "field": f, "before": b.get(f), "after": a.get(f)} for f in JAIL_FIELDS if b.get(f) != a.get(f)]
    if b == a:
        return []
    return [{"object": obj_key(before), "field": field_of(before), "before": b, "after": a}]


def summary_of(before, after, prefix=""):
    b, a = state_of(before), state_of(after)
    if before["type"] == "jail":
        parts = [f"{JAIL_FIELDS[f]} {b.get(f)} → {a.get(f)}" for f in JAIL_FIELDS if b.get(f) != a.get(f)]
        return f"{prefix}jail {before['name']}: " + (", ".join(parts) or "no change")
    if before["type"] == "route":
        return f"{prefix}route {before['name']}: patterns +{len(set(a) - set(b))} −{len(set(b) - set(a))}"
    return f"{prefix}{before['type']} {before['name']}: {field_of(before)} {b if b is not None else 'none'} → {a if a is not None else 'none'}"


# --- journal ---
def journal_load():
    out = []
    try:
        with open(CHANGES_INDEX, encoding="utf-8") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("change_id"):
                    out.append(obj)
    except FileNotFoundError:
        pass
    return out


def journal_save(items):
    cutoff = time.time() - KEEP_DAYS * 86400
    keep = [c for c in items if c.get("ts", 0) >= cutoff][-KEEP_MAX:]
    ids = {c["change_id"] for c in keep}
    os.makedirs(CHANGES_DIR, mode=0o700, exist_ok=True)
    atomic_write(CHANGES_INDEX, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in keep), 0o600)
    for d in os.listdir(CHANGES_DIR):
        if re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", d) and d not in ids:
            shutil.rmtree(os.path.join(CHANGES_DIR, d), ignore_errors=True)


PUBLIC = ("change_id", "at", "op", "by", "reason", "summary", "rollbackable", "rolled_back")


def new_change_id():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def do_write(op, before, after, by, reason, rollback_of=None):
    """Snapshot -> journal -> apply -> reload -> verify (auto-undo on failure). Called under lock()."""
    stamps = take_rate(WRITE_RATE, WRITE_LIMIT)
    cid = new_change_id()
    d = os.path.join(CHANGES_DIR, cid)
    os.makedirs(d, mode=0o700)
    atomic_write(os.path.join(d, "before.json"), json.dumps(before, ensure_ascii=False), 0o600)
    diff = diff_of(before, after)
    rec = {"change_id": cid, "at": now_iso(), "ts": time.time(), "op": op, "by": by, "reason": reason,
           "summary": summary_of(before, after, f"rollback of {rollback_of}: " if rollback_of else ""),
           "rollbackable": rollback_of is None, "rolled_back": False, "diff": diff, "objects": [obj_key(before)],
           "after": after}
    if rollback_of:
        rec["rollback_of"] = rollback_of
    items = journal_load()
    items.append(rec)
    if rollback_of:
        for c in items:
            if c["change_id"] == rollback_of:
                c["rolled_back"], c["rolled_back_by"] = True, cid
    journal_save(items)
    atomic_write(WRITE_RATE, json.dumps(stamps), 0o600)

    def undo(code, msg):
        try:
            apply_snap(before)
            reload_for(before)
        except Err:
            pass
        items2 = journal_load()
        for c in items2:
            if c["change_id"] == cid:
                c["rolled_back"], c["rollbackable"], c["summary"] = True, False, c["summary"] + f" (undone: {code})"
            if rollback_of and c["change_id"] == rollback_of:
                c["rolled_back"] = False
                c.pop("rolled_back_by", None)
        journal_save(items2)
        log(op, code, f"change={cid} undone")
        raise Err(code, msg)

    try:
        apply_snap(after)
    except Exception:
        undo("internal", "FreePBX did not accept the change; the previous state is restored")
    try:
        reloaded = reload_for(after)
    except Exception:
        reloaded = False
    if not reloaded:
        undo("reload_failed", ("fail2ban-client reload" if after["type"] == "jail" else "fwconsole reload")
             + " failed; the previous state is restored")
    try:
        ok = live_ok(after)
    except Exception:
        ok = False
    if not ok:
        undo("verify_failed", "the PBX does not show the expected state after reload; the previous state is restored")
    log(op, "ok", f"dry_run=false change={cid} {rec['summary']}")
    return cid, diff


def write_answer(op, a, before, after, note=None):
    dry, by, reason = write_args(a)
    diff = diff_of(before, after)
    same = not diff
    res = {"change_id": None, "applied": False, "diff": diff, "reloaded": False}
    if note:
        res["note"] = note
    if dry or same:
        log(op, "ok", f"dry_run={'true' if dry else 'false'}{' nochange' if same else ''}")
        return res
    fd = lock()
    try:
        if before["type"] == "jail":
            protection_guard()
        cur = read_snap(before)                 # state may have changed since the preview
        if state_of(cur) != state_of(before):
            raise Err("conflict", "the object changed meanwhile; read restrictions.get and retry")
        cid, diff = do_write(op, cur, after, by, reason)
    finally:
        os.close(fd)
    res.update(change_id=cid, applied=True, diff=diff, reloaded=True)
    return res


def op_route_patterns_set(a):
    r = find_route(a.get("route"))
    pats = a.get("patterns")
    if not isinstance(pats, list) or not pats or len(pats) > 40:
        raise Err("bad_request", "patterns must be a list of 1..40 patterns")
    want = []
    for p in pats:
        if not isinstance(p, str) or not PAT_RE.fullmatch(p):
            raise Err("bad_request", "a pattern is 1..32 characters of 0-9 X Z N . + * [ ] -")
        ast_rx(p)                                 # brackets must be well formed
        if p not in want:
            want.append(p)
    cur = route_rows(r["id"])
    rows = [x for x in cur if x["pattern"] in want]
    rows += [{"prefix": "", "pattern": p, "cid": "", "prepend": ""} for p in want if p not in {x["pattern"] for x in cur}]
    for x in rows:
        why = pattern_unsafe(x["prefix"] + x["pattern"], r["pinset"] is not None)
        if why:
            raise Err("unsafe_pattern", f"pattern {x['prefix'] + x['pattern']} is not allowed on a route without a PIN set: {why}"
                      if r["pinset"] is None else f"pattern {x['pattern']} is never allowed: {why}")
    base = {"type": "route", "name": r["name"], "route_id": r["id"]}
    return write_answer("route.patterns.set", a, dict(base, rows=cur), dict(base, rows=rows))


def op_trunk_maxchans_set(a):
    t = find_trunk(a.get("trunk"))
    v = a.get("maxchans")
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 50:
        raise Err("bad_request", "maxchans must be an integer 0..50 (0 = no limit)")
    base = {"type": "trunk", "name": t["name"], "trunkid": t["id"]}
    return write_answer("trunk.maxchans.set", a, dict(base, maxchans=cur_maxchans(t["id"])), dict(base, maxchans=str(v) if v else ""))


def op_ext_max_contacts_set(a):
    ext = find_ext(a.get("ext"))
    v = a.get("max_contacts")
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
        raise Err("bad_request", "max_contacts must be an integer 1..5")
    n = len(contacts_db(ext))
    note = f"{n} devices are registered now" if n > v else None
    base = {"type": "ext", "name": ext, "ext": ext}
    return write_answer("ext.max_contacts.set", a, dict(base, max_contacts=cur_max_contacts(ext)), dict(base, max_contacts=str(v)), note)


def op_change_list(a):
    items = journal_load()
    return {"changes": [{k: c.get(k) for k in PUBLIC} for c in items[-SEC_MAX:][::-1]]}


def get_change(a):
    cid = a.get("change_id")
    if not isinstance(cid, str) or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", cid):
        raise Err("not_found", "no such change")
    items = journal_load()
    for i, c in enumerate(items):
        if c["change_id"] == cid:
            return items, i, c
    raise Err("not_found", "no such change")


def op_change_get(a):
    _, _, c = get_change(a)
    return dict({k: c.get(k) for k in PUBLIC}, diff=c.get("diff", []))


def op_change_rollback(a):
    dry, by, reason = write_args(a)
    items, i, c = get_change(a)
    if c.get("op") in NO_ROLLBACK:
        raise Err("conflict", NO_ROLLBACK[c["op"]])
    if c.get("rolled_back"):
        raise Err("conflict", "this change is already rolled back")
    if not c.get("rollbackable"):
        raise Err("conflict", "this change cannot be rolled back (it is itself a rollback or was undone)")
    try:
        with open(os.path.join(CHANGES_DIR, c["change_id"], "before.json"), encoding="utf-8") as f:
            snap = json.load(f)
    except (OSError, ValueError):
        raise Err("conflict", "the snapshot of this change is missing")
    later = {x["change_id"]: x for x in items[i + 1:]}
    for x in items[i + 1:]:
        if not set(x.get("objects", [])) & set(c.get("objects", [])):
            continue
        if x.get("rolled_back"):
            continue
        if x.get("rollback_of") in later:          # a newer change that was itself rolled back: net zero
            continue
        raise Err("conflict", f"change {x['change_id']} changed the same object later; roll it back first")
    cur = read_snap(snap)
    if state_of(cur) != state_of(c["after"]) or (snap["type"] == "route" and
                                                  sorted(r["pattern"] for r in cur["rows"]) != sorted(r["pattern"] for r in c["after"]["rows"])):
        raise Err("conflict", "the object was changed outside the portal since this change; check restrictions.get")
    diff = diff_of(cur, snap)
    res = {"change_id": None, "applied": False, "diff": diff, "reloaded": False}
    if dry:
        log("change.rollback", "ok", f"dry_run=true of={c['change_id']}")
        return res
    fd = lock()
    try:
        if snap["type"] == "jail":
            protection_guard()
            cur = read_snap(snap)
            snap = dict(snap, jails=cur["jails"], chains=cur["chains"])   # verify against today's jails / chains
        cid, diff = do_write("change.rollback", cur, snap, by, reason, rollback_of=c["change_id"])
    finally:
        os.close(fd)
    res.update(change_id=cid, applied=True, diff=diff, reloaded=True)
    return res


# ---------- v7: stage C steps C3 (PIN sets, fail2ban) + C4 (lockdown) ----------
NO_ROLLBACK = {
    "pin.add": "PIN changes cannot be rolled back (PIN values are never stored); use pin.add / pin.clear",
    "pin.clear": "PIN changes cannot be rolled back (PIN values are never stored); use pin.add / pin.clear",
    "fail2ban.unban": "an unban cannot be rolled back (there is no manual ban)",
    "lockdown": "a lockdown change cannot be rolled back; call lockdown with the opposite \"on\"",
}
F2B_DROPIN = "/etc/fail2ban/jail.d/zz-pbx-hardening.local"     # read after jail.local (generated by the FreePBX sysadmin module)
JAIL_FIELDS = {"bantime_s": "bantime", "findtime_s": "findtime", "maxretry": "maxretry"}
JAIL_LIMITS = {"bantime_s": (60, 604800), "findtime_s": (60, 86400), "maxretry": (1, 50)}
PIN_MAX = 200
LOCKDOWN_RATE = STATE + "/lockdown-rate.json"   # separate sliding hour limit: the red button must not hit the limit of other writes
LOCKDOWN_LIMIT = 20
LOCKDOWN_STATE = STATE + "/lockdown.json"       # since / by / reason / change_id / baseline routing of the test numbers
LOCKDOWN_CONF = "/etc/asterisk/pbx-portal-lockdown.conf"
EXT_CUSTOM = "/etc/asterisk/extensions_custom.conf"
LOCKDOWN_INCLUDE = "#tryinclude pbx-portal-lockdown.conf"
LOCKDOWN_CTX = "portal-lockdown"
LOCKDOWN_OFF_TEXT = ("; pbx-portal-helper: portal lockdown (red button) is OFF. This file stays empty unless the lockdown is on.\n"
                     "; It is #tryinclude'd from extensions_custom.conf. Lift a lockdown by hand: put this text back and run\n"
                     ";   asterisk -rx 'dialplan reload'\n")
BLOCKED_TESTS = ("0501234567", "+441234567", "1800800800")
EMERGENCY_TESTS = ("112", "100", "101", "102")
LOCKDOWN_PAT_RE = re.compile(r"[0-9XZN.+*#\[\]\-!]{1,40}")


def protection_guard():
    """fail2ban-client reload would drop the temporary ignoreip of a running ext.rotate_secret (v3)."""
    try:
        busy = any(n.endswith(".json") for n in os.listdir(PROTECT_DIR))
    except OSError:
        busy = False
    if busy:
        raise Err("locked", "a password-rotation protection is active; try again later")


def do_special(op, objects, diff, summary, by, reason, apply, verify, undo, before, rate=None, cid=None):
    """Journal + apply + verify for changes that have no reusable snapshot (PIN, unban, lockdown): rollbackable false.
    apply() raises Err(reload_failed / internal); verify() -> True / False; undo() restores the previous state (or None)."""
    stamps = take_rate(*(rate or (WRITE_RATE, WRITE_LIMIT)))
    cid = cid or new_change_id()
    d = os.path.join(CHANGES_DIR, cid)
    os.makedirs(d, mode=0o700)
    atomic_write(os.path.join(d, "before.json"), json.dumps(before, ensure_ascii=False), 0o600)
    rec = {"change_id": cid, "at": now_iso(), "ts": time.time(), "op": op, "by": by, "reason": reason, "summary": summary,
           "rollbackable": False, "rolled_back": False, "diff": diff, "objects": objects}
    items = journal_load()
    items.append(rec)
    journal_save(items)
    atomic_write((rate or (WRITE_RATE,))[0], json.dumps(stamps), 0o600)

    def fail(code, msg):
        done = False
        if undo:
            try:
                undo()
                done = True
            except Exception:
                pass
        items2 = journal_load()
        for c in items2:
            if c["change_id"] == cid:
                c["rolled_back"] = done
                c["summary"] += f" ({'undone' if done else 'failed'}: {code})"
        journal_save(items2)
        log(op, code, f"change={cid} {'undone' if done else 'not undone'}")
        raise Err(code, msg + ("; the previous state is restored" if done else ""))

    try:
        apply()
    except Err as e:
        fail(e.code if e.code in ("reload_failed",) else "internal", e.msg)
    except Exception:
        fail("internal", "the change was not accepted")
    try:
        ok = verify()
    except Exception:
        ok = False
    if not ok:
        fail("verify_failed", "the PBX does not show the expected state")
    log(op, "ok", f"dry_run=false change={cid} {summary}")
    return cid


# --- PIN sets (values only in memory of one call; never in an answer, diff, snapshot, journal or log) ---
def php_call(obj):
    r = run(["php", "-r", PHP_WRITE], timeout=30, input=json.dumps(obj))
    lines = r.stdout.strip().splitlines()
    if r.returncode not in (0, 151) or not lines or lines[-1].strip() != "OK":
        raise Err("internal", "FreePBX write failed")
    return lines[:-1]


def find_pinset(pid):
    if isinstance(pid, bool) or not isinstance(pid, int) or not 1 <= pid <= 999999:
        raise Err("unknown_pinset", "no such PIN set")
    for p in cfg_pinsets():
        if str(p["id"]) == str(pid):
            return {"id": pid, "pins": p["pins"], "description": p["description"]}
    raise Err("unknown_pinset", "no such PIN set")


def pin_check(pin):
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{4,8}", pin):
        raise Err("bad_request", "pin must be 4..8 digits")
    d = [int(c) for c in pin]
    if len({(d[i + 1] - d[i]) % 10 for i in range(len(d) - 1)}) == 1:      # 0000, 1234, 4321, 7890, 2468 ...
        raise Err("bad_request", "PIN is too simple")


def pinset_raw(pid):
    out = php_call({"action": "pinset_get", "id": pid})
    try:
        obj = json.loads(out[-1])
    except (IndexError, ValueError):
        raise Err("internal", "cannot read the PIN set")
    if not obj.get("exists"):
        raise Err("unknown_pinset", "no such PIN set")
    return [p.strip() for p in str(obj.get("passwords") or "").split("\n") if p.strip()]


def pin_counts(pid):
    """(PINs in the database, PINs Asterisk checks against = astdb PINSETS/<id>) — counts only."""
    db = next((p["pins"] for p in cfg_pinsets() if str(p["id"]) == str(pid)), None)
    out = run(["asterisk", "-rx", f"database show PINSETS/{int(pid)}"]).stdout
    ast = len(re.findall(rf"^/PINSETS/{int(pid)}/\S+\s*:", out, re.M))
    return db, ast


def pin_write(op, a, ps, new_of, summary):
    """Real pin.add / pin.clear under lock(): new_of(pins) -> new list (or raises)."""
    dry, by, reason = write_args(a)
    fd = lock()
    pins = new = None
    try:
        pins = pinset_raw(ps["id"])
        new = new_of(pins)
        n0, n1 = len(pins), len(new)
        diff = [] if n0 == n1 == 0 else [{"object": f"pinset:{ps['id']}", "field": "pins", "before": n0, "after": n1}]
        if not diff:
            log(op, "ok", "dry_run=false nochange")
            return {"change_id": None, "applied": False, "diff": [], "reloaded": False}

        def put(lst):
            php_call({"action": "pinset_put", "id": ps["id"], "passwords": "\n".join(lst)})
            if not fw_reload():
                raise Err("reload_failed", "fwconsole reload failed")

        cid = do_special(op, [f"pinset:{ps['id']}"], diff, summary, by, reason,
                         apply=lambda: put(new), verify=lambda: pin_counts(ps["id"]) == (n1, n1),
                         undo=lambda: put(pins), before={"type": "pinset", "name": str(ps["id"]), "pinset": ps["id"], "pins": n0})
        return {"change_id": cid, "applied": True, "diff": diff, "reloaded": True}
    finally:
        pins = new = None
        os.close(fd)


def op_pin_add(a):
    dry, by, reason = write_args(a)
    ps = find_pinset(a.get("pinset"))
    pin = a.get("pin")
    if not dry and pin is None:
        raise Err("bad_request", "pin is required when dry_run is false")
    if pin is not None:
        pin_check(pin)                           # format only; the value is not kept, not logged
    if ps["pins"] >= PIN_MAX:
        raise Err("bad_request", f"a PIN set holds at most {PIN_MAX} PINs")
    if dry:
        log("pin.add", "ok", "dry_run=true")
        return {"change_id": None, "applied": False, "reloaded": False,
                "diff": [{"object": f"pinset:{ps['id']}", "field": "pins", "before": ps["pins"], "after": ps["pins"] + 1}]}

    def add(pins):
        if pin in pins:
            raise Err("conflict", "this PIN is already in the set")
        return pins + [pin]
    return pin_write("pin.add", a, ps, add, f"pinset {ps['id']}: +1 PIN")


def op_pin_clear(a):
    dry, by, reason = write_args(a)
    ps = find_pinset(a.get("pinset"))
    if dry or ps["pins"] == 0:
        log("pin.clear", "ok", f"dry_run={'true' if dry else 'false'}{' nochange' if ps['pins'] == 0 else ''}")
        return {"change_id": None, "applied": False, "reloaded": False,
                "diff": [] if ps["pins"] == 0 else [{"object": f"pinset:{ps['id']}", "field": "pins", "before": ps["pins"], "after": 0}]}
    return pin_write("pin.clear", a, ps, lambda pins: [], f"pinset {ps['id']}: all {ps['pins']} PINs removed")


# --- fail2ban ---
def f2b_jails():
    m = re.search(r"Jail list:\s*(.*)", f2b("status") or "")
    return [j.strip() for j in m.group(1).split(",") if j.strip()] if m else []


def f2b_chains():
    out = set()
    for tool in ("iptables", "ip6tables"):
        if shutil.which(tool, path=ENV["PATH"]):
            for m in re.finditer(r"^-N ((?:fail2ban|f2b)-\S+)", run([tool, "-S"], timeout=10).stdout, re.M):
                out.add(f"{tool}:{m.group(1)}")
    return out


def jail_values(jail):
    out = {}
    for f, k in JAIL_FIELDS.items():
        m = re.search(r"(-?\d+)", f2b("get", jail, k) or "")
        out[f] = int(m.group(1)) if m else None
    return out


def f2b_dropin_read():
    try:
        with open(F2B_DROPIN, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def _section(lines, jail):
    start = None
    for i, l in enumerate(lines):
        s = l.strip()
        if re.fullmatch(r"\[[^\]]+\]", s):
            if start is not None:
                return start, i
            if s[1:-1].strip() == jail:
                start = i
    return (start, len(lines)) if start is not None else (None, None)


def jail_keys(text, jail):
    """bantime / findtime / maxretry as written in the drop-in section of the jail (None = not set there)."""
    lines = text.splitlines()
    s, e = _section(lines, jail)
    out = {k: None for k in JAIL_FIELDS.values()}
    for l in (lines[s + 1:e] if s is not None else []):
        m = re.match(r"^\s*(bantime|findtime|maxretry)\s*[=:]\s*(.*?)\s*$", l)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def jail_set_keys(text, jail, keys):
    """The drop-in with only these keys of [jail] changed (None = remove the key); other lines and sections stay as they are."""
    lines = text.splitlines()
    s, e = _section(lines, jail)
    if s is None:
        if all(v is None for v in keys.values()):
            return text
        add = ["", "# set from the portal (pbx-portal-helper fail2ban.set)", f"[{jail}]"] + [f"{k:<8} = {v}" for k, v in keys.items() if v is not None]
        return "\n".join(lines + add) + "\n"
    body, done = [], set()
    for l in lines[s + 1:e]:
        m = re.match(r"^\s*(bantime|findtime|maxretry)\s*[=:]", l)
        if m and m.group(1) in keys:
            k = m.group(1)
            if keys[k] is not None and k not in done:
                body.append(f"{k:<8} = {keys[k]}")
                done.add(k)
            continue
        body.append(l)
    missing = [f"{k:<8} = {v}" for k, v in keys.items() if v is not None and k not in done]
    if missing:                                  # after the last "key = value" line of the section (not after a comment of the next one)
        j = max([i + 1 for i, l in enumerate(body) if l.strip() and not l.lstrip().startswith(("#", ";"))] or [0])
        body = body[:j] + missing + body[j:]
    return "\n".join(lines[:s + 1] + body + lines[e:]) + "\n"


def op_fail2ban_set(a):
    jail = a.get("jail")
    if not isinstance(jail, str) or not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", jail) or jail not in f2b_jails():
        raise Err("unknown_jail", "no such fail2ban jail")
    want = {}
    for f, (lo, hi) in JAIL_LIMITS.items():
        if f in a:
            v = a[f]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise Err("bad_request", f"{f} must be an integer {lo}..{hi}")
            want[f] = v
    if not want:
        raise Err("bad_request", "give at least one of bantime_s, findtime_s, maxretry")
    before = read_snap({"type": "jail", "name": jail})
    if None in before["values"].values():
        raise Err("internal", "cannot read the jail settings")
    keys, values = dict(before["keys"]), dict(before["values"])
    for f, v in want.items():
        keys[JAIL_FIELDS[f]], values[f] = str(v), v
    return write_answer("fail2ban.set", a, before, dict(before, keys=keys, values=values))


def banned_in(ip):
    out = []
    for j in f2b_jails():
        m = re.search(r"Banned IP list:\s*(.*)", f2b("status", j) or "")
        for x in (m.group(1).split() if m else []):
            try:
                if str(ipaddress.ip_address(x)) == ip:
                    out.append(j)
                    break
            except ValueError:
                pass
    return out


def op_fail2ban_unban(a):
    dry, by, reason = write_args(a)
    raw = a.get("ip")
    try:
        if not isinstance(raw, str) or len(raw) > 64:
            raise ValueError
        ip = str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        raise Err("bad_request", "ip must be an IPv4 or IPv6 address")
    jails = banned_in(ip)
    res = {"change_id": None, "applied": False, "reloaded": False,
           "diff": [{"object": f"ban:{ip}", "field": "jails", "before": jails, "after": []}] if jails else []}
    if dry or not jails:
        log("fail2ban.unban", "ok", f"dry_run={'true' if dry else 'false'}{'' if jails else ' nochange'}")
        return res
    fd = lock()
    try:
        jails = banned_in(ip)
        if not jails:
            res["diff"] = []
            return res
        diff = [{"object": f"ban:{ip}", "field": "jails", "before": jails, "after": []}]

        def apply():
            for j in jails:
                f2b("set", j, "unbanip", ip)
        cid = do_special("fail2ban.unban", [f"ban:{ip}"], diff, f"unban {ip}: {', '.join(jails)}", by, reason,
                         apply=apply, verify=lambda: banned_in(ip) == [], undo=None, before={"type": "ban", "ip": ip, "jails": jails})
    finally:
        os.close(fd)
    res.update(change_id=cid, applied=True, diff=diff)
    return res


# --- lockdown ("red button"): dialplan overlay, FreePBX routes / trunks are not touched ---
def lockdown_installed():
    try:
        with open(EXT_CUSTOM, encoding="utf-8") as f:
            return any(l.strip() == LOCKDOWN_INCLUDE for l in f)
    except OSError:
        return False


def lockdown_conf_text():
    try:
        with open(LOCKDOWN_CONF, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def lockdown_on():
    return f"[{LOCKDOWN_CTX}]" in lockdown_conf_text()


def lockdown_meta():
    try:
        with open(LOCKDOWN_STATE, encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def lockdown_public():
    if not lockdown_on():
        return {"on": False}
    m = lockdown_meta() if lockdown_meta().get("on") else {}
    return {"on": True, "since": m.get("since"), "by": m.get("by"), "reason": m.get("reason")}


def first_ctx(num):
    """The context that wins for a number dialled from a phone (dialplan show lists matches in search order)."""
    out = run(["asterisk", "-rx", f"dialplan show {num}@from-internal"]).stdout
    m = re.search(r"^\[ (?:Included c|C)ontext '([^']+)'", out, re.M)
    return m.group(1) if m else None


def dialplan_reload():
    r = run(["asterisk", "-rx", "dialplan reload"], timeout=30)
    if r.returncode != 0:
        raise Err("reload_failed", "dialplan reload failed")


def lockdown_routes():
    """(emergency route ids, dial patterns of every other route)"""
    em = [int(r) for r, e in sql_rows("SELECT route_id, emergency_route FROM outbound_routes", 2) if (e or "").upper() == "YES"]
    pats = []
    for rid, pre, pas in sql_rows("SELECT route_id, match_pattern_prefix, match_pattern_pass FROM outbound_route_patterns", 3):
        p = (pre or "") + (pas or "")
        if int(rid) in em or not LOCKDOWN_PAT_RE.fullmatch(p):
            continue
        p = ("_" + p) if re.search(r"[XZN.\[!]", p) else p
        if p not in pats:
            pats.append(p)
    return em, pats


def lockdown_on_text(em, pats, cid, since):
    lines = [f"; pbx-portal-helper: portal lockdown (red button) is ON since {since}, change {cid}. Generated - do not edit.",
             "; All outgoing calls through trunks are refused; the emergency route(s) below stay first. Lift it from the portal",
             "; (lockdown on=false) or by hand: replace this file with an empty one and run  asterisk -rx 'dialplan reload'",
             "[outbound-allroutes-custom]"]
    lines += [f"include => outrt-{i}" for i in em] + [f"include => {LOCKDOWN_CTX}", "", f"[{LOCKDOWN_CTX}]"]
    for p in ["_X.", "_+X."] + [p for p in pats if p not in ("_X.", "_+X.")]:
        lines += [f"exten => {p},1,Noop(portal lockdown: outgoing calls are blocked)", " same => n,Progress()",
                  " same => n,Playback(ss-noservice,noanswer)", " same => n,Congestion(5)", " same => n,Hangup(21)"]
    return "\n".join(lines) + "\n"


def active_outgoing():
    """Outgoing legs on trunks now (AppDial channels of trunk endpoints), or None if not determinable."""
    try:
        names = [n for (n,) in sql_rows("SELECT channelid FROM trunks", 1) if n]
        r = run(["asterisk", "-rx", "core show channels concise"])
        if r.returncode != 0:
            return None
        return sum(1 for l in r.stdout.splitlines() if len(l.split("!")) > 5 and l.split("!")[5] == "AppDial"
                   and any(l.split("!")[0].startswith(f"PJSIP/{t}-") or l.split("!")[0].startswith(f"SIP/{t}-") for t in names))
    except Exception:
        return None


def op_lockdown(a):
    on = a.get("on")
    if not isinstance(on, bool):
        raise Err("bad_request", "on must be true or false")
    dry, by, reason = write_args(a)
    cur = lockdown_on()
    res = {"change_id": None, "applied": False, "reloaded": False,
           "diff": [] if cur == on else [{"object": "lockdown", "field": "on", "before": cur, "after": on}]}
    if on and not cur:
        n = active_outgoing()
        if n is not None:
            res["note"] = f"{n} active outgoing calls are not cut"
    if dry or cur == on:
        log("lockdown", "ok", f"dry_run={'true' if dry else 'false'}{' nochange' if cur == on else ''}")
        return res
    if not lockdown_installed():
        raise Err("internal", "lockdown is not installed on this PBX (include line missing in extensions_custom.conf)")
    fd = lock(wait=60)                           # in an incident wait for a running change instead of failing
    try:
        if lockdown_on() == on:
            res["diff"] = []
            return res
        old_text, old_meta = lockdown_conf_text(), lockdown_meta()
        em, pats = lockdown_routes()
        if on and not em:
            raise Err("conflict", "no emergency route: a lockdown would block 112")
        em_ctx = {f"outrt-{i}" for i in em}
        internal = [e for e, _ in extensions()][:1]
        cid, since = new_change_id(), now_iso()
        if on:
            baseline = {n: first_ctx(n) for n in BLOCKED_TESTS + EMERGENCY_TESTS + tuple(internal)}
            meta = {"on": True, "since": since, "by": by, "reason": reason, "change_id": cid, "baseline": baseline}
            text = lockdown_on_text(em, pats, cid, since)
        else:
            baseline = old_meta.get("baseline") or {}
            meta = {"on": False, "last": {k: old_meta.get(k) for k in ("since", "by", "reason", "change_id")}, "off_at": since, "off_by": by}
            text = LOCKDOWN_OFF_TEXT
        diffs = []

        def put(t, m):
            atomic_write(LOCKDOWN_CONF, t, 0o644)
            atomic_write(LOCKDOWN_STATE, json.dumps(m, ensure_ascii=False), 0o600)
            dialplan_reload()

        def verify():
            now = {n: first_ctx(n) for n in BLOCKED_TESTS + EMERGENCY_TESTS + tuple(internal)}
            if on:
                if now["112"] not in em_ctx:
                    return False
                if any(baseline.get(n) in em_ctx and now[n] != baseline[n] for n in EMERGENCY_TESTS):
                    return False
                if any(baseline.get(e) and now[e] != baseline[e] for e in internal):
                    return False                  # internal calls must not change
                return lockdown_on() and all(now[n] == LOCKDOWN_CTX for n in BLOCKED_TESTS)
            # OFF: the overlay must be gone; nothing else can get worse by removing it
            if lockdown_on() or LOCKDOWN_CTX in now.values():
                return False
            # routes edited in FreePBX during the lockdown are not ours to judge: report, do not fail
            diffs.extend(f"{n}: {baseline[n]} → {now[n]}" for n in now if baseline.get(n) and now[n] != baseline[n])
            return True

        diff = [{"object": "lockdown", "field": "on", "before": not on, "after": on}]
        do_special("lockdown", ["lockdown"], diff, "lockdown ON" if on else "lockdown OFF", by, reason,
                   apply=lambda: put(text, meta), verify=verify, undo=lambda: put(old_text, old_meta),
                   before={"type": "lockdown", "on": not on, "since": old_meta.get("since") if not on else None},
                   rate=(LOCKDOWN_RATE, LOCKDOWN_LIMIT), cid=cid)
    finally:
        os.close(fd)
    res.update(change_id=cid, applied=True, diff=diff, reloaded=True)
    if diffs:
        res["note"] = "routing differs from before the lockdown (routes changed meanwhile?): " + "; ".join(diffs)
    return res


def op_security_status(a):
    sec_rate()
    sshd = sshd_t()
    f2b_cfg = sorted(l for l in (f2b("-d", timeout=15) or "").splitlines() if l.strip())
    backups = sorted(glob.glob(BACKUP_GLOB, recursive=True), key=os.path.getmtime)
    return {
        "fail2ban": sec_fail2ban(),
        "firewall": sec_firewall(),                 # v8
        "ports": sec_ports(),
        "config_hash": {
            "extensions": chash(cfg_extensions()), "trunks": chash(cfg_trunks()), "outbound_routes": chash(cfg_routes()),
            "pinsets": chash(cfg_pinsets()), "pjsip_settings": chash(cfg_pjsip_settings()), "ampusers": chash(cfg_ampusers()),
            "sshd": chash(sorted(sshd)), "fail2ban": chash(f2b_cfg)},
        "admins": sorted(cfg_ampusers())[:SEC_MAX],
        "ssh": sec_ssh(sshd),
        "versions": sec_versions(),
        "backup": {"last_at": now_iso(os.path.getmtime(backups[-1])) if backups else None},
    }


# ---------- v9: call.originate ----------
# Linphone (Android / iOS) registers with push parameters: pn-prid is a long token (142 chars seen, with "_"), 19.11.2026
URI_RE = re.compile(r"sip:[A-Za-z0-9_.+-]{1,32}@[0-9A-Fa-f.:\[\]]{3,47}(?::\d{1,5})?(?:;[A-Za-z0-9=._:%+~\-]{1,256}){0,12}")
URI_MAX = 512


def contact_uri(ext, key):
    """The contact URI of one registered contact (astdb registrar/contact/<ext>;@<key>), validated — it goes into a call file."""
    r = run(["asterisk", "-rx", f"database get registrar/contact {ext};@{key}"], timeout=10)
    m = re.match(r"^Value:\s*(\{.*\})\s*$", r.stdout.strip())
    if not m:
        return None
    try:
        uri = str(json.loads(m.group(1)).get("uri", ""))
    except ValueError:
        return None
    return uri if len(uri) <= URI_MAX and URI_RE.fullmatch(uri) else None


def mask_number(n):
    return ("x" * max(0, len(n) - 3)) + n[-3:]


def op_call_originate(a):
    ext, number = a["ext"], a["number"]
    if not isinstance(ext, (str, int)) or isinstance(ext, bool):
        raise Err("bad_request", "ext must be digits")
    ext = str(ext)
    if not isinstance(number, str):
        raise Err("bad_request", "number must be a string")
    if number.startswith("+") or number.lstrip("*").startswith("00") or number.lstrip("*") in EMERGENCY:
        raise Err("not_dialable", "the PBX does not dial this number from the portal")
    if not re.fullmatch(r"\*?\d{4,10}", number):
        raise Err("bad_request", "number must be 4-10 digits")
    if not re.fullmatch(r"[0-9]{2,6}", ext) or ext not in {e for e, _ in extensions()}:
        raise Err("unknown_ext", "no such extension")
    contact = a.get("contact")
    if contact is not None:
        if not isinstance(contact, dict) or not set(contact) <= {"ip", "port"} or "ip" not in contact:
            raise Err("bad_request", "contact must be {ip, port}")
        port = contact.get("port")
        if not isinstance(contact["ip"], str) or (port is not None and (not isinstance(port, int) or isinstance(port, bool))):
            raise Err("bad_request", "contact must be {ip, port}")
    regs = [c for c in contacts_db(ext) if c["expiration_time"] == 0 or c["expiration_time"] > time.time()]
    if not regs:
        raise Err("no_device", "no device is registered on this extension")
    if contact is not None:
        hit = next((c for c in regs if c["ip"] == contact["ip"] and c["port"] == contact.get("port")), None)
        if hit is None:
            raise Err("no_device", "this device is not registered on the extension")
        uri = contact_uri(ext, hit["key"])
        if uri is None:
            raise Err("no_device", "cannot address this device")
        channel, ringing, ip = f"PJSIP/{ext}/{uri}", 1, hit["ip"]
    else:
        channel, ringing, ip = f"PJSIP/{ext}", len(regs), "all"
    callfile = os.path.join(SPOOL_OUT, f"portal-dial-{ext}.call")
    fd = lock()
    try:
        try:
            if time.time() - os.path.getmtime(callfile) > DIAL_RING_S + 60:
                os.unlink(callfile)                # our own file that pbx_spool never finished (should not happen): not a lock forever
        except OSError:
            pass
        if os.path.exists(callfile):
            raise Err("locked", "a call from the portal is already ringing on this extension")
        stamps = take_rate(DIAL_RATE, DIAL_LIMIT)
        body = (f"Channel: {channel}\n"
                f"CallerID: \"{DIAL_NAME}\" <{number}>\n"
                f"WaitTime: {DIAL_RING_S}\n"
                "MaxRetries: 0\n"
                "RetryTime: 60\n"
                "Account: portal-dial\n"
                "Context: from-internal\n"
                f"Extension: {number}\n"
                "Priority: 1\n"
                f"Setvar: REALCALLERIDNUM={ext}\n"
                f"Setvar: AMPUSER={ext}\n"
                "Setvar: __PORTAL_DIAL=1\n"
                "Archive: no\n")
        os.makedirs(SPOOL_TMP, exist_ok=True)
        tfd, tmp = tempfile.mkstemp(prefix=".portal-dial-", dir=SPOOL_TMP)
        try:
            with os.fdopen(tfd, "w", encoding="utf-8") as f:
                f.write(body)
            st = os.stat(SPOOL_OUT)
            os.chown(tmp, st.st_uid, st.st_gid)
            os.chmod(tmp, 0o640)
            os.rename(tmp, callfile)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        atomic_write(DIAL_RATE, json.dumps(stamps), 0o600)
    finally:
        os.close(fd)
    log("call.originate", "ok", f"ext={ext} number={mask_number(number)} contact={ip} ringing={ringing}")
    return {"ringing": ext, "contacts": ringing}


# op -> (handler, required args, optional args, timeout s)
OPS = {
    "status": (op_status, set(), set(), 20),
    "ext.list": (op_ext_list, set(), set(), 20),
    "phones.get": (op_phones_get, set(), set(), 20),
    "phones.put": (op_phones_put, {"phones"}, {"confirm_removals"}, 60),
    "template.get": (op_template_get, set(), set(), 20),
    "template.put": (op_template_put, {"xml"}, set(), 60),
    "prov.generate": (op_prov_generate, set(), set(), 60),
    "linphone.link": (op_linphone_link, {"ext"}, set(), 20),
    "cert.status": (op_cert_status, set(), set(), 20),
    "cert.csr": (op_cert_csr, set(), set(), 20),
    "cert.install": (op_cert_install, {"fullchain_pem"}, set(), 20),
    "ext.rotate_secret": (op_ext_rotate_secret, {"ext"}, {"protect"}, 85),      # portal waits 90 s
    "admin.password.set": (op_admin_password_set, {"password"}, set(), 60),
    "admin.password.status": (op_admin_password_status, set(), set(), 20),
    "security.status": (op_security_status, set(), set(), 40),                  # v4, read only, once per 20 s
    "restrictions.get": (op_restrictions_get, set(), set(), 20),                # v5, read only, once per 5 s
    "change.list": (op_change_list, set(), set(), 20),                          # v5, read only (v6: real journal)
    "change.get": (op_change_get, {"change_id"}, set(), 20),                   # v6, read only
    "route.patterns.set": (op_route_patterns_set, {"route", "patterns"}, {"dry_run", "by", "reason"}, 85),   # v6
    "trunk.maxchans.set": (op_trunk_maxchans_set, {"trunk", "maxchans"}, {"dry_run", "by", "reason"}, 85),   # v6
    "ext.max_contacts.set": (op_ext_max_contacts_set, {"ext", "max_contacts"}, {"dry_run", "by", "reason"}, 85),  # v6
    "change.rollback": (op_change_rollback, {"change_id"}, {"dry_run", "by", "reason"}, 85),  # v6
    "pin.add": (op_pin_add, {"pinset"}, {"pin", "dry_run", "by", "reason"}, 85),                 # v7 (C3)
    "pin.clear": (op_pin_clear, {"pinset"}, {"dry_run", "by", "reason"}, 85),                    # v7 (C3)
    "fail2ban.set": (op_fail2ban_set, {"jail"}, {"bantime_s", "findtime_s", "maxretry", "dry_run", "by", "reason"}, 85),  # v7 (C3)
    "fail2ban.unban": (op_fail2ban_unban, {"ip"}, {"dry_run", "by", "reason"}, 60),             # v7 (C3)
    "lockdown": (op_lockdown, {"on"}, {"dry_run", "by", "reason"}, 85),                          # v7 (C4), own limit 20/h
    "call.originate": (op_call_originate, {"ext", "number"}, {"contact"}, 20),                  # v9: own limit 60/h, 1 at a time per ext
}


def answer(obj, code):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    sys.exit(code)


def on_alarm(signum, frame):
    raise Err("internal", "timeout")


def sweep_protections():
    """v3: drop orphaned fail2ban exceptions (timer lost after a crash / reboot, or older than 30 min)."""
    try:
        if os.path.isdir(PROTECT_DIR) and any(n.endswith(".json") for n in os.listdir(PROTECT_DIR)):
            run([UNPROTECT, "sweep"], timeout=20)
    except Exception:
        pass


def main():
    op = "?"
    sweep_protections()
    try:
        raw = sys.stdin.buffer.read(MAX_IN + 1)
        if len(raw) > MAX_IN:
            raise Err("too_large", "request is larger than 300 KB")
        try:
            req = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise Err("bad_request", "request is not valid JSON")
        if not isinstance(req, dict) or "op" not in req or not set(req) <= {"op", "args"}:
            raise Err("bad_request", "expected {\"op\": ..., \"args\": {...}}")
        op = req["op"] if isinstance(req["op"], str) and req["op"] in OPS else "?"
        if op == "?":
            raise Err("bad_request", "unknown op")
        args = req.get("args", {})
        if not isinstance(args, dict):
            raise Err("bad_request", "args must be an object")
        handler, need, opt, limit = OPS[op]
        if not need <= set(args) or not set(args) <= need | opt:
            raise Err("bad_request", "unexpected or missing args")
        signal.signal(signal.SIGALRM, on_alarm)
        signal.alarm(limit)
        data = handler(args)
        signal.alarm(0)
        if op in ("status", "ext.list", "phones.get", "template.get", "cert.status", "admin.password.status", "security.status", "restrictions.get", "change.list", "change.get"):
            log(op, "ok")
        answer({"ok": True, "data": data}, 0)
    except Err as e:
        signal.alarm(0)
        try:
            log(op, e.code)
        except OSError:
            pass
        answer({"ok": False, "error": e.code, "message": e.msg}, 1)
    except Exception as e:  # never leak details (paths, values) to the caller
        signal.alarm(0)
        try:
            log(op, "internal", type(e).__name__)
        except OSError:
            pass
        answer({"ok": False, "error": "internal", "message": "internal error"}, 1)


if __name__ == "__main__":
    main()
