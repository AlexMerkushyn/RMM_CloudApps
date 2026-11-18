"""
«עוזר קולי» — the live dialog (mode C) through Vapi.ai instead of our own pipeline (owner 2026-11-15; docs/asterisc/VOICE_AI.md §«Vapi»).

The PBX side does not change: the call still comes over AudioSocket to servicedesk-voice; here its audio is bridged to Vapi:

  1. POST https://api.vapi.ai/call — websocket transport (raw pcm_s16le, 8 kHz both ways) and a TRANSIENT assistant built from the
     portal's settings: the greeting (firstMessage), our dialog rules (config.vapi_prompt), the chosen model (Claude / OpenAI / Gemini / Grok),
     a Hebrew transcriber and voice with the owner's speed / pauses / interruption settings, the Hang Up tool only (silent — our closing is
     the last words), no background sound, no server URL — Vapi never calls the portal (no inbound webhook, nothing opened to the internet).
  2. the audio: caller frames → binary websocket frames; Vapi's audio → 20 ms frames to Asterisk, paced in real time, silence in between
     and until the line is released;
     the JSON message «user-interrupted» drops what is still queued (barge-in). Either side hanging up ends the bridge.
  3. after the call GET /call/{id}: the transcript (artifact.messages), endedReason, the real cost and its breakdown → the call row;
     the ticket is opened by actions.finalize from the transcript (Claude reads it — the same path as a voice message), so dry run,
     Priority / e-mail and every rule stay the same.

Any failure before the dialog starts → «fallback» (the PBX sends the call to Shidurit, as before). Mode D always uses our own pipeline.
The Vapi key is a stored secret (never logged); our Claude key goes to Vapi only when the owner switched «byok_anthropic» on.
"""
import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx

from app.services.voice_ai import audio, config
from app.services.voice_ai.brain import EXTRACT_SCHEMA
from app.services.voice_ai.session import Port

log = logging.getLogger("servicedesk-voice")
API = "https://api.vapi.ai"
FRAME = audio.RATE * 2 * audio.FRAME_MS // 1000          # 320 bytes = 20 ms of 8 kHz 16-bit mono
ROLES = {"user": "caller", "bot": "assistant", "assistant": "assistant"}


class VapiError(Exception):
    pass


OUTPUT_NAME = "portal_ticket"
POLL_WAIT = 1.5          # seconds between GET /call polls after the dialog
OUTPUT_POLLS = 12        # polls to wait for the structured output once the call is «ended» (the line is already released)
FIELD_HINTS = {
    "has_request": "true when the caller asked for anything (a problem, a question, a call back); false only for silence, a wrong number, "
                   "an advertisement or a hang-up",
    "caller_name": "the caller's name as said, in Hebrew; empty if not said",
    "company": "the caller's company as said, in Hebrew; empty if not said",
    "subject": "the problem in a few words, up to 60 characters, in Hebrew",
    "details": "everything useful for the technician, 1-5 sentences, in Hebrew",
    "callback_number": "the number to call back, digits only; empty if not said",
    "email": "the e-mail address the caller said; empty if not said",
    "urgent": "true only for a real emergency (a server or the whole office down, a security incident, 'urgent' said explicitly)",
}


def ticket_output(cfg: dict, call: dict) -> dict:
    """Vapi's own extraction of the ticket fields after the call (artifactPlan.structuredOutputs, the same fields and rules as brain.extract) —
    done and billed by Vapi, so a Vapi call needs no credit on our Anthropic account (owner 2026-11-15)."""
    known = call.get("known") or {}
    who = (f" Caller ID: {call.get('caller') or 'hidden'}. What the portal knows about this number: "
           + (json.dumps(known, ensure_ascii=False) if known else "nothing") + ".")
    props = {k: {"type": v["type"], "description": FIELD_HINTS[k]} for k, v in EXTRACT_SCHEMA["properties"].items()}
    return {"type": "ai", "name": OUTPUT_NAME, "description": config.extract_rules(cfg) + who,
            "schema": {"type": "object", "properties": props, "required": list(EXTRACT_SCHEMA["required"])},
            "model": dict(zip(("provider", "model"), output_model(cfg["vapi"]["model"])), maxTokens=1500)}


