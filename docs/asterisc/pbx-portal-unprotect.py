#!/usr/bin/python3 -I
# pbx-portal-unprotect — the fail2ban protection of a phone's address while its extension's SIP secret changes (helper v3, 11.11.2026).
# Root only (not in sudoers): called by pbx-portal-helper and by its own systemd-run timer. The addresses are NEVER taken from the portal:
# only the source addresses of the extension's current registrations (contact URI host = packet source, rewrite_contact=yes).
#   add <ext>     add the contacts' addresses to the asterisk jail ignore list (unban if banned), save state, start the 30 s check timer;
#                 prints {"ips": N, "protected_s": S}
#   arm <ext>     after the new secret is live: remember every contact's expiration_time (a later, larger one = re-registered)
#   check <ext>   (timer) remove when every contact from those addresses re-registered, or after 30 min, or if never armed in 5 min
#   remove <ext> <reason>
#   sweep         remove orphaned protections (timer gone, expired) — pbx-portal-helper runs it on every start
# Runtime-only: fail2ban's `addignoreip` is not written to jail files, so a fail2ban restart also drops it.
import fcntl, ipaddress, json, os, re, subprocess, sys, time, datetime

JAIL = "asterisk-iptables"
DIR = "/var/lib/pbx-portal-helper/protect"
LOCK = "/run/lock/pbx-portal-protect.lock"
LOG = "/var/log/pbx-portal-helper.log"
SELF = "/usr/local/sbin/pbx-portal-unprotect"
PROTECT_S = 1800
ARM_GRACE_S = 300
ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "HOME": "/root"}


def run(cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)


def log(result, detail):
    d = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(f"{d} op=protect result={result} {detail}\n")


def contacts(ext=None):
    """[{ext, key, uri, ip, user_agent, expiration_time}] from astdb registrar/contact (full records, never truncated)."""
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
        uri = str(d.get("uri", ""))
        host = uri.split("@", 1)[-1].split(";", 1)[0].split(">", 1)[0]
        if host.startswith("["):
            ip = host[1:host.find("]")]
        else:
            ip = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        try:
            ip = str(ipaddress.ip_address(ip))
        except ValueError:
            ip = None
        try:
            exp = int(d.get("expiration_time", 0))
        except (TypeError, ValueError):
            exp = 0
        out.append({"ext": m.group(1), "key": m.group(2), "ip": ip, "user_agent": str(d.get("user_agent", "")), "expiration_time": exp})
    return out


def ignored():
    r = run(["fail2ban-client", "get", JAIL, "ignoreip"])
    if r.returncode != 0:
        raise RuntimeError("fail2ban")
    return set(re.findall(r"[|`]-\s*(\S+)", r.stdout))


def banned():
    r = run(["fail2ban-client", "status", JAIL])
    m = re.search(r"Banned IP list:\s*(.*)", r.stdout)
    return set(m.group(1).split()) if m else set()


def path(ext):
    return f"{DIR}/{ext}.json"


def unit(ext):
    return f"pbx-portal-protect-{ext}"


