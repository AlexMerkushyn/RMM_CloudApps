"""
The service `servicedesk-voice` (python -m app.services.voice_ai.service; docs/asterisc/VOICE_AI.md §«Сервис»). Two ports, both
only for the PBX (the source address must be in voice_ai_settings.allowed_ips; anything else is closed at once):

  HTTP_PORT (9093)   the dialplan asks with CURL, token in the header X-Voice-Token:
                       GET /route?cid=<caller>&lid=<linkedid>&ctx=day|night|holiday  → a call id (take it) or «off» (Shidurit)
                       GET /result?id=<call id>                                       → «done» (hang up) or «fallback» (Shidurit)
                       GET /health                                                    → «ok»
  AUDIO_PORT (9092)  Asterisk AudioSocket(<call id>, portal:9092): 8 kHz 16-bit mono, 20 ms frames; the call id must be one
                     /route gave in the last 2 minutes (store.claim), otherwise the connection is hung up.

Nothing here writes to the PBX. The service keeps a heartbeat in Redis (voice_ai:hb) for the portal page; every call ends with
the Celery task voice_ai_finalize (the ticket). Secrets and audio are never logged.
"""
import asyncio
import json
import logging
import signal
import struct
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import parse_qs, urlsplit

from app.db.session import AsyncSessionLocal
from app.models.voice_ai import VoiceAiSettings
from app.services.voice_ai import audio, brain, config, speech, store
from app.services.voice_ai.session import CallSession, Port

logger = logging.getLogger("servicedesk-voice")
KIND_HANGUP, KIND_UUID, KIND_DTMF, KIND_AUDIO, KIND_ERROR = 0x00, 0x01, 0x03, 0x10, 0xFF
HB_KEY = "voice_ai:hb"
_tts_cache: dict = {}
_state = {"active": 0, "calls": 0, "since": datetime.now(timezone.utc).isoformat(), "errors": 0, "last_error": ""}


