"""
«ניהול» → «אבחון מערכת» (owner 2026-10-17): the state of the portal's own server and services.

`quick()` — cheap, for the page (refreshed every 30 s while it is open, cached 15 s here): read from Linux itself
(/proc, statvfs — no extra dependency), systemd (`systemctl show`, no sudo), PostgreSQL / Redis statistics and our own
tables. Never an external call, never a heavy query.

`full()` — the «בדיקה מלאה» button: real round trips with a timeout each, run together (one at a time for the whole
portal — a Redis lock): DB read / write, Redis read / write, a Celery task there and back, the beat's schedule, a disk
write speed test, the internet (DNS + HTTPS), the system SMTP (connect + EHLO only — no login, nothing sent), the portal
through nginx, time sync, `pip check`, the services' errors in the journal, folder sizes, the certificate, the modules.
Priority / Acronis / customers' systems are never called (paid / production / not ours).

Every part is computed on its own: a failure shows as that part's error, never breaks the page. A finding is
{key, level warn|error, title, detail}; `warnings` of `quick()` are what the page shows on top.
"""
import asyncio
import logging
import os
import platform
import shutil
import socket
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)
BACKEND = Path(__file__).resolve().parents[2]          # …/backend
ROOT = BACKEND.parent
UNITS = ["servicedesk-api", "servicedesk-worker", "servicedesk-beat", "nginx", "redis-server", "cloudflared"]
UNIT_LABELS = {"servicedesk-api": "שרת ה-API של הפורטל", "servicedesk-worker": "Celery worker (משימות ברקע)",
               "servicedesk-beat": "Celery beat (תזמון)", "nginx": "nginx (שרת האינטרנט)", "redis-server": "Redis (תורים ומטמון)",
               "cloudflared": "Cloudflare Tunnel", "postgresql": "PostgreSQL (מסד הנתונים)"}
_cache: dict = {"at": 0.0, "data": None}
CACHE_SECONDS = 15


# ---------------------------------------------------------------- small readers

def _read(path: str) -> str:
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def _human(n: Optional[float]) -> str:
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def _run(cmd: list[str], timeout: float = 5) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def _cpu_times() -> tuple[int, int]:
    parts = _read("/proc/stat").split("\n", 1)[0].split()[1:]
    vals = [int(x) for x in parts] if parts else [0]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return sum(vals), idle


def _cpu_percent(sample: float = 0.25) -> Optional[float]:
    t1, i1 = _cpu_times()
    time.sleep(sample)
    t2, i2 = _cpu_times()
    return round(100 * (1 - (i2 - i1) / (t2 - t1)), 1) if t2 > t1 else None


