"""
The service `servicedesk-voice` (python -m app.services.voice_ai.service; docs/asterisc/VOICE_AI.md §«Сервис»). Two ports, both
only for the PBX (the source address must be in voice_ai_settings.allowed_ips; anything else is closed at once):

  HTTP_PORT (9093)   the dialplan asks with CURL, token in the header X-Voice-Token:
                       GET /route?cid=<caller>&lid=<linkedid>&ctx=day|night|holiday  → a call id (take it) or «off» (Shidurit)
                       GET /result?id=<call id>                                       → «done» (hang up) or «fallback» (Shidurit)
                       GET /health                                                    → «ok»
                       GET /cid?number=<caller>   (FreePBX «CallerID Lookup», HTTP source; owner 2026-11-19) → the caller's name for the
                                                  phone screen, plain text: «<name> - <company>», «<company>» or empty (the number stays).
                                                  Only people shown on «עובדים» (pbx.calls.match). The token may come as the password of
                                                  HTTP Basic (the lookup source has user / password fields), the header or ?t=.
  AUDIO_PORT (9092)  Asterisk AudioSocket(<call id>, portal:9092): 8 kHz 16-bit mono, 20 ms frames; the call id must be one
                     /route gave in the last 2 minutes (store.claim), otherwise the connection is hung up.
  LOCAL_PORT (9094)  only 127.0.0.1: our own speech models (local_speech) for the API and Celery — POST /stt?model=fast|whisper
                     (8 kHz PCM → {"text"}), POST /tts ({"text", "speed"} → 8 kHz PCM), GET /status. The models live in THIS process.

Nothing here writes to the PBX. The service keeps a heartbeat in Redis (voice_ai:hb) for the portal page; every call ends with
the Celery task voice_ai_finalize (the ticket). Secrets and audio are never logged.
"""
import asyncio
import base64
import binascii
import json
import logging
import signal
import struct
import time
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import parse_qs, urlsplit

from app.db.session import AsyncSessionLocal
from app.models.voice_ai import VoiceAiSettings
from app.services.voice_ai import audio, brain, config, local_speech, speech, store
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
                self.closed = True                     # once: the Vapi bridge releases the line early, on_audio hangs up again at the end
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


async def load_prompts(cfg: dict) -> dict:
    try:
        async with AsyncSessionLocal() as db:
            return await store.prompts(db, cfg)
    except Exception:                                          # a recording is a nicety — never a reason to lose the call
        logger.exception("prompts: load failed")
        return {}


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
        await run_call(call, cfg, secrets, port, await load_prompts(cfg))
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError) as e:
        logger.info("audio: connection ended: %s", type(e).__name__)
    finally:
        if port is not None:
            await port.hangup()
        try:
            writer.close()
        except Exception:
            pass


def build(cfg: dict, secrets: dict, prompts: Optional[dict] = None):
    stt = speech.make_stt(cfg, secrets)
    tts = speech.PromptTts(speech.CachedTts(speech.make_tts(cfg, secrets), speech.tts_key(cfg), _tts_cache), prompts or {})
    llm = cfg["llm"]
    client = brain.client_for(secrets.get("anthropic", ""))
    factory = lambda system: brain.Dialog(secrets.get("anthropic", ""), llm["model_live"], llm["effort_live"], system, client=client)   # noqa: E731
    return stt, tts, factory


