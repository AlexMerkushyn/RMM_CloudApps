"""The AMI listener of the portal (stage 6, docs/asterisc/ami-fixtures/README.md): reads the events of the PBX through an SSH tunnel and feeds them to
`ami_calls.Assembler` → `calls.ingest`. Only listens: the AMI user `portal_ro` has `read = call,cdr`, `write` empty (the PBX refuses every action but Ping
and Login). The tunnel is a separate SSH account (`portalami`, forced `permitopen="127.0.0.1:5038"`) with its own key; the host key is pinned like
everywhere else. The secret of the AMI user is stored encrypted and never logged, never shown."""
import asyncio
import logging
from typing import Awaitable, Callable, Optional

logger = logging.getLogger(__name__)

AMI_HOST, AMI_PORT = "127.0.0.1", 5038                  # on the PBX itself; the tunnel is the only way there
CONNECT_TIMEOUT = 15
LINE_LIMIT = 64 * 1024
FRAME_LIMIT = 200                                       # lines in one frame (an event has ~30; the cap protects against a stream without blank lines)
PING_AFTER = 45                                         # seconds of silence before a Ping; no answer within another PING_AFTER = the link is dead


class AmiError(Exception):
    """A reason the listener cannot work, with a short code for the status: login | closed | protocol."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(code)
        self.code, self.message = code, message


def parse_frame(lines: list[str]) -> dict:
    """«Key: value» lines → dict; a key that repeats becomes a list (as the recordings keep it)."""
    out: dict = {}
    for line in lines:
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if key in out:
            out[key] = [*out[key], value] if isinstance(out[key], list) else [out[key], value]
        else:
            out[key] = value
    return out


async def read_frame(reader: asyncio.StreamReader) -> dict:
    """The next frame (lines up to a blank one). AmiError('closed') when the stream ends."""
    lines: list[str] = []
    while True:
        try:
            raw = await reader.readline()
        except (ValueError, asyncio.LimitOverrunError):
            raise AmiError("protocol", "line too long")
        if not raw:
            raise AmiError("closed")
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if lines:
                return parse_frame(lines)
            continue
        lines.append(line)
        if len(lines) > FRAME_LIMIT:
            raise AmiError("protocol", "frame too long")


def _clean(v: str) -> str:
    return v.replace("\r", " ").replace("\n", " ")        # a value can never open a new header (no injection through a stored username / secret)


async def login(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, user: str, secret: str) -> None:
    banner = await asyncio.wait_for(reader.readline(), CONNECT_TIMEOUT)
    if not banner.startswith(b"Asterisk Call Manager"):
        raise AmiError("protocol", "not an AMI port")
    writer.write(f"Action: Login\r\nUsername: {_clean(user)}\r\nSecret: {_clean(secret)}\r\nEvents: call,cdr\r\n\r\n".encode())
    await writer.drain()
    while True:
        frame = await asyncio.wait_for(read_frame(reader), CONNECT_TIMEOUT)
        if "Response" in frame:
            if frame["Response"] == "Success":
                return
            raise AmiError("login", str(frame.get("Message") or "")[:100])


async def listen(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, on_event: Callable[[dict], Awaitable[None]],
                 on_alive: Optional[Callable[[], Awaitable[None]]] = None) -> None:
    """Reads frames until the link ends. A Ping after a silence keeps the link honest (Asterisk answers it even with no rights): no frame at all
    for two silences = dead. Raises AmiError('closed') at the end of the stream."""
    pinged = False
    while True:
        try:
            frame = await asyncio.wait_for(read_frame(reader), PING_AFTER)
        except asyncio.TimeoutError:
            if pinged:
                raise AmiError("closed", "no answer to Ping")
            writer.write(b"Action: Ping\r\n\r\n")
            await writer.drain()
            pinged = True
            continue
        pinged = False
        if on_alive:
            await on_alive()
        if "Event" in frame:
            await on_event(frame)


async def open_tunnel(host: str, port: int, user: str, private_key_pem: str, host_key: str):
    """(ssh connection, reader, writer) to the AMI port of the PBX through the tunnel account. Host key pinned; no password, no agent."""
    import asyncssh
    key = asyncssh.import_private_key(private_key_pem)
    pinned = asyncssh.import_public_key(host_key)
    try:
        conn = await asyncssh.connect(host, port, username=user, client_keys=[key], known_hosts=([pinned], [], []), password=None, agent_path=None,
                                      passphrase=None, connect_timeout=CONNECT_TIMEOUT, login_timeout=CONNECT_TIMEOUT, keepalive_interval=30)
    except asyncssh.HostKeyNotVerifiable:
        raise AmiError("host_key")
    except asyncssh.PermissionDenied:
        raise AmiError("ssh_auth")
    except (OSError, asyncssh.Error, asyncio.TimeoutError):
        raise AmiError("unreachable")
    try:
        reader, writer = await conn.open_connection(AMI_HOST, AMI_PORT)
    except (OSError, asyncssh.Error):
        conn.close()
        raise AmiError("tunnel")
    return conn, reader, writer


PORTAL_SOURCE_IP = "172.18.100.53"                      # the portal server as the PBX sees it (the sshd Match of `portalami` and `from=` allow only it)
STATUS_KEY = "pbx:ami:status"
STATUS_TTL = 120                                        # the service refreshes it every ~15 s; no key = the service is not running


def authorized_line(public_key: str) -> str:
    """The line the PBX administrator puts into ~portalami/authorized_keys (docs/asterisc/PBX_REPORT_2026-11-09.md §3)."""
    return f'from="{PORTAL_SOURCE_IP}",restrict,port-forwarding,permitopen="{AMI_HOST}:{AMI_PORT}",command="/bin/false" {public_key}'.strip()


async def set_status(data: dict) -> None:
    import json
    from app.core.sessions import _client
    try:
        r = _client()
        await r.set(STATUS_KEY, json.dumps(data, ensure_ascii=False, default=str), ex=STATUS_TTL)
        await r.aclose()
    except Exception:
        logger.warning("AMI: cannot write the status to Redis")


async def get_status() -> Optional[dict]:
    import json
    from app.core.sessions import _client
    try:
        r = _client()
        raw = await r.get(STATUS_KEY)
        await r.aclose()
        return json.loads(raw) if raw else None
    except Exception:
        return None