def _meminfo() -> dict:
    out = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        try:
            out[k] = int(v.strip().split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    return out


def _processes() -> dict:
    """RSS / count of the portal's own processes (uvicorn, celery worker / beat) — one pass over /proc."""
    groups = {"api": [0, 0], "worker": [0, 0], "beat": [0, 0]}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        cmd = _read(f"/proc/{pid}/cmdline").replace("\0", " ")
        if str(BACKEND) not in cmd and "app.main" not in cmd and "app.celery_app" not in cmd:
            continue
        g = "api" if "uvicorn" in cmd else "beat" if " beat" in cmd else "worker" if " worker" in cmd else None
        if not g:
            continue
        for line in _read(f"/proc/{pid}/status").splitlines():
            if line.startswith("VmRSS:"):
                groups[g][0] += int(line.split()[1]) * 1024
                groups[g][1] += 1
    return {k: {"rss": v[0], "rss_h": _human(v[0]), "count": v[1]} for k, v in groups.items()}


def _units() -> list[dict]:
    pg = [u.split()[0] for u in _run(["systemctl", "list-units", "postgresql@*", "--no-legend", "--plain", "--all"])[1].splitlines() if u.strip()]
    names = UNITS + (pg or ["postgresql"])
    code, out = _run(["systemctl", "show", *names, "-p", "Id,LoadState,ActiveState,SubState,ActiveEnterTimestampMonotonic,NRestarts,MemoryCurrent,MainPID"])
    boot = time.time() - float((_read("/proc/uptime").split() or ["0"])[0])
    rows, cur = [], {}
    for line in (out + "\n").splitlines():
        if not line.strip():
            if cur:
                rows.append(cur)
            cur = {}
            continue
        k, _, v = line.partition("=")
        cur[k] = v
    out_rows = []
    for r in rows:
        uid = (r.get("Id") or "").removesuffix(".service")
        if r.get("LoadState") == "not-found":
            if uid == "cloudflared":
                continue                             # optional: only when remote access uses it
            out_rows.append({"unit": uid, "label": UNIT_LABELS.get(uid, uid), "state": "missing"})
            continue
        mem = r.get("MemoryCurrent")
        mono = r.get("ActiveEnterTimestampMonotonic") or "0"
        # the monotonic µs since boot → a real time (the text form is in the server's own time zone)
        since = datetime.fromtimestamp(boot + int(mono) / 1e6, timezone.utc).isoformat(timespec="seconds") if mono.isdigit() and int(mono) else ""
        out_rows.append({"unit": uid, "label": UNIT_LABELS.get(uid.split("@")[0], UNIT_LABELS.get(uid, uid)),
                         "state": r.get("ActiveState"), "sub": r.get("SubState"), "since": since or None,
                         "restarts": int(r.get("NRestarts") or 0) if (r.get("NRestarts") or "").isdigit() else None,
                         "memory": int(mem) if mem and mem.isdigit() else None,
                         "memory_h": _human(int(mem)) if mem and mem.isdigit() else None})
    return out_rows


def _disks(extra: list[str]) -> list[dict]:
    seen, out = set(), []
    for label, path in [("מערכת (/)", "/"), ("תיקיית הפורטל", str(ROOT))] + [(lbl, p) for lbl, p in extra]:
        try:
            st = os.statvfs(path)
            dev = os.stat(path).st_dev
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        used_pct = round(100 * (total - free) / total, 1) if total else None
        inodes = round(100 * (st.f_files - st.f_favail) / st.f_files, 1) if st.f_files else None
        out.append({"label": label, "path": path, "total": total, "free": free, "total_h": _human(total), "free_h": _human(free),
                    "used_pct": used_pct, "inodes_pct": inodes})
    return out


def _os_name() -> str:
    for line in _read("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    return platform.platform()


def _server() -> dict:
    up = float((_read("/proc/uptime").split() or ["0"])[0])
    load = [float(x) for x in (_read("/proc/loadavg").split() or ["0", "0", "0"])[:3]]
    mem, cpus = _meminfo(), os.cpu_count() or 1
    total, avail = mem.get("MemTotal", 0), mem.get("MemAvailable", 0)
    swap_t, swap_f = mem.get("SwapTotal", 0), mem.get("SwapFree", 0)
    from app.version import VERSION
    return {"hostname": socket.gethostname(), "os": _os_name(), "kernel": platform.release(), "python": platform.python_version(),
            "version": VERSION, "uptime_s": int(up), "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cpu": {"count": cpus, "load": load, "load_pct": round(100 * load[0] / cpus, 0), "usage": _cpu_percent()},
            "memory": {"total": total, "total_h": _human(total), "available_h": _human(avail),
                       "used_pct": round(100 * (total - avail) / total, 1) if total else None,
                       "swap_total_h": _human(swap_t), "swap_used_pct": round(100 * (swap_t - swap_f) / swap_t, 1) if swap_t else None}}


# ---------------------------------------------------------------- database / redis / app

async def _database(db: AsyncSession) -> dict:
    out: dict[str, Any] = {}
    t0 = time.perf_counter()
    out["version"] = (await db.execute(text("SHOW server_version"))).scalar()
    out["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    size = (await db.execute(text("SELECT pg_database_size(current_database())"))).scalar() or 0
    out.update(size=size, size_h=_human(size))
    rows = (await db.execute(text("SELECT coalesce(state, 'other'), count(*) FROM pg_stat_activity WHERE datname = current_database() GROUP BY 1"))).all()
    out["connections"] = {s: n for s, n in rows}
    out["connections_total"] = sum(n for _, n in rows)
    out["max_connections"] = int((await db.execute(text("SHOW max_connections"))).scalar() or 0)
    st = (await db.execute(text("SELECT blks_hit, blks_read, xact_commit, xact_rollback, deadlocks FROM pg_stat_database WHERE datname = current_database()"))).first()
    if st:
        out["cache_hit_pct"] = round(100 * st[0] / (st[0] + st[1]), 2) if (st[0] + st[1]) else None
        out["deadlocks"] = st[4]
    started = (await db.execute(text("SELECT pg_postmaster_start_time()"))).scalar()
    out["started_at"] = started.isoformat() if started else None
    out["longest_query_s"] = (await db.execute(text(
        "SELECT coalesce(max(extract(epoch FROM now() - query_start)), 0) FROM pg_stat_activity "
        "WHERE datname = current_database() AND state = 'active' AND pid <> pg_backend_pid()"))).scalar()
    out["idle_in_tx"] = (await db.execute(text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND state LIKE 'idle in transaction%' "
        "AND now() - state_change > interval '5 minutes'"))).scalar()
    tables = (await db.execute(text(
        "SELECT relname, pg_total_relation_size(relid), n_live_tup, n_dead_tup FROM pg_stat_user_tables ORDER BY 2 DESC LIMIT 8"))).all()
    out["tables"] = [{"name": n, "size_h": _human(s), "rows": live, "dead": dead} for n, s, live, dead in tables]
    out["migration"] = _migration_state((await db.execute(text("SELECT version_num FROM alembic_version"))).scalars().all())
    out["extensions"] = [{"name": n, "version": v} for n, v in (await db.execute(text(
        "SELECT extname, extversion FROM pg_extension ORDER BY extname"))).all()]
    return out


# The PostgreSQL extensions the portal needs. Any other one is a leftover that can stop the portal: on 2026-11-20 a package
# update removed the library of the TimescaleDB version the database still named (unused since 2.0.0) and every connection
# failed for 19 hours (docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md). A migration that adds an extension adds it here.
USED_EXTENSIONS = {"plpgsql"}


_HEADS: list = []


def _migration_state(current: list[str]) -> dict:
    """The DB revision vs the code's migration heads (read once per process — the code changes only with a restart)."""
    try:
        if not _HEADS:
            from alembic.config import Config
            from alembic.script import ScriptDirectory
            _HEADS.extend(ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_heads())
        heads = list(_HEADS)
    except Exception as e:                       # noqa: BLE001
        return {"current": current, "heads": [], "ok": None, "error": str(e)[:200]}
    return {"current": current, "heads": heads, "ok": set(current) == set(heads)}


def _redis() -> dict:
    import redis
    from app.core.config import settings
    r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
    t0 = time.perf_counter()
    r.ping()
    ms = round((time.perf_counter() - t0) * 1000, 2)
    info = r.info()
    keys = sum(v.get("keys", 0) for k, v in info.items() if k.startswith("db") and isinstance(v, dict))
    queue = r.llen("celery")
    return {"version": info.get("redis_version"), "latency_ms": ms, "used_memory_h": info.get("used_memory_human"),
            "maxmemory": info.get("maxmemory") or 0, "used_memory": info.get("used_memory"), "clients": info.get("connected_clients"),
            "uptime_s": info.get("uptime_in_seconds"), "keys": keys, "celery_queue": queue,
            "evicted": info.get("evicted_keys"), "rejected": info.get("rejected_connections")}


async def _app(db: AsyncSession) -> dict:
    from app.models.system_settings import SystemSettings
    from sqlalchemy import select, func
    out: dict[str, Any] = {}
    s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    # backups
    bpath = (s.backup_path if s else None) or "data/backups"
    bdir = Path(bpath) if os.path.isabs(bpath) else BACKEND / bpath
    files = sorted([p for p in bdir.glob("*") if p.is_file()], key=lambda p: p.stat().st_mtime, reverse=True) if bdir.exists() else []
    last = files[0] if files else None
    out["backup"] = {"path": str(bdir), "count": len(files), "size_h": _human(sum(p.stat().st_size for p in files)),
                     "last_at": datetime.fromtimestamp(last.stat().st_mtime, timezone.utc).isoformat(timespec="seconds") if last else None,
                     "last_size_h": _human(last.stat().st_size) if last else None,
                     "auto": bool(s and s.auto_backup_enabled)}
    # the portal's certificate
    out["tls"] = None
    if s and s.tls_active_cert_id:
        from app.models.tls import TlsCertificate
        c = await db.get(TlsCertificate, s.tls_active_cert_id)
        if c and c.not_after:
            out["tls"] = {"not_after": c.not_after.isoformat(), "days": (c.not_after - datetime.utcnow()).days, "https": bool(s.tls_https)}
    # sign-ins
    from app.models.audit_log import AuditLog
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = dict((await db.execute(select(AuditLog.action, func.count()).where(AuditLog.timestamp >= since, AuditLog.module == "AUTH",
                                                                               AuditLog.action.in_(["LOGIN", "LOGIN_FAILED", "LOGIN_LOCKOUT", "LOGIN_LOCKED"]))
                                  .group_by(AuditLog.action))).all())
    out["logins_24h"] = {"ok": rows.get("LOGIN", 0), "failed": rows.get("LOGIN_FAILED", 0), "locked": rows.get("LOGIN_LOCKOUT", 0) + rows.get("LOGIN_LOCKED", 0)}
    from app.models.user import User
    out["users"] = (await db.execute(select(func.count()).select_from(User).where(User.is_active.is_(True)))).scalar()
    beat = BACKEND / "celerybeat-schedule"
    out["beat_file_age_s"] = int(time.time() - beat.stat().st_mtime) if beat.exists() else None
    return out


def _warnings(d: dict) -> list[dict]:
    w = []

    def add(key, level, title, detail=""):
        w.append({"key": key, "level": level, "title": title, "detail": detail})
    srv = d.get("server") or {}
    for disk in d.get("disks") or []:
        p = disk.get("used_pct") or 0
        if p >= 85:
            add(f"disk:{disk['path']}", "error" if p >= 95 else "warn", f"הדיסק {disk['label']} מלא ב-{p}%", f"נשארו {disk['free_h']}")
        if (disk.get("inodes_pct") or 0) >= 85:
            add(f"inodes:{disk['path']}", "warn", f"אוזלים ה-inodes ב-{disk['label']} ({disk['inodes_pct']}%)", "הרבה קבצים קטנים")
    mem = srv.get("memory") or {}
    if (mem.get("used_pct") or 0) >= 90:
        add("memory", "error" if mem["used_pct"] >= 97 else "warn", f"הזיכרון בשימוש {mem['used_pct']}%", f"פנוי {mem.get('available_h')}")
    if (mem.get("swap_used_pct") or 0) >= 50:
        add("swap", "warn", f"Swap בשימוש {mem['swap_used_pct']}%", "השרת חסר זיכרון — הוא איטי")
    cpu = srv.get("cpu") or {}
    if (cpu.get("load_pct") or 0) >= 100:
        add("load", "warn", f"עומס מעבד גבוה ({cpu['load'][0]} על {cpu['count']} ליבות)", "ממוצע דקה")
    for u in d.get("services") or []:
        if u.get("state") not in ("active", None):
            add(f"unit:{u['unit']}", "error", f"השירות «{u['label']}» לא פועל", f"{u['unit']}: {u.get('state')} / {u.get('sub') or ''}".strip(" /"))
        elif (u.get("restarts") or 0) >= 3:
            add(f"restarts:{u['unit']}", "warn", f"השירות «{u['label']}» הופעל מחדש {u['restarts']} פעמים", "ייתכן שהוא קורס")
    dbi = d.get("database") or {}
    if dbi.get("error"):
        add("db", "error", "אין חיבור למסד הנתונים", dbi["error"])
    else:
        if dbi.get("max_connections") and dbi.get("connections_total", 0) >= 0.8 * dbi["max_connections"]:
            add("db_conn", "warn", f"חיבורים למסד: {dbi['connections_total']} מתוך {dbi['max_connections']}")
        if (dbi.get("migration") or {}).get("ok") is False:
            add("migrations", "error", "מסד הנתונים לא מעודכן לגרסת הקוד", f"נוכחי {dbi['migration']['current']} · נדרש {dbi['migration']['heads']}")
        if (dbi.get("longest_query_s") or 0) >= 300:
            add("long_query", "warn", f"שאילתה רצה כבר {int(dbi['longest_query_s'] // 60)} דקות")
        if dbi.get("idle_in_tx"):
            add("idle_tx", "warn", f"{dbi['idle_in_tx']} חיבורים תקועים בטרנזקציה פתוחה")
        for ext in dbi.get("extensions") or []:
            if ext["name"] not in USED_EXTENSIONS:
                add(f"ext:{ext['name']}", "warn", f"במסד הנתונים מותקן התוסף «{ext['name']}» ({ext['version']}), והפורטל אינו משתמש בו",
                    "עדכון של החבילה שלו בשרת עלול להשבית את הפורטל. כדאי להסיר אותו (docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md)")
    rd = d.get("redis") or {}
    if rd.get("error"):
        add("redis", "error", "אין חיבור ל-Redis", rd["error"])
    elif (rd.get("celery_queue") or 0) >= 100:
        add("queue", "warn", f"{rd['celery_queue']} משימות ממתינות בתור Celery", "ה-worker לא מספיק / לא פועל")
    app = d.get("app") or {}
    b = app.get("backup") or {}
    if not b.get("last_at"):
        add("backup", "warn", "אין גיבוי של מסד הנתונים", "ניהול ← גיבוי ושחזור")
    elif datetime.fromisoformat(b["last_at"]) < datetime.now(timezone.utc) - timedelta(days=8):
        add("backup_old", "warn", "הגיבוי האחרון ישן מ-8 ימים", b["last_at"][:10])
    t = app.get("tls")
    if t and t["days"] <= 14:
        add("tls", "error" if t["days"] <= 3 else "warn", f"תעודת ה-SSL של הפורטל פגה בעוד {t['days']} ימים")
    if app.get("beat_file_age_s") is not None and app["beat_file_age_s"] > 900:
        add("beat", "warn", "Celery beat לא עדכן את לוח הזמנים מעל 15 דקות", "משימות מתוזמנות אולי לא רצות")
    if (app.get("logins_24h") or {}).get("failed", 0) >= 20:
        add("logins", "warn", f"{app['logins_24h']['failed']} כניסות כושלות ב-24 שעות", "ניסיונות ניחוש סיסמה?")
    w.sort(key=lambda x: x["level"] != "error")
    return w


async def quick(db: AsyncSession, force: bool = False) -> dict:
    if not force and _cache["data"] and time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    out: dict[str, Any] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    async def part(name, coro_or_fn, thread=False):
        try:
            out[name] = await (asyncio.to_thread(coro_or_fn) if thread else coro_or_fn)
        except Exception as e:                       # noqa: BLE001 — one part never breaks the page
            log.warning("diagnostics %s: %s", name, e)
            out[name] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
            if not thread:
                await db.rollback()
    await part("server", _server, thread=True)
    await part("services", _units, thread=True)
    await part("processes", _processes, thread=True)
    await part("database", _database(db))
    await part("redis", _redis, thread=True)
    await part("app", _app(db))
    from app.models.system_settings import SystemSettings
    from sqlalchemy import select
    s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    bp = (s.backup_path if s else None) or "data/backups"
    extra = [("גיבויים", bp if os.path.isabs(bp) else str(BACKEND / bp))]
    await part("disks", lambda: _disks(extra), thread=True)
    if isinstance(out.get("services"), dict):
        out["services"] = []
    if isinstance(out.get("disks"), dict):
        out["disks"] = []
    out["warnings"] = _warnings(out)
    _cache.update(at=time.monotonic(), data=out)
    return out


# ---------------------------------------------------------------- the full check

def _check(key: str, label: str):
    return {"key": key, "label": label, "status": "ok", "detail": "", "ms": None}


async def _timed(key, label, fn, timeout: float):
    r = _check(key, label)
    t0 = time.perf_counter()
    try:
        res = await asyncio.wait_for(fn(), timeout)
        r.update(res or {})
    except asyncio.TimeoutError:
        r.update(status="error", detail=f"לא הסתיים תוך {int(timeout)} שניות")
    except Exception as e:                           # noqa: BLE001
        r.update(status="error", detail=f"{type(e).__name__}: {str(e)[:300]}")
    r["ms"] = round((time.perf_counter() - t0) * 1000)
    return r


async def full(db_factory) -> list[dict]:
    """Every check with its own DB session / timeout, together; ~30 s at most."""
    from app.core.config import settings

    async def db_rw():
        async with db_factory() as db:
            ts = []
            for _ in range(10):
                t0 = time.perf_counter()
                await db.execute(text("SELECT 1"))
                ts.append((time.perf_counter() - t0) * 1000)
            await db.execute(text("CREATE TEMP TABLE _diag (x int)"))
            await db.execute(text("INSERT INTO _diag SELECT generate_series(1, 1000)"))
            n = (await db.execute(text("SELECT count(*) FROM _diag"))).scalar()
            await db.rollback()
            avg = sum(ts) / len(ts)
            return {"status": "ok" if n == 1000 and avg < 50 else "warn",
                    "detail": f"10 שאילתות: ממוצע {avg:.1f} ms · כתיבה וקריאה של 1000 שורות (בטבלה זמנית) תקינות"}

    async def db_health():
        async with db_factory() as db:
            dead = (await db.execute(text(
                "SELECT relname, n_dead_tup, n_live_tup FROM pg_stat_user_tables WHERE n_dead_tup > 10000 "
                "AND n_dead_tup > n_live_tup * 0.2 ORDER BY n_dead_tup DESC LIMIT 5"))).all()
            vac = (await db.execute(text("SELECT max(greatest(last_autovacuum, last_vacuum)) FROM pg_stat_user_tables"))).scalar()
            bad = [f"{n}: {d} שורות מתות" for n, d, _ in dead]
            return {"status": "warn" if bad else "ok",
                    "detail": ("; ".join(bad) + " — כדאי VACUUM") if bad else f"אין עומס של שורות מתות · VACUUM אחרון {vac:%d/%m %H:%M}" if vac else "אין עומס של שורות מתות"}

    async def redis_rw():
        def go():
            import redis
            r = redis.from_url(settings.REDIS_URL, socket_timeout=3)
            k = f"diag:{os.getpid()}:{time.time()}"
            t0 = time.perf_counter()
            r.set(k, "1", ex=30)
            ok = r.get(k) == b"1"
            r.delete(k)
            return ok, (time.perf_counter() - t0) * 1000
        ok, ms = await asyncio.to_thread(go)
        return {"status": "ok" if ok else "error", "detail": f"כתיבה, קריאה ומחיקה: {ms:.1f} ms"}

    async def celery_roundtrip():
        from app.celery_app import celery_app

        def go():
            workers = celery_app.control.ping(timeout=2) or []
            t0 = time.perf_counter()
            res = celery_app.send_task("diagnostics_echo", args=["ok"])
            got = res.get(timeout=15)
            return workers, got, (time.perf_counter() - t0) * 1000
        workers, got, ms = await asyncio.to_thread(go)
        names = ", ".join(list(w)[0].split("@")[-1] for w in workers) or "—"
        return {"status": "ok" if got == "ok" else "error", "detail": f"{len(workers)} workers עונים ({names}) · משימה הלוך-חזור: {ms:.0f} ms"}

    async def beat():
        f = BACKEND / "celerybeat-schedule"
        if not f.exists():
            return {"status": "warn", "detail": "קובץ לוח הזמנים של beat לא נמצא"}
        age = time.time() - f.stat().st_mtime
        return {"status": "ok" if age < 900 else "warn", "detail": f"עודכן לפני {int(age // 60)} דקות"}

    async def disk_speed():
        def go():
            d = BACKEND / "data"
            d.mkdir(exist_ok=True)
            p = d / f".diag-{os.getpid()}"
            block = os.urandom(1024 * 1024)
            t0 = time.perf_counter()
            with open(p, "wb") as f:
                for _ in range(32):
                    f.write(block)
                f.flush()
                os.fsync(f.fileno())
            w = time.perf_counter() - t0
            t0 = time.perf_counter()
            with open(p, "rb") as f:
                while f.read(1024 * 1024):
                    pass
            rd = time.perf_counter() - t0
            p.unlink(missing_ok=True)
            return 32 / w, 32 / rd if rd else 0
        w, r = await asyncio.to_thread(go)
        return {"status": "ok" if w >= 20 else "warn", "detail": f"כתיבה {w:.0f} MB/s · קריאה {r:.0f} MB/s (קובץ בדיקה של 32 MB, נמחק)"}

    async def internet():
        import httpx
        t0 = time.perf_counter()
        await asyncio.to_thread(socket.getaddrinfo, "www.google.com", 443)
        dns_ms = (time.perf_counter() - t0) * 1000
        async with httpx.AsyncClient(timeout=8) as c:
            t0 = time.perf_counter()
            r = await c.get("https://www.google.com/generate_204")
            https_ms = (time.perf_counter() - t0) * 1000
        return {"status": "ok" if r.status_code in (200, 204) else "warn", "detail": f"DNS {dns_ms:.0f} ms · HTTPS {https_ms:.0f} ms"}

    async def smtp():
        async with db_factory() as db:
            from app.services.domain_email_service import resolve_any_smtp
            try:
                p = await resolve_any_smtp(db)
            except Exception as e:                   # noqa: BLE001
                return {"status": "warn", "detail": f"SMTP של המערכת לא הוגדר ({str(e)[:120]})"}

        def go():
            import smtplib
            host, port = p.host, int(p.port or 25)
            ssl_on = p.security == "ssl" or (p.security is None and port == 465)
            t0 = time.perf_counter()
            s = smtplib.SMTP_SSL(host, port, timeout=8) if ssl_on else smtplib.SMTP(host, port, timeout=8)
            try:
                s.ehlo()
                if not ssl_on and p.security != "none" and s.has_extn("starttls"):
                    s.starttls()
                    s.ehlo()
            finally:
                try:
                    s.quit()
                except Exception:                    # noqa: BLE001
                    pass
            return host, port, (time.perf_counter() - t0) * 1000
        host, port, ms = await asyncio.to_thread(go)
        return {"status": "ok", "detail": f"{host}:{port} עונה ({ms:.0f} ms) — חיבור ו-EHLO בלבד, בלי כניסה ובלי שליחה"}

    async def portal_http():
        import httpx
        idx = ROOT / "frontend" / "dist" / "index.html"
        async with httpx.AsyncClient(timeout=6, verify=False, follow_redirects=False) as c:
            r = await c.get("http://127.0.0.1/")
        built = datetime.fromtimestamp(idx.stat().st_mtime).strftime("%d/%m %H:%M") if idx.exists() else None
        ok = r.status_code in (200, 301, 302, 307, 308) and idx.exists()
        return {"status": "ok" if ok else "error", "detail": f"nginx ענה {r.status_code} · ממשק נבנה {built or 'לא נמצא'}"}

    async def time_sync():
        code, out = await asyncio.to_thread(_run, ["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
        synced = out.strip() == "yes"
        return {"status": "ok" if synced else "warn", "detail": "השעון מסונכרן (NTP)" if synced else f"השעון לא מסונכרן ({out.strip() or code})"}

    async def pip_check():
        code, out = await asyncio.to_thread(_run, [str(BACKEND / "venv" / "bin" / "python"), "-m", "pip", "check"], 25)
        return {"status": "ok" if code == 0 else "warn", "detail": "כל החבילות תואמות" if code == 0 else out.strip()[:400]}

    async def journal():
        code, out = await asyncio.to_thread(_run, ["journalctl", "-u", "servicedesk-api", "-u", "servicedesk-worker", "-u", "servicedesk-beat",
                                                   "-p", "err", "--since", "24 hours ago", "--no-pager", "-o", "cat", "-q"], 15)
        if code not in (0, 1) and not out.strip():
            return {"status": "warn", "detail": "אין הרשאה לקרוא את יומן המערכת"}
        lines = [l for l in out.splitlines() if l.strip()]
        if not lines:
            return {"status": "ok", "detail": "אין שגיאות ב-24 השעות האחרונות"}
        return {"status": "warn" if len(lines) < 50 else "error", "detail": f"{len(lines)} שורות שגיאה ב-24 שעות; האחרונות: " + " | ".join(l[:160] for l in lines[-3:])}

    async def sizes():
        def du(p: Path) -> int:
            total = 0
            for root, _dirs, files in os.walk(p):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
            return total
        def go():
            parts = {"נתוני הפורטל (backend/data)": BACKEND / "data", "ממשק (frontend/dist)": ROOT / "frontend" / "dist"}
            res = {k: du(v) for k, v in parts.items() if v.exists()}
            code, out = _run(["journalctl", "--disk-usage"])
            return res, out.strip() if code == 0 else ""
        res, j = await asyncio.to_thread(go)
        return {"detail": " · ".join(f"{k}: {_human(v)}" for k, v in res.items()) + (f" · יומן מערכת: {j.split('take up')[-1].split('in the')[0].strip()}" if "take up" in j else "")}

    async def modules():
        async with db_factory() as db:
            from app.routers.backup import get_or_create_settings
            from app.routers.system import ModuleSettings
            from app.services import module_status
            sw = ModuleSettings.model_validate((await get_or_create_settings(db)).module_settings or {}).model_dump()
            st = await module_status.status(db, sw)
        bad = [f"{k}: {m.get('message')}" for k, m in st.items() if m.get("enabled") and m.get("state") in ("warn", "error")]
        return {"status": "warn" if bad else "ok", "detail": "; ".join(bad)[:500] if bad else "כל המודולים הפעילים תקינים"}

    async def tls_live():
        async with db_factory() as db:
            from app.models.system_settings import SystemSettings
            from sqlalchemy import select
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
        if not s or not s.tls_https:
            return {"status": "ok", "detail": "HTTPS של הפורטל לא מנוהל מכאן"}
        from app.services import tls_service
        names = tls_service.nginx_server_names()
        if not names:
            return {"status": "warn", "detail": "לא נמצא שם שרת ב-nginx"}
        res = await tls_service.live_check(names[0], 443)
        if not res.get("ok"):
            return {"status": "error", "detail": f"{names[0]}: {res.get('error')}"}
        days = (res.get("cert") or {}).get("days_left")
        good = res.get("trusted") and (days is None or days > 14)
        return {"status": "ok" if good else "warn",
                "detail": f"{names[0]}: {res.get('protocol')} · {'מהימנה' if res.get('trusted') else 'לא מהימנה'} · בתוקף עוד {days} ימים"}

    checks = [
        ("db_rw", "מסד הנתונים — קריאה וכתיבה", db_rw, 10), ("db_health", "מסד הנתונים — תחזוקה (VACUUM)", db_health, 10),
        ("redis_rw", "Redis — כתיבה וקריאה", redis_rw, 6), ("celery", "Celery — worker ומשימה הלוך-חזור", celery_roundtrip, 20),
        ("beat", "Celery beat — תזמון", beat, 3), ("disk", "מהירות הדיסק", disk_speed, 20), ("internet", "גישה לאינטרנט (DNS + HTTPS)", internet, 12),
        ("smtp", "שרת הדואר של המערכת", smtp, 15), ("portal", "הפורטל דרך nginx", portal_http, 8), ("time", "סנכרון שעון", time_sync, 5),
        ("tls", "תעודת ה-SSL של הפורטל (בדיקה חיה)", tls_live, 12), ("modules", "מצב המודולים", modules, 20),
        ("journal", "שגיאות ביומן השירותים (24 שעות)", journal, 18), ("pip", "חבילות Python (pip check)", pip_check, 30),
        ("sizes", "גודל תיקיות", sizes, 25),
    ]
    # the latencies first, alone (measured together with the heavy checks they looked 10× slower); then the rest together
    first = [c for c in checks if c[0] in ("db_rw", "redis_rw")]
    rest = [c for c in checks if c not in first]
    out = [await _timed(k, l, f, t) for k, l, f, t in first]
    out += list(await asyncio.gather(*(_timed(k, l, f, t) for k, l, f, t in rest)))
    order = [c[0] for c in checks]
    return sorted(out, key=lambda r: order.index(r["key"]))