def output_model(model: str) -> tuple[str, str]:
    """The model of the structured output: the dialog's own, unless Vapi does not take its provider there (xAI)."""
    provider = config.VAPI_MODEL_PROVIDER.get(model, "anthropic")
    return (provider, model) if provider in ("anthropic", "openai", "google") else config.VAPI_OUTPUT_FALLBACK


# Hebrew words that never / always stop the assistant (stopSpeakingPlan) — next to Vapi's English defaults, which callers also use
ACK_PHRASES = ["כן", "אוקיי", "בסדר", "אהה", "נכון", "מממ", "יופי", "טוב", "הבנתי", "ok", "okay", "yes", "mm-hmm", "uh-huh"]
STOP_PHRASES = ["רגע", "חכי", "עצרי", "שניה", "סליחה", "לא", "stop", "wait", "no"]
SILENCE = b"\x00" * FRAME


def ticket_fields(data: dict) -> Optional[dict]:
    """GET /call/{id} → the fields of our structured output (artifact.structuredOutputs = {id: {name, result}}), or None when Vapi gave none."""
    so = (data.get("artifact") or {}).get("structuredOutputs") or data.get("structuredOutputs")
    items = so.values() if isinstance(so, dict) else so if isinstance(so, list) else []
    for it in items:
        if isinstance(it, dict) and it.get("name") == OUTPUT_NAME and isinstance(it.get("result"), dict):
            r = it["result"]
            return {k: (r.get(k) is True if k in ("has_request", "urgent") else str(r.get(k) or "").strip()[:2000])
                    for k in EXTRACT_SCHEMA["properties"]}
    return None


def assistant_body(cfg: dict, call: dict, secrets: dict) -> dict:
    """The transient assistant of one call (docs.vapi.ai/api-reference/calls/create)."""
    va = cfg["vapi"]
    known = call.get("known") or {}
    greeting = config.greeting(cfg, known, "C")
    voice = {"provider": va["voice"], "voiceId": va["voice_id"], "speed": va["speed"]}
    if va["voice"] == "11labs":
        voice.update(model="eleven_v3", stability=va["stability"], similarityBoost=va["similarity"])   # the only ElevenLabs model with Hebrew
    if va["voice"] == "openai":
        voice["model"] = "gpt-4o-mini-tts"
    provider = config.VAPI_MODEL_PROVIDER.get(va["model"], "anthropic")
    dg = cfg["dialog"]
    body = {
        "name": "compucenter-voice-ai",
        "firstMessageMode": "assistant-speaks-first",
        "firstMessage": greeting,
        "transcriber": dict(config.VAPI_TRANSCRIBERS[va["transcriber"]]["body"]),
        "model": {"provider": provider, "model": va["model"], "maxTokens": 400, "temperature": va["temperature"],
                  "messages": [{"role": "system", "content": config.vapi_prompt(cfg, known, call.get("caller"), greeting, call.get("names"))}],
                  # the tool says nothing: without this Vapi adds its own «goodbye» («להתראות»), which talked over our closing and clipped
                  # into a loud noise at the end (owner's test call 2026-11-15)
                  "tools": [{"type": "endCall", "messages": [{"type": "request-start", "content": ""}]}]},
        "voice": voice,
        "backgroundSound": "off",
        "firstMessageInterruptionsEnabled": va["greeting_interrupt"],
        "startSpeakingPlan": {"waitSeconds": va["wait_s"],
                              "transcriptionEndpointingPlan": {"onPunctuationSeconds": 0.1, "onNoPunctuationSeconds": va["end_pause_s"],
                                                               "onNumberSeconds": min(3.0, max(1.0, va["end_pause_s"]))}},
        "stopSpeakingPlan": {"numWords": va["interrupt_words"], "acknowledgementPhrases": ACK_PHRASES, "interruptionPhrases": STOP_PHRASES},
        "maxDurationSeconds": max(60, min(dg["max_call_s"], 1800)),
        "hooks": [{"on": "customer.speech.timeout", "options": {"timeoutSeconds": max(10, dg["no_input_s"] * 3)},
                   "do": [{"type": "say", "exact": cfg["texts"]["too_long"]}, {"type": "tool", "tool": {"type": "endCall"}}]}],
        "serverMessages": [],                               # nothing is sent to a server: the portal fetches the call afterwards
        "clientMessages": ["user-interrupted", "status-update", "transcript"],
        "metadata": {"portal_call": str(call.get("id") or "")},
        "artifactPlan": {"structuredOutputs": [ticket_output(cfg, call)]},
    }
    if va["denoise"]:
        body["backgroundSpeechDenoisingPlan"] = {"smartDenoisingPlan": {"enabled": True}}
    if va["byok_anthropic"] and provider == "anthropic" and secrets.get("anthropic"):
        body["credentials"] = [{"provider": "anthropic", "apiKey": secrets["anthropic"]}]
    return body


