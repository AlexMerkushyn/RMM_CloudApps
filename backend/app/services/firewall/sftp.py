"""
The SFTP receiver of FortiGate configuration backups (docs/FIREWALL.md «גיבוי מלא ב-SFTP»).

Why: a FortiGate webhook body is cut at ~16 KB — a whole configuration cannot go that way. FortiOS has
`execute backup config sftp <file> <host>:<port> <user> <password>`; the daily / on-change stitch runs it and the file
lands here.

It runs inside the API process (one listener for all API processes: a Redis lock), only while «ניהול» → «מודולים» →
«פיירוולים» has it on with an approved port (fw_settings). Every company has its own drop account (fw_sources.sftp_user,
only the SHA-256 of the password is kept). The account can do one thing: upload a file into an empty virtual root. No
reading, listing, deleting, renaming, directories, shell, exec, port forwarding. A file over the size limit is refused; a
finished upload goes through `push.store_config` (whole + changed → a backup, gzip + Fernet). 10 wrong passwords from an
IP → that IP is refused for 15 minutes. The host key is generated once and kept encrypted, so its fingerprint stays.
"""
import asyncio
import hashlib
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)
STATE = "fw:sftp:state"
LOCK = "fw:sftp:owner"
CHECK_SECONDS = 20
BIND = os.environ.get("FW_SFTP_BIND", "")      # "" = every interface (the tests bind 127.0.0.1)
FAIL_LIMIT, BAN_SECONDS = 10, 900
_fails: dict = {}          # ip → (count, until, last attempt)
# Limits (security audit 2026-11-06, 2-L4): files are buffered in memory, so connections and open uploads are capped
MAX_CONNECTIONS, MAX_CONN_PER_IP = 20, 4
MAX_OPEN_UPLOADS, MAX_UPLOADS_PER_CONN = 8, 2
MAX_FAIL_ENTRIES = 5000
_conns: dict = {}          # ip → open connections
_open_uploads = 0


def _prune_fails(now: float | None = None) -> None:
    """Forget addresses whose ban ended and that were quiet for BAN_SECONDS (the dict used to grow forever)."""
    now = now or time.time()
    for ip in [k for k, (_n, until, last) in _fails.items() if until <= now and now - last > BAN_SECONDS]:
        _fails.pop(ip, None)
    if len(_fails) > MAX_FAIL_ENTRIES:                      # a flood from many addresses: drop the oldest, keep the active bans
        for ip, _v in sorted(_fails.items(), key=lambda kv: (kv[1][1] > now, kv[1][2]))[:len(_fails) - MAX_FAIL_ENTRIES]:
            _fails.pop(ip, None)


def _record_fail(ip: str) -> None:
    now = time.time()
    n = _fails.get(ip, (0, 0, 0))[0] + 1
    _fails[ip] = (n, now + BAN_SECONDS if n >= FAIL_LIMIT else 0, now)
    _prune_fails(now)


def pass_hash(password: str) -> str:
    return hashlib.sha256(("fw-sftp:" + password).encode()).hexdigest()


def new_account() -> tuple[str, str]:
    return "fw" + secrets.token_hex(5), secrets.token_urlsafe(24)


def _redis():
    import redis
    from app.core.config import settings
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=3)


def mark(**fields) -> None:
    try:
        _redis().hset(STATE, mapping={k: ("" if v is None else str(v)) for k, v in fields.items()})
    except Exception:
        pass


def state() -> dict:
    try:
        return _redis().hgetall(STATE) or {}
    except Exception as e:
        return {"error": str(e)}


async def host_key(db):
    """The server key (ssh-ed25519), generated once and stored encrypted — the same fingerprint after every restart."""
    import asyncssh
    from app.core.security import get_cipher_suite
    from app.models.firewall import FwSettings
    row = await db.get(FwSettings, 1)
    if row is None:
        row = FwSettings(id=1)
        db.add(row)
    if not row.host_key_enc:
        key = asyncssh.generate_private_key("ssh-ed25519")
        row.host_key_enc = get_cipher_suite().encrypt(key.export_private_key())
        await db.commit()
    return asyncssh.import_private_key(get_cipher_suite().decrypt(bytes(row.host_key_enc)))