async def run_call(call, cfg: dict, secrets: dict, port: Port, prompts: Optional[dict] = None) -> str:
    _state["active"] += 1
    _state["calls"] += 1
    await heartbeat()
    outcome, sess, res = "fallback", None, None
    info = {"id": str(call.id), "uuid": call.call_uuid, "caller": call.caller, "known": call.known or {}, "mode": call.mode}
    if call.mode == "C" and call.company_id:
        try:                                                   # a hint only: a failure never stops the call
            async with AsyncSessionLocal() as db:
                info["names"] = await store.names_of(db, call.company_id)
        except Exception:
            logger.exception("names of %s", call.company_id)
    saved = False

    async def released(partial: dict) -> None:
        """Vapi: the dialog is over — the call is «done» BEFORE the line is released (the PBX asks /result at once and must hang up, not go
        to Shidurit); the transcript, the cost and the ticket fields come from Vapi afterwards (store.complete)."""
        nonlocal saved
        async with AsyncSessionLocal() as db:
            await store.finish(db, call, "done", partial, cfg["store_audio"])
        saved = True

    try:
        if cfg.get("engine") == "vapi" and call.mode == "C":   # the live dialog through Vapi.ai (services/voice_ai/vapi.py); D stays ours
            from app.services.voice_ai import vapi
            outcome, res = await vapi.run_call(cfg, secrets, info, port, on_done=released)
        else:
            stt, tts, factory = build(cfg, secrets, prompts)
            sess = CallSession(info, cfg, port, stt, tts, factory)
            outcome = await sess.run()
    except Exception as e:                                   # never leave the caller in silence: Shidurit takes it
        _state["errors"] += 1
        _state["last_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        logger.exception("call %s failed", call.call_uuid)
        if sess is not None:
            sess.fallback_reason = sess.fallback_reason or _state["last_error"]
    finally:
        _state["active"] -= 1
    if saved:
        outcome = "done"                                         # the dialog happened even if reading Vapi's report failed: the ticket still follows
    res = res or (sess.result() if sess else {"transcript": [], "events": [], "fields": {}, "hung_up": False, "switched": False, "end_reason": "error",
                                       "fallback_reason": _state["last_error"], "audio": b"", "metrics": {}})
    try:
        async with AsyncSessionLocal() as db:
            if saved:
                await store.complete(db, call, res)
            else:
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
    writer.write(f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data)


CID_MAX = 40                                   # what a phone screen shows on one line; FreePBX keeps the name in CALLERID(name)


def basic_password(headers: dict) -> Optional[str]:
    """The password of `Authorization: Basic …` (FreePBX «CallerID Lookup» sends its user / password fields so)."""
    v = headers.get("authorization") or ""
    if not v.lower().startswith("basic "):
        return None
    try:
        return base64.b64decode(v[6:].strip()).decode("utf-8", "replace").partition(":")[2] or None
    except (ValueError, binascii.Error):
        return None


async def caller_name(db, number: Optional[str]) -> str:
    """The text for the phone: «<name> - <company>» (one person of «עובדים»), «<company>» (several people of one company or a number
    bound to a company), empty otherwise — the phone then shows the number as before."""
    _m, known = await store.known_of(db, number)
    name, company = (known.get("name") or "").strip(), (known.get("company") or "").strip()
    text = f"{name} - {company}" if name and company else (name or company)
    text = " ".join(text.replace('"', "").replace("\\", "").split())          # one line, nothing that breaks a SIP display name
    return text[:CID_MAX].strip()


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
    raw_path, _, query = target.partition("?")                         # not urlsplit: it reads «//cid» as a host name
    path = "/" + "/".join(p for p in raw_path.split("/") if p)        # FreePBX cidlookup builds «:9093//cid» from a path typed with «/» (PBX report 2026-11-19)
    q = {k: v[0] for k, v in parse_qs(query).items()}
    no = "" if "cid" in path else "off"               # a refusal must never become the caller's name on a phone
    async with AsyncSessionLocal() as db:
        row = await db.get(VoiceAiSettings, 1)
        if not allowed(row, peer):
            return 403, no
        if path == "/health":
            return 200, "ok"
        if method != "GET":
            return 400, no
        if not store.token_ok(row, headers.get("x-voice-token") or basic_password(headers) or q.get("t")):
            return 403, no
        if path == "/cid":
            try:
                return 200, await caller_name(db, q.get("number") or q.get("cid"))
            except Exception:
                logger.exception("cid lookup failed")
                return 200, ""
        if path == "/route":
            try:
                return 200, await store.route(db, q.get("cid"), q.get("lid"), q.get("ctx"))
            except Exception:
                logger.exception("route failed")
                return 200, "off"
        if path == "/result":
            return 200, await store.result(db, q.get("id") or "")
    return 404, no


# ------------------------------------------------------------------ our own speech models (127.0.0.1 only)

MAX_LOCAL_BODY = 12 * 1024 * 1024          # ~6 minutes of 8 kHz PCM


def _local_reply(writer, status: int, body: bytes, ctype: str = "application/json"):
    reason = {200: "OK", 400: "Bad Request", 404: "Not Found", 413: "Too Large", 503: "Unavailable"}.get(status, "OK")
    writer.write(f"HTTP/1.1 {status} {reason}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)


async def on_local(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        lines = head.decode("latin-1").split("\r\n")
        method, target = (lines[0].split(" ") + ["", ""])[:2]
        headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:] if ":" in ln)}
        n = int(headers.get("content-length") or 0)
        if n > MAX_LOCAL_BODY:
            _local_reply(writer, 413, b'{"error": "too large"}')
            return
        body = await asyncio.wait_for(reader.readexactly(n), 30) if n else b""
        status, data, ctype = await handle_local(method, target, body)
        _local_reply(writer, status, data, ctype)
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, OSError, ValueError):
        pass
    finally:
        try:
            await writer.drain()
            writer.close()
        except Exception:
            pass