def call_body(cfg: dict, call: dict, secrets: dict) -> dict:
    return {"transport": {"provider": "vapi.websocket", "audioFormat": {"format": "pcm_s16le", "container": "raw", "sampleRate": audio.RATE}},
            "assistant": assistant_body(cfg, call, secrets)}


def transcript_of(data: dict) -> list[dict]:
    """GET /call/{id} → our transcript [{role, text, t}] (caller / assistant only)."""
    msgs = ((data.get("artifact") or {}).get("messages")) or data.get("messages") or []
    out = []
    for m in msgs:
        role = ROLES.get(m.get("role"))
        text = (m.get("message") or "").strip() if isinstance(m.get("message"), str) else ""
        if role and text:
            t = m.get("secondsFromStart")
            out.append({"role": role, "text": text, "t": round(float(t), 1) if isinstance(t, (int, float)) else None})
    return out


class Bridge:
    """One call: AudioSocket ⇄ Vapi websocket. `http` / `connect` are the seams of the tests (no network there)."""

    def __init__(self, cfg: dict, secrets: dict, call: dict, port: Port, http: Optional[httpx.AsyncClient] = None,
                 connect: Optional[Callable] = None):
        self.cfg, self.secrets, self.call, self.port = cfg, secrets, call, port
        self.http = http
        self.connect = connect
        self.out_q: asyncio.Queue = asyncio.Queue()
        self.caller_audio = bytearray()
        self.events: list[dict] = []
        self.t0 = time.monotonic()
        self.hung_up = False
        self.interrupted = 0
        self.vapi_id = ""
        self.end_reason = ""
        self.fallback_reason = ""
        self.player: Optional[asyncio.Task] = None

    def _event(self, kind: str, text: str, ok: bool = True):
        self.events.append({"t": round(time.monotonic() - self.t0, 1), "kind": kind, "text": text[:500], "ok": ok, "at": datetime.now(timezone.utc).isoformat()})

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.secrets.get('vapi', '')}"}

    async def _client(self) -> httpx.AsyncClient:
        return self.http or httpx.AsyncClient(timeout=15.0)

    async def create(self) -> str:
        c = await self._client()
        try:
            r = await c.post(f"{API}/call", headers=self._headers(), json=call_body(self.cfg, self.call, self.secrets))
        finally:
            if self.http is None:
                await c.aclose()
        if r.status_code >= 300:
            msg = ""
            try:
                msg = str((r.json() or {}).get("message") or "")[:200]
            except ValueError:
                pass
            raise VapiError(f"Vapi: HTTP {r.status_code}" + (f" — {msg}" if msg else ""))
        data = r.json()
        self.vapi_id = str(data.get("id") or "")
        url = ((data.get("transport") or {}).get("websocketCallUrl")) or ""
        if not url.startswith("wss://"):
            raise VapiError("Vapi לא החזיר כתובת websocket")
        return url

    async def fetch(self, tries: int = 30, wait: Optional[float] = None, output_wait: Optional[int] = None) -> dict:
        """The ended call (transcript, cost, our structured output). Vapi finishes the report a moment after the hang-up and the structured
        output a little later — wait for it at most `output_wait` more polls (the line is already released, nobody waits on the phone)."""
        if not self.vapi_id:
            return {}
        wait = POLL_WAIT if wait is None else wait
        output_wait = OUTPUT_POLLS if output_wait is None else output_wait
        c = await self._client()
        data: dict = {}
        ended = 0
        try:
            for _ in range(tries):
                r = await c.get(f"{API}/call/{self.vapi_id}", headers=self._headers())
                if r.status_code < 300:
                    data = r.json()
                    if data.get("status") == "ended" and (data.get("artifact") or data.get("endedReason")):
                        ended += 1
                        if ticket_fields(data) is not None or ended > output_wait:
                            break
                await asyncio.sleep(wait)
        except httpx.HTTPError as e:
            self._event("vapi", f"קריאת סיכום השיחה מ-Vapi נכשלה: {type(e).__name__}", ok=False)
        finally:
            if self.http is None:
                await c.aclose()
        return data

    async def run(self) -> str:
        """«done» (the dialog happened — finalize makes the ticket) or «fallback» (Vapi did not start: Shidurit)."""
        try:
            url = await self.create()
        except (VapiError, httpx.HTTPError) as e:
            self.fallback_reason = str(e) if isinstance(e, VapiError) else f"Vapi: {type(e).__name__}"
            self._event("vapi", self.fallback_reason, ok=False)
            return "fallback"
        self._event("vapi", "השיחה עברה ל-Vapi")
        connect = self.connect
        if connect is None:
            import websockets
            connect = lambda u: websockets.connect(u, max_size=2 ** 22, open_timeout=10)   # noqa: E731
        try:
            async with connect(url) as ws:
                await self._pump(ws)
        except Exception as e:                                  # the socket broke: if nothing was heard yet → Shidurit
            if not self.caller_audio:
                self.fallback_reason = f"Vapi websocket: {type(e).__name__}"
                self._event("vapi", self.fallback_reason, ok=False)
                return "fallback"
            self._event("vapi", f"החיבור ל-Vapi נסגר: {type(e).__name__}", ok=False)
        return "done"

    async def _pump(self, ws):
        async def up():                                         # the caller → Vapi
            while True:
                f = await self.port.read()
                if f is None:
                    self.hung_up = True
                    try:
                        await ws.send(json.dumps({"type": "end-call"}))
                    except Exception:
                        pass
                    return
                self.caller_audio += f
                await ws.send(f)

        async def down():                                       # Vapi → a queue (bursts are fine)
            buf = b""
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    buf += bytes(msg)
                    while len(buf) >= FRAME:
                        await self.out_q.put(buf[:FRAME])
                        buf = buf[FRAME:]
                else:
                    try:
                        m = json.loads(msg)
                    except ValueError:
                        continue
                    kind = m.get("type")
                    if kind == "user-interrupted":              # barge-in: drop what was not played yet
                        self.interrupted += 1
                        buf = b""
                        while not self.out_q.empty():
                            self.out_q.get_nowait()
                    elif kind == "status-update" and m.get("status") == "ended":
                        self.end_reason = str(m.get("endedReason") or "")
            return

        async def play():                                       # the queue → Asterisk, one frame every 20 ms
            nxt = time.monotonic()
            while True:
                if self.port.realtime:                          # a steady stream: silence while Vapi is quiet and after it hung up, until
                    try:                                        # the line is released (a stopped stream ends in carrier noise)
                        f = self.out_q.get_nowait()
                    except asyncio.QueueEmpty:
                        f = SILENCE
                else:
                    f = await self.out_q.get()
                await self.port.send(f)
                nxt += audio.FRAME_MS / 1000
                ahead = nxt - time.monotonic()
                if ahead > 0 and self.port.realtime:
                    await asyncio.sleep(ahead)
                elif ahead < -0.2:
                    nxt = time.monotonic()

        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        player = self.player = asyncio.create_task(play())
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.sleep(0)
            if not self.hung_up:                                # Vapi ended it: let the last words play out (at most 8 s);
                end = time.monotonic() + 8                      # the player keeps sending silence until run_call releases the line
                while not self.out_q.empty() and time.monotonic() < end:
                    await asyncio.sleep(0.05)
            else:
                self.stop_audio()
            try:
                await ws.close()
            except Exception:
                pass

    def stop_audio(self):
        if self.player is not None:
            self.player.cancel()
            self.player = None

    def result(self, data: dict) -> dict:
        """The same shape as CallSession.result() (store.finish)."""
        cb = data.get("costBreakdown") or {}
        cost = data.get("cost")
        reason = str(data.get("endedReason") or self.end_reason or ("caller-hung-up" if self.hung_up else ""))
        if data:
            self._event("vapi", f"סיום: {reason or '—'}" + (f" · עלות Vapi ${float(cost):.3f}" if isinstance(cost, (int, float)) else ""))
        fields: dict = {}
        if data:
            got = ticket_fields(data)
            if got is not None:
                fields = {**got, "from": "vapi"}
                self._event("vapi", "Vapi מילא את שדות הקריאה" if got["has_request"] else "Vapi: לא נמצאה בקשה בשיחה")
            else:
                self._event("vapi", "Vapi לא החזיר את שדות הקריאה — Claude של הפורטל ימלא אותם מהתמליל", ok=False)
        return {"transcript": transcript_of(data), "events": self.events, "fields": fields, "hung_up": self.hung_up, "switched": False,
                "end_reason": reason[:120], "fallback_reason": self.fallback_reason, "audio": bytes(self.caller_audio),
                "metrics": {"engine": "vapi", "vapi_call": self.vapi_id, "vapi_cost": cost if isinstance(cost, (int, float)) else None,
                            "vapi_breakdown": {k: cb.get(k) for k in ("stt", "llm", "tts", "vapi", "transport", "total", "llmPromptTokens",
                                                                      "llmCompletionTokens", "ttsCharacters") if k in cb},
                            "interrupted": self.interrupted, "seconds": round(len(self.caller_audio) / (audio.RATE * 2), 1)}}