def fingerprint(key) -> str:
    return key.get_fingerprint("sha256")


class _Upload:
    def __init__(self, company_id, name: str, limit: int, link_id=None):
        self.company_id, self.name, self.limit, self.link_id = company_id, name, limit, link_id
        self.buf = bytearray()


def _build(max_bytes: int):
    import asyncssh
    from asyncssh import SFTPError, SFTPAttrs, FX_PERMISSION_DENIED, FX_FAILURE, FXF_WRITE, FXF_READ

    class Server(asyncssh.SSHServer):
        def connection_made(self, conn):
            self.conn = conn
            self.ip = (conn.get_extra_info("peername") or ("?",))[0]
            self.counted = False
            if sum(_conns.values()) >= MAX_CONNECTIONS or _conns.get(self.ip, 0) >= MAX_CONN_PER_IP:
                log.warning("firewall SFTP: connection from %s refused (limit)", self.ip)
                conn.abort()
                return
            _conns[self.ip] = _conns.get(self.ip, 0) + 1
            self.counted = True

        def connection_lost(self, exc):
            if getattr(self, "counted", False):
                self.counted = False
                if _conns.get(self.ip, 0) <= 1:
                    _conns.pop(self.ip, None)
                else:
                    _conns[self.ip] -= 1

        def begin_auth(self, username):
            n, until, _last = _fails.get(self.ip, (0, 0, 0))
            if until > time.time():
                raise asyncssh.DisconnectError(asyncssh.DISC_NO_MORE_AUTH_METHODS_AVAILABLE, "too many failures")
            return True

        def password_auth_supported(self):
            return True

        async def validate_password(self, username, password):
            from sqlalchemy import select
            from app.db.session import AsyncSessionLocal
            from app.models.firewall import FwLink, FwSource
            link = None
            async with AsyncSessionLocal() as db:
                src = (await db.execute(select(FwSource).where(FwSource.sftp_user == username))).scalars().first()
                acc = src
                if src is None:                  # one more FortiGate of a company (fw_links): its own account
                    link = (await db.execute(select(FwLink).where(FwLink.sftp_user == username))).scalars().first()
                    if link is not None and link.enabled:
                        src, acc = await db.get(FwSource, link.company_id), link
            ok = bool(src and acc and src.enabled and acc.sftp_pass_hash and secrets.compare_digest(acc.sftp_pass_hash, pass_hash(password)))
            if not ok:
                _record_fail(self.ip)
                mark(last_auth_fail=f"{self.ip} {username} {datetime.now(timezone.utc).isoformat()}")
                return False
            _fails.pop(self.ip, None)
            self.conn.set_extra_info(company_id=str(src.company_id), link_id=link.id if link else None)
            return True

    class DropSFTP(asyncssh.SFTPServer):
        """Upload only, into an empty virtual root — everything else is refused."""

        def __init__(self, chan):
            super().__init__(chan, chroot=None)
            self.company_id = chan.get_connection().get_extra_info("company_id")
            self.link_id = chan.get_connection().get_extra_info("link_id")
            self.ip = (chan.get_connection().get_extra_info("peername") or ("?",))[0]
            self.files: set = set()          # uploads of this session not closed yet

        def _deny(self, *a, **k):
            raise SFTPError(FX_PERMISSION_DENIED, "upload only")

        listdir = scandir = remove = rename = posix_rename = mkdir = rmdir = readlink = symlink = link = setstat = lsetstat = fsetstat = _deny
        statvfs = fstatvfs = lock = unlock = _deny

        def realpath(self, path):
            name = os.path.basename((path or b"").rstrip(b"/"))
            return b"/" + name if name and name != b"." else b"/"

        def stat(self, path):
            if path in (b"/", b".", b""):
                return SFTPAttrs(permissions=0o40700)
            raise SFTPError(asyncssh.FX_NO_SUCH_FILE, "no such file")

        lstat = stat

        def open(self, path, pflags, attrs):
            if pflags & FXF_READ or not pflags & FXF_WRITE or not self.company_id:
                self._deny()
            global _open_uploads
            if len(self.files) >= MAX_UPLOADS_PER_CONN or _open_uploads >= MAX_OPEN_UPLOADS:
                raise SFTPError(FX_FAILURE, "too many open files")
            up = _Upload(self.company_id, os.path.basename(path.decode("utf-8", "replace"))[:120], max_bytes, self.link_id)
            self.files.add(up)
            _open_uploads += 1
            return up

        def fstat(self, file_obj):
            return SFTPAttrs(size=len(file_obj.buf), permissions=0o100600)

        def read(self, file_obj, offset, size):
            self._deny()

        def write(self, file_obj, offset, data):
            end = offset + len(data)
            if end > file_obj.limit:
                file_obj.buf = bytearray()
                raise SFTPError(FX_FAILURE, "file too large")
            if end > len(file_obj.buf):
                file_obj.buf.extend(b"\0" * (end - len(file_obj.buf)))
            file_obj.buf[offset:end] = data
            return len(data)

        def exit(self):
            """The session ended with files still open (a dropped connection): free their slots and buffers."""
            global _open_uploads
            _open_uploads = max(0, _open_uploads - len(self.files))
            for f in self.files:
                f.buf = bytearray()
            self.files.clear()

        async def close(self, file_obj):
            global _open_uploads
            if isinstance(file_obj, _Upload):
                if file_obj in self.files:
                    self.files.discard(file_obj)
                    _open_uploads = max(0, _open_uploads - 1)
                if file_obj.buf:
                    data, file_obj.buf = bytes(file_obj.buf), bytearray()
                    await receive(file_obj.company_id, data, file_obj.name, self.ip, file_obj.link_id)

    return Server, DropSFTP