class AudioSocketPort(Port):
    """Asterisk AudioSocket: messages are [kind:1][length:2 BE][payload]."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader, self.writer = reader, writer
        self.q: asyncio.Queue = asyncio.Queue(maxsize=3000)
        self.closed = False
        self.task = asyncio.create_task(self._pump())

    async def _pump(self):
        try:
            while True:
                kind, payload = await read_message(self.reader)
                if kind == KIND_AUDIO:
                    if self.q.full():
                        self.q.get_nowait()
                    self.q.put_nowait(payload)
                elif kind in (KIND_HANGUP, KIND_ERROR):
                    break
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            self.closed = True
            if self.q.full():
                self.q.get_nowait()
            self.q.put_nowait(None)

    async def read(self):
        return await self.q.get()

    def drain(self):
        out = []
        while not self.q.empty():
            f = self.q.get_nowait()
            if f is None:
                self.q.put_nowait(None)                  # the hang-up stays for the next read
                break
            out.append(f)
        return out

    async def send(self, frame: bytes):
        if self.closed:
            return
        self.writer.write(struct.pack(">BH", KIND_AUDIO, len(frame)) + frame)
        await self.writer.drain()

    async def hangup(self):
        try:
            if not self.closed:
                self.writer.write(struct.pack(">BH", KIND_HANGUP, 0))
                await self.writer.drain()
        except (ConnectionError, OSError):
            pass
        self.task.cancel()


async def read_message(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    head = await reader.readexactly(3)
    kind, n = struct.unpack(">BH", head)
    return kind, (await reader.readexactly(n) if n else b"")


async def load() -> tuple[Optional[VoiceAiSettings], dict, dict]:
    async with AsyncSessionLocal() as db:
        row = await db.get(VoiceAiSettings, 1)
        return row, config.normalize(row.config if row else None), store.read_secrets(row)


def allowed(row: Optional[VoiceAiSettings], peer: str) -> bool:
    return bool(row) and peer in config.normalize_ips(row.allowed_ips)


# ------------------------------------------------------------------ AudioSocket

async def on_audio(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    peer = (writer.get_extra_info("peername") or ("?",))[0]
    row, cfg, secrets = await load()
    port = None
    try:
        if not allowed(row, peer):
            logger.warning("audio: refused %s", peer)
            return
        kind, payload = await asyncio.wait_for(read_message(reader), 5)
        if kind != KIND_UUID or len(payload) != 16:
            return
        call_uuid = str(uuid.UUID(bytes=payload))
        async with AsyncSessionLocal() as db:
            call = await store.claim(db, call_uuid)
        if call is None:
            logger.warning("audio: unknown or late call %s", call_uuid)
            writer.write(struct.pack(">BH", KIND_HANGUP, 0))
            await writer.drain()
            return
        port = AudioSocketPort(reader, writer)
        await run_call(call, cfg, secrets, port)
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError) as e:
        logger.info("audio: connection ended: %s", type(e).__name__)
    finally:
        if port is not None:
            await port.hangup()
        try:
            writer.close()
        except Exception:
            pass


def build(cfg: dict, secrets: dict):
    stt = speech.make_stt(cfg, secrets)
    tts = speech.CachedTts(speech.make_tts(cfg, secrets), speech.tts_key(cfg), _tts_cache)
    llm = cfg["llm"]
    client = brain.client_for(secrets.get("anthropic", ""))
    factory = lambda system: brain.Dialog(secrets.get("anthropic", ""), llm["model_live"], llm["effort_live"], system, client=client)   # noqa: E731
    return stt, tts, factory


async def run_call(call, cfg: dict, secrets: dict, port: Port) -> str:
    _state["active"] += 1
    _state["calls"] += 1
    await heartbeat()
    outcome, sess = "fallback", None
    try:
        stt, tts, factory = build(cfg, secrets)
        sess = CallSession({"id": str(call.id), "uuid": call.call_uuid, "caller": call.caller, "known": call.known or {}, "mode": call.mode},
                           cfg, port, stt, tts, factory)
        outcome = await sess.run()
    except Exception as e:                                   # never leave the caller in silence: Shidurit takes it
        _state["errors"] += 1
        _state["last_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        logger.exception("call %s failed", call.call_uuid)
        if sess is not None:
            sess.fallback_reason = sess.fallback_reason or _state["last_error"]
    finally:
        _state["active"] -= 1
    res = sess.result() if sess else {"transcript": [], "events": [], "fields": {}, "hung_up": False, "switched": False, "end_reason": "error",
                                       "fallback_reason": _state["last_error"], "audio": b"", "metrics": {}}
    try:
        async with AsyncSessionLocal() as db:
            await store.finish(db, call, outcome, res, cfg["store_audio"])
        if outcome == "done":
            from app.tasks.voice_ai_tasks import voice_ai_finalize
            voice_ai_finalize.delay(str(call.id))
    except Exception:
        logger.exception("call %s: saving the result failed", call.call_uuid)
    await heartbeat()
    return outcome


# ------------------------------------------------------------------ HTTP control

def _reply(writer, status: int, body: str):
    reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found"}.get(status, "OK")
    data = body.encode()
    writer.write(f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/plain\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data)


async def on_http(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    peer = (writer.get_extra_info("peername") or ("?",))[0]
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 3)
        if len(head) > 8192:
            _reply(writer, 400, "bad")
            return
        lines = head.decode("latin-1").split("\r\n")
        method, target = (lines[0].split(" ") + ["", ""])[:2]
        headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:] if ":" in ln)}
        status, body = await handle_http(peer, method, target, headers)
        _reply(writer, status, body)
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, OSError):
        pass
    finally:
        try:
            await writer.drain()
            writer.close()
        except Exception:
            pass


async def handle_http(peer: str, method: str, target: str, headers: dict) -> tuple[int, str]:
    """Separate from the socket so the tests call it directly. Every refusal is «off» for /route (the dialplan goes to Shidurit)."""
    url = urlsplit(target)
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    async with AsyncSessionLocal() as db:
        row = await db.get(VoiceAiSettings, 1)
        if not allowed(row, peer):
            return 403, "off"
        if url.path == "/health":
            return 200, "ok"
        if method != "GET":
            return 400, "off"
        if not store.token_ok(row, headers.get("x-voice-token") or q.get("t")):
            return 403, "off"
        if url.path == "/route":
            try:
                return 200, await store.route(db, q.get("cid"), q.get("lid"), q.get("ctx"))
            except Exception:
                logger.exception("route failed")
                return 200, "off"
        if url.path == "/result":
            return 200, await store.result(db, q.get("id") or "")
    return 404, "off"


# ------------------------------------------------------------------ heartbeat / main

async def heartbeat():
    try:
        from app.core.sessions import get_redis
        r = get_redis()
        await r.set(HB_KEY, json.dumps({**_state, "at": datetime.now(timezone.utc).isoformat(), "audio_port": config.AUDIO_PORT,
                                        "http_port": config.HTTP_PORT}), ex=180)
    except Exception:
        pass


async def housekeeping():
    while True:
        await heartbeat()
        try:
            row, cfg, secrets = await load()
            if row and row.enabled and secrets:                 # warm the cache of the fixed texts (the first caller does not wait)
                tts = speech.CachedTts(speech.make_tts(cfg, secrets), speech.tts_key(cfg), _tts_cache)
                for key in ("intro", "notice", "d_prompt", "d_thanks", "goodbye", "no_input", "not_heard", "error_to_record"):
                    await tts.synthesize(cfg["texts"][key])
                for mode in ("C", "D"):
                    await tts.synthesize(config.greeting(cfg, {}, mode))
        except Exception as e:
            _state["last_error"] = f"warm-up: {type(e).__name__}: {str(e)[:160]}"
        await asyncio.sleep(60)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    a = await asyncio.start_server(on_audio, config.BIND, config.AUDIO_PORT)
    h = await asyncio.start_server(on_http, config.BIND, config.HTTP_PORT)
    logger.info("listening: audio %s:%s, control %s:%s", config.BIND, config.AUDIO_PORT, config.BIND, config.HTTP_PORT)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    hk = asyncio.create_task(housekeeping())
    await stop.wait()
    hk.cancel()
    a.close()
    h.close()


if __name__ == "__main__":
    asyncio.run(main())