async def run_call(cfg: dict, secrets: dict, call: dict, port: Port, http=None, connect=None,
                   on_done: Optional[Callable] = None) -> tuple[str, dict]:
    """After the dialog: `on_done(partial result)` saves the call as «done», THEN the line is released (no silence while Vapi finishes its
    report, and the PBX's /result already says «done»), THEN Vapi's report is read (transcript, cost, the ticket fields)."""
    b = Bridge(cfg, secrets, call, port, http=http, connect=connect)
    data: dict = {}
    try:
        outcome = await b.run()
        if b.vapi_id and outcome == "done":
            if on_done is not None:
                await on_done(b.result({}))
            b.stop_audio()
            await port.hangup()
            data = await b.fetch()
    finally:
        b.stop_audio()
    return outcome, b.result(data)


async def ping(api_key: str, http: Optional[httpx.AsyncClient] = None) -> dict:
    """The settings page's «בדיקה»: the key works (GET /call?limit=1)."""
    if not api_key:
        raise VapiError("חסר מפתח API של Vapi")
    c = http or httpx.AsyncClient(timeout=15.0)
    t0 = time.monotonic()
    try:
        r = await c.get(f"{API}/call", params={"limit": 1}, headers={"Authorization": f"Bearer {api_key}"})
    except httpx.HTTPError as e:
        raise VapiError(f"Vapi: אין חיבור ({type(e).__name__})") from e
    finally:
        if http is None:
            await c.aclose()
    if r.status_code in (401, 403):
        raise VapiError("Vapi: המפתח נדחה (צריך את ה-Private key)")
    if r.status_code >= 300:
        raise VapiError(f"Vapi: HTTP {r.status_code}")
    return {"ok": True, "ms": int((time.monotonic() - t0) * 1000)}