async def handle_local(method: str, target: str, body: bytes) -> tuple[int, bytes, str]:
    url = urlsplit(target)
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    eng = local_speech.ENGINE
    if url.path == "/status" and method == "GET":
        return 200, json.dumps({"engine": eng.state() if eng else None, **local_speech.status()}, ensure_ascii=False).encode(), "application/json"
    if eng is None:
        return 503, b'{"error": "engine off"}', "application/json"
    try:
        if url.path == "/stt" and method == "POST":
            model = "whisper" if q.get("model") == "whisper" else "fast"
            need = local_speech.ready("stt:local_whisper" if model == "whisper" else "stt:local")
            if need:
                return 503, json.dumps({"error": need}, ensure_ascii=False).encode(), "application/json"
            t0 = time.monotonic()
            text = await eng.astt(body, model)
            return 200, json.dumps({"text": text, "ms": int((time.monotonic() - t0) * 1000)}, ensure_ascii=False).encode(), "application/json"
        if url.path == "/tts" and method == "POST":
            need = local_speech.ready("tts:local")
            if need:
                return 503, json.dumps({"error": need}, ensure_ascii=False).encode(), "application/json"
            req = json.loads(body or b"{}")
            text = str(req.get("text") or "")[:1500]
            if not text.strip():
                return 400, b'{"error": "empty text"}', "application/json"
            speed = float(req.get("speed") or 1.0)
            return 200, await eng.atts(text, speed), "application/octet-stream"
    except Exception as e:
        logger.warning("local speech failed: %s", type(e).__name__)
        return 503, json.dumps({"error": f"{type(e).__name__}: {str(e)[:160]}"}, ensure_ascii=False).encode(), "application/json"
    return 404, b'{"error": "not found"}', "application/json"


def local_needs(cfg: dict) -> list[str]:
    out = []
    if config.STT_PROVIDERS[cfg["stt"]["provider"]].get("local"):
        out.append(f"stt:{cfg['stt']['provider']}")
    if config.TTS_PROVIDERS[cfg["tts"]["provider"]].get("local"):
        out.append(f"tts:{cfg['tts']['provider']}")
    return [n for n in out if local_speech.ready(n) is None]


# ------------------------------------------------------------------ heartbeat / main

async def heartbeat():
    try:
        eng = local_speech.ENGINE
        async with store.redis() as r:
            await r.set(HB_KEY, json.dumps({**_state, "at": datetime.now(timezone.utc).isoformat(), "audio_port": config.AUDIO_PORT,
                                            "http_port": config.HTTP_PORT, "local_port": local_speech.LOCAL_PORT,
                                            "local": eng.state() if eng else None}, ensure_ascii=False), ex=180)
    except Exception:
        pass


async def housekeeping():
    while True:
        await heartbeat()
        try:
            row, cfg, secrets = await load()
            needs = local_needs(cfg)
            if needs and local_speech.ENGINE is not None:      # our models in memory before the first caller (also for the test buttons)
                await asyncio.to_thread(local_speech.ENGINE.preload, needs)
            if row and row.enabled and speech.missing("tts", cfg, secrets) is None:     # warm the cache of the fixed texts
                tts = speech.PromptTts(speech.CachedTts(speech.make_tts(cfg, secrets), speech.tts_key(cfg), _tts_cache), await load_prompts(cfg))
                for key in ("intro", "notice", "d_prompt", "d_thanks", "goodbye", "no_input", "not_heard", "error_to_record", "ask_unknown"):
                    await tts.synthesize(cfg["texts"][key])
        except Exception as e:
            _state["last_error"] = f"warm-up: {type(e).__name__}: {str(e)[:160]}"
        await asyncio.sleep(60)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    a = await asyncio.start_server(on_audio, config.BIND, config.AUDIO_PORT)
    h = await asyncio.start_server(on_http, config.BIND, config.HTTP_PORT)
    local_speech.ENGINE = local_speech.Engine()
    loc = await asyncio.start_server(on_local, local_speech.LOCAL_HOST, local_speech.LOCAL_PORT)
    logger.info("listening: audio %s:%s, control %s:%s, local speech %s:%s", config.BIND, config.AUDIO_PORT, config.BIND, config.HTTP_PORT,
                local_speech.LOCAL_HOST, local_speech.LOCAL_PORT)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    hk = asyncio.create_task(housekeeping())
    await stop.wait()
    hk.cancel()
    a.close()
    h.close()
    loc.close()


if __name__ == "__main__":
    asyncio.run(main())