def pick_device(devs: list, text: str, link=None):
    """Which FortiGate of the company a backup belongs to (2026-10-14, several FortiGates per company):
    the hostname in the file (one device with it) → the device of the uploading connection (fw_links) → the only device
    → the only device of the model in «#config-version=FG100F-…». Never a guess between several (None = not bound)."""
    import re
    m = re.search(r'^\s*set hostname "?([^"\n]+)"?', text, re.M)
    host = m.group(1).strip() if m else None
    same = [d for d in devs if host and d.hostname == host]
    if len(same) == 1:
        return same[0]
    if link is not None and link.device_id:
        d = next((d for d in devs if d.id == link.device_id), None)
        if d is not None:
            return d
    if len(devs) == 1:
        return devs[0]
    h = re.search(r"^#config-version=([A-Z0-9]+)-", text, re.M)
    if h:
        model = [d for d in devs if (d.serial or "").startswith(h.group(1))]
        if len(model) == 1:
            return model[0]
    return None


async def receive(company_id: str, data: bytes, filename: str, ip: str, link_id=None) -> dict:
    """A finished upload: the company's FortiGate (pick_device) → store_config."""
    import re
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.firewall import FwDevice, FwLink, FwPush, FwSource
    from app.services.firewall import parse, push
    now = datetime.now(timezone.utc)
    text = data.decode("utf-8", "replace").replace("\r\n", "\n")
    trigger = "change" if "change" in filename else "schedule"
    async with AsyncSessionLocal() as db:
        src = await db.get(FwSource, uuid.UUID(company_id))
        if src is None:
            return {"ok": False}
        rec = FwPush(company_id=src.company_id, kind="config", size=len(data), ip=ip, received_at=now)
        db.add(rec)
        link = await db.get(FwLink, link_id) if link_id else None
        if link is not None:
            link.sftp_last_at = now
        else:
            src.sftp_last_at = now
        devs = (await db.execute(select(FwDevice).where(FwDevice.company_id == src.company_id))).scalars().all()
        dev = pick_device(devs, text, link)
        if dev is None and not devs:
            rec.ok, rec.result = False, f"SFTP ({filename}): אין עדיין פיירוול של החברה שדיווח מצב — הגיבוי לא שויך"
        elif dev is None:
            rec.ok, rec.result = False, (f"SFTP ({filename}): לחברה כמה פיירוולים ולא ברור למי שייך הגיבוי (hostname בקובץ לא תואם) — "
                                         "לא נשמר. חברו כל FortiGate בחיבור משלו («הוספת FortiGate»)")
        else:
            rec.device_id = dev.id
            cfg = parse.config_body(text)
            res = await push.store_config(db, src, dev, cfg, trigger, now, via="sftp")
            rec.ok, rec.result = res["ok"], f"SFTP: {res['result']}"
        await db.commit()
        mark(last_upload=f"{now.isoformat()} {ip} {len(data)} B {rec.result}")
        return {"ok": rec.ok, "result": rec.result}