def load(ext):
    try:
        with open(path(ext)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(ext, st):
    tmp = path(ext) + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(st, f)
    os.replace(tmp, path(ext))


def all_states():
    try:
        return [n[:-5] for n in os.listdir(DIR) if n.endswith(".json")]
    except OSError:
        return []


def stop_timer(ext, service=True):
    # from inside the timer's own service (check) never stop the service: systemd would kill us half way
    units = [unit(ext) + ".timer"] + ([unit(ext) + ".service"] if service and not os.environ.get("INVOCATION_ID") else [])
    run(["systemctl", "stop"] + units)
    run(["systemctl", "reset-failed"] + units)


def remove(ext, reason):
    st = load(ext)
    if st is None:
        stop_timer(ext)
        return
    others = set()
    for e in all_states():
        if e != ext:
            o = load(e)
            if o:
                others.update(o.get("ips", []))
    gone = []
    for ip in st.get("ips", []):
        if ip in others:
            continue                                   # still protected for another extension
        if run(["fail2ban-client", "set", JAIL, "delignoreip", ip]).returncode == 0:
            gone.append(ip)
    os.unlink(path(ext))
    stop_timer(ext)
    log("removed", f"ext={ext} reason={reason} ips={','.join(gone) or '-'} held_s={int(time.time() - st.get('added_at', time.time()))}")


def add(ext):
    if ext in all_states():
        remove(ext, "replaced")                        # one active protection per extension
    ips = sorted({c["ip"] for c in contacts(ext) if c["ip"]})
    if not ips:
        log("none", f"ext={ext} no registered contacts")
        return {"ips": 0, "protected_s": 0}
    before = ignored()
    added = []
    for ip in ips:
        if ip in before:
            continue                                   # already ignored by the jail's own config: never removed by us
        if run(["fail2ban-client", "set", JAIL, "addignoreip", ip]).returncode != 0:
            for a in added:
                run(["fail2ban-client", "set", JAIL, "delignoreip", a])
            raise RuntimeError("addignoreip")
        added.append(ip)
    if not set(ips) <= ignored():
        for a in added:
            run(["fail2ban-client", "set", JAIL, "delignoreip", a])
        raise RuntimeError("verify")
    ban = banned()
    unbanned = [ip for ip in ips if ip in ban and run(["fail2ban-client", "set", JAIL, "unbanip", ip]).returncode == 0]
    now = time.time()
    save(ext, {"ext": ext, "ips": added, "preexisting": [ip for ip in ips if ip not in added], "added_at": now,
               "expires_at": now + PROTECT_S, "snapshot": None})
    stop_timer(ext)
    r = run(["systemd-run", f"--unit={unit(ext)}", "--on-active=30s", "--on-unit-active=30s", "--timer-property=AccuracySec=5s",
             f"--description=pbx-portal: fail2ban protection of ext {ext}", SELF, "check", ext])
    if r.returncode != 0:
        remove(ext, "timer_failed")
        raise RuntimeError("timer")
    log("added", f"ext={ext} ips={','.join(ips)} new={len(added)} unbanned={','.join(unbanned) or '-'} max_s={PROTECT_S}")
    return {"ips": len(ips), "protected_s": PROTECT_S}


def arm(ext):
    st = load(ext)
    if st is None:
        return
    st["snapshot"] = {c["key"]: c["expiration_time"] for c in contacts(ext)}
    st["armed_at"] = time.time()
    save(ext, st)


def check(ext):
    st = load(ext)
    if st is None:
        stop_timer(ext)
        return
    now = time.time()
    if now >= st["expires_at"]:
        return remove(ext, "timeout_30min")
    snap = st.get("snapshot")
    if snap is None:
        if now - st["added_at"] > ARM_GRACE_S:
            remove(ext, "never_armed")
        return
    watched = set(st["ips"]) | set(st.get("preexisting", []))
    cur = [c for c in contacts(ext) if c["ip"] in watched]
    if cur and all(c["key"] not in snap or c["expiration_time"] > snap[c["key"]] for c in cur):
        remove(ext, "reregistered")


def sweep():
    for ext in all_states():
        st = load(ext)
        timer = run(["systemctl", "is-active", unit(ext) + ".timer"]).stdout.strip()
        if st is None or time.time() >= st.get("expires_at", 0) or timer != "active":
            remove(ext, "orphan" if timer != "active" else "timeout_30min")


def main():
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    a = sys.argv[1:]
    if not a or a[0] not in ("add", "arm", "check", "remove", "sweep") or (a[0] != "sweep" and (len(a) < 2 or not re.fullmatch(r"[0-9]{2,6}", a[1]))):
        print(json.dumps({"error": "usage"}))
        sys.exit(2)
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        if a[0] == "add":
            print(json.dumps(add(a[1])))
        elif a[0] == "arm":
            arm(a[1])
        elif a[0] == "check":
            check(a[1])
        elif a[0] == "remove":
            remove(a[1], re.sub(r"[^a-z_]", "", a[2]) if len(a) > 2 else "manual")
        else:
            sweep()
    except Exception as e:
        log("error", f"cmd={a[0]} {type(e).__name__}:{e}")
        print(json.dumps({"error": type(e).__name__}))
        sys.exit(1)


if __name__ == "__main__":
    main()
