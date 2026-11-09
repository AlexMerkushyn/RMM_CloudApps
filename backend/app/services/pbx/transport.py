"""How a request reaches the helper: SSH (production) or the demo transport (dev / training). One request = one short SSH session
that runs the forced command of authorized_keys (`sudo pbx-portal-helper`) with the request on stdin."""
import asyncio
import json
from typing import Protocol

from app.services.pbx.contract import PbxError

MAX_REPLY = 1_000_000          # a helper answer is a few KB (status, lists); more means something is wrong
CONNECT_TIMEOUT = 10


class Transport(Protocol):
    async def call(self, op: str, args: dict | None, timeout: float) -> dict: ...


class SshTransport:
    def __init__(self, host: str, port: int, user: str, private_key_pem: str, host_key: str):
        self.host, self.port, self.user = host, port, user
        self._key, self._host_key = private_key_pem, host_key
        self.cache_key = f"ssh:{host}:{port}:{user}"

    async def call(self, op: str, args: dict | None, timeout: float) -> dict:
        import asyncssh
        if not (self.host and self._key and self._host_key):
            raise PbxError("not_configured")
        payload = json.dumps({"op": op, "args": args or {}}, ensure_ascii=False).encode()
        try:
            key = asyncssh.import_private_key(self._key)
            pinned = asyncssh.import_public_key(self._host_key)
            async with asyncio.timeout(timeout + CONNECT_TIMEOUT):
                async with asyncssh.connect(self.host, self.port, username=self.user, client_keys=[key], known_hosts=([pinned], [], []),
                                            password=None, agent_path=None, passphrase=None, connect_timeout=CONNECT_TIMEOUT,
                                            login_timeout=CONNECT_TIMEOUT, keepalive_interval=0) as conn:
                    proc = await conn.create_process("pbx-portal-helper", encoding=None)
                    proc.stdin.write(payload)
                    proc.stdin.write_eof()
                    async with asyncio.timeout(timeout):
                        data = await _read_limited(proc.stdout)
                    proc.close()
        except PbxError:
            raise
        except TimeoutError:
            raise PbxError("timeout")
        except asyncssh.HostKeyNotVerifiable:
            raise PbxError("host_key")
        except asyncssh.PermissionDenied:
            raise PbxError("auth")
        except (OSError, asyncssh.Error):
            raise PbxError("unreachable")
        try:
            out = json.loads(data.decode())
        except Exception:
            raise PbxError("bad_reply")
        if not isinstance(out, dict) or not isinstance(out.get("ok"), bool):
            raise PbxError("bad_reply")
        return out


async def _read_limited(stream) -> bytes:
    buf = bytearray()
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            return bytes(buf)
        buf += chunk
        if len(buf) > MAX_REPLY:
            raise PbxError("bad_reply")