class Listener:
    """Keeps the receiver in line with fw_settings: listens on the approved port while it is on; one API process only."""

    def __init__(self):
        self.server = None
        self.port: Optional[int] = None
        self.token = secrets.token_hex(8)

    async def _settings(self):
        from app.core.permissions import module_enabled
        from app.db.session import AsyncSessionLocal
        from app.dependencies import get_module_settings
        from app.models.firewall import FwSettings
        async with AsyncSessionLocal() as db:
            row = await db.get(FwSettings, 1)
            on = bool(row and row.sftp_enabled and row.sftp_port and module_enabled(await get_module_settings(db), "firewall"))
            key = await host_key(db) if on else None
            return on, (row.sftp_port if row else None), (row.max_mb if row else 20), key

    def _owner(self) -> bool:
        try:
            r = _redis()
            if r.set(LOCK, self.token, nx=True, ex=CHECK_SECONDS * 3) or r.get(LOCK) == self.token:
                r.expire(LOCK, CHECK_SECONDS * 3)
                return True
        except Exception:
            return True       # no Redis: a single process anyway
        return False

    async def stop(self):
        if self.server is not None:
            self.server.close()
            try:
                await self.server.wait_closed()
            except Exception:
                pass
        self.server, self.port = None, None

    async def tick(self):
        import asyncssh
        on, port, max_mb, key = await self._settings()
        if not on:
            if self.server:
                await self.stop()
            mark(listening="0", port="", error="", owner="")
            return
        if not self._owner():
            return
        if self.server and self.port == port:
            mark(listening="1", port=port, owner=os.getpid(), heartbeat=int(time.time()))
            return
        await self.stop()
        server_cls, sftp_cls = _build(max_mb * 1024 * 1024)
        try:
            self.server = await asyncssh.create_server(
                server_cls, BIND, port, server_host_keys=[key], sftp_factory=sftp_cls, allow_scp=False, agent_forwarding=False,
                x11_forwarding=False, login_timeout=30, keepalive_interval=30)
            self.port = port
            mark(listening="1", port=port, error="", owner=os.getpid(), fingerprint=fingerprint(key), since=datetime.now(timezone.utc).isoformat())
            log.info("firewall SFTP receiver listening on %s", port)
        except OSError as e:
            self.server = None
            mark(listening="0", port=port, error=f"לא ניתן להאזין לפורט {port}: {e.strerror or e}")
            log.warning("firewall SFTP receiver: %s", e)

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception as e:          # never stop the loop
                log.exception("firewall SFTP receiver")
                mark(error=str(e)[:300])
            await asyncio.sleep(CHECK_SECONDS)


listener = Listener()
