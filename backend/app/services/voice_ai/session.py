"""
One call of «עוזר קולי» (docs/asterisc/VOICE_AI.md §«Звонок»), independent of the transport: the PBX audio comes through a `Port`
(AudioSocket in production, a scripted fake in the tests), speech through `speech.Stt` / `speech.Tts`, the dialog through `brain.Dialog`.

  D  greeting + «after the beep…» → beep → the message (until `end_silence_s` of quiet or `max_s`) → «thank you» → hang up.
     The message becomes a ticket after the call (actions.finalize: speech-to-text, Claude extracts the fields).
  C  greeting → listen (energy VAD) → speech-to-text → Claude (streamed, sentence by sentence to the synthesizer) → … until
     open_ticket + end_call, silence, a hang-up or the limits. The caller may interrupt the assistant (barge-in).

Time is counted in received frames (the PBX sends 20 ms frames all the time, also in silence), so the tests run without waiting.
A failure of speech or of Claude in C: `on_error` = record → the caller leaves a message (as in D); = shidurit → «fallback», the
dialplan sends the call to Shidurit. The outcome is "done" (hang up) or "fallback".
"""
import asyncio
import collections
import time
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from app.services.voice_ai import audio, config
from app.services.voice_ai.brain import BrainError
from app.services.voice_ai.speech import SpeechError

READ_TIMEOUT = 5.0                     # no frame for 5 s = the line is gone
BARGE_FRAMES = 10                      # 200 ms of speech over the assistant stops it


class Hangup(Exception):
    pass


class Port:
    """The audio of one call. `read` → the next 20 ms frame (None: the caller hung up); `drain` → the frames that came while playing."""
    realtime = True

    async def read(self) -> Optional[bytes]:
        raise NotImplementedError

    def drain(self) -> list[bytes]:
        return []

    async def send(self, frame: bytes) -> None:
        raise NotImplementedError

    async def hangup(self) -> None:
        pass


class CallSession:
    def __init__(self, call: dict, cfg: dict, port: Port, stt, tts, dialog_factory: Optional[Callable[[str], object]] = None,
                 on_event: Optional[Callable[[str, str, bool], Awaitable[None]]] = None):
        self.call, self.cfg, self.port, self.stt, self.tts = call, cfg, port, stt, tts
        self.dialog_factory = dialog_factory
        self.on_event = on_event
        self.mode = call.get("mode") or "D"
        self.known = call.get("known") or {}
        self.t0 = time.monotonic()
        self.heard_ms = 0                          # caller audio received (the clock of the call)
        self.caller_audio = bytearray()            # everything the caller's side sent (the recording kept with the call)
        self.carry: list[bytes] = []               # frames of an interruption, the start of the next utterance
        self.transcript: list[dict] = []
        self.events: list[dict] = []
        self.metrics = {"stt_ms": [], "tts_ms": [], "llm_ms": 0, "turns": 0, "tokens_in": 0, "tokens_out": 0, "interrupted": 0}
        self.fields: dict = {}                     # what open_ticket said
        self.hung_up = False
        self.switched = False                      # C fell back to a recorded message
        self.message_span: Optional[list] = None   # [start_s, end_s] of the message inside caller_audio — only it goes to speech-to-text
        self.identity: Optional[str] = None        # D, a known caller: yes | no | unclear | silence | error — the answer to «האם אני מדברת עם…»
        self.end_reason = ""
        self.fallback_reason = ""
        self.dialog = None

    # ---------------------------------------------------------------- bookkeeping

    def _t(self) -> float:
        return round(self.heard_ms / 1000, 1)

    async def event(self, kind: str, text: str, ok: bool = True):
        self.events.append({"t": self._t(), "kind": kind, "text": text[:500], "ok": ok, "at": datetime.now(timezone.utc).isoformat()})
        if self.on_event:
            try:
                await self.on_event(kind, text, ok)
            except Exception:
                pass

    def note(self, role: str, text: str):
        if text:
            self.transcript.append({"role": role, "text": text, "t": self._t()})

    # ---------------------------------------------------------------- audio in

    async def frame(self) -> bytes:
        try:
            f = await asyncio.wait_for(self.port.read(), READ_TIMEOUT)
        except asyncio.TimeoutError:
            f = None
        if f is None:
            self.hung_up = True
            raise Hangup()
        self.heard_ms += audio.FRAME_MS
        self.caller_audio += f
        return f

    async def listen(self, max_s: int, end_silence_ms: int, no_input_s: float) -> bytes:
        """One utterance (b"" = nothing said within no_input_s). Starts with the frames of an interruption, if any."""
        vad = audio.Vad(self.cfg["dialog"]["vad_level"])
        pre: collections.deque = collections.deque(maxlen=12)        # 240 ms before the speech was detected
        buf = bytearray()
        speech, quiet, waited = False, 0, 0
        for f in self.carry:
            buf += f
        if self.carry:
            speech = True
        self.carry = []
        limit = max_s * audio.RATE * 2
        while True:
            f = await self.frame()
            if not speech:
                waited += audio.FRAME_MS
                pre.append(f)
                if vad.feed(f):
                    speech = True
                    buf += b"".join(pre)
                elif waited >= no_input_s * 1000:
                    return b""
                continue
            buf += f
            quiet = 0 if vad.loud(f) else quiet + audio.FRAME_MS
            if quiet >= end_silence_ms or len(buf) >= limit:
                return bytes(buf)

    # ---------------------------------------------------------------- audio out

    async def play(self, pcm: bytes, barge: bool = False) -> bool:
        """Plays at the pace of the line; True when played to the end, False when the caller interrupted."""
        vad = audio.Vad(self.cfg["dialog"]["vad_level"])
        loud, recent = 0, collections.deque(maxlen=20)
        start = time.monotonic()
        for i, f in enumerate(audio.frames(pcm)):
            for inc in self.port.drain():
                self.heard_ms += audio.FRAME_MS
                self.caller_audio += inc
                recent.append(inc)
                loud = loud + 1 if vad.loud(inc) else 0
            if barge and loud >= BARGE_FRAMES:
                self.carry = list(recent)
                self.metrics["interrupted"] += 1
                return False
            await self.port.send(f)
            if self.port.realtime:
                ahead = start + (i - 2) * audio.FRAME_MS / 1000 - time.monotonic()     # keep ~40 ms queued on the PBX side
                if ahead > 0:
                    await asyncio.sleep(ahead)
        if self.port.realtime:
            for inc in self.port.drain():                   # what came during the last frames — echo of our own voice, dropped
                self.heard_ms += audio.FRAME_MS
                self.caller_audio += inc
        return True

    async def synth(self, text: str) -> bytes:
        t0 = time.monotonic()
        pcm = await self.tts.synthesize(text)
        self.metrics["tts_ms"].append(int((time.monotonic() - t0) * 1000))
        return pcm

    async def say(self, text: str, barge: bool = False) -> bool:
        if not text:
            return True
        pcm = await self.synth(text)
        self.note("assistant", text)
        return await self.play(pcm, barge)

    async def say_parts(self, parts: list[str], barge: bool = False) -> bool:
        """The greeting: its parts one after the other (a fixed part may be the owner's recording), played as one."""
        pcm = b""
        for p in parts:
            pcm += (audio.silence(150) if pcm else b"") + await self.synth(p)
        if not pcm:
            return True
        self.note("assistant", " ".join(parts))
        return await self.play(pcm, barge)

    async def beep(self):
        if self.cfg["record"]["beep"]:
            await self.play(audio.silence(200) + audio.tone(350))

    # ---------------------------------------------------------------- the call

    async def run(self) -> str:
        await self.event("start", f"מצב {self.mode}")
        try:
            out = await (self.run_c() if self.mode == "C" else self.run_d())
        except Hangup:
            self.end_reason = self.end_reason or "caller_hangup"
            await self.event("hangup", "המתקשר ניתק")
            return "done"
        except SpeechError as e:                                     # D, or the fallback message itself could not be said
            self.fallback_reason = str(e)
            await self.event("error", str(e), ok=False)
            return "fallback"
        await self.event("end", self.end_reason or out)
        return out

    async def record_message(self, prompt: Optional[str] = None) -> bytes:
        """The D part: (prompt) → beep → the message; one more try when nothing was said."""
        rc = self.cfg["record"]
        if prompt:
            await self.say(prompt)
        for attempt in range(2):
            await self.beep()
            msg = await self.listen(rc["max_s"], rc["end_silence_s"] * 1000, no_input_s=8)
            if audio.seconds(msg) >= 1.0:
                end = len(self.caller_audio)                         # the message is the last frames the caller sent
                self.message_span = [round((end - len(msg)) / (2 * audio.RATE), 2), round(end / (2 * audio.RATE), 2)]
                await self.event("message", f"הודעה של {audio.seconds(msg):.0f} שניות")
                return msg
            if attempt == 0:
                await self.say(self.cfg["texts"]["d_empty"])
        return b""

    async def confirm_identity(self) -> bool:
        """D, a known caller: the greeting ended with «האם אני מדברת עם {name} מ{company}?» — listen to one short answer.
        Only a clear «yes» counts; no answer, «no», an unclear answer or a speech error lead to the full prompt (name, company, problem)."""
        dg = self.cfg["dialog"]
        utt = await self.listen(6, dg["end_silence_ms"], dg["no_input_s"])
        if not utt:
            self.identity = "silence"
        else:
            try:
                t0 = time.monotonic()
                text = await self.stt.transcribe(utt)
                self.metrics["stt_ms"].append(int((time.monotonic() - t0) * 1000))
                self.note("caller", text)
                ans = config.yes_no(text)
                self.identity = "unclear" if ans is None else ("yes" if ans else "no")
            except SpeechError as e:
                self.identity = "error"
                await self.event("error", f"תמלול התשובה: {e}", ok=False)
        await self.event("identity", {"yes": "המתקשר אישר את השם והחברה", "no": "המתקשר אמר שזה לא הוא"}.get(self.identity, "אין תשובה ברורה — ההנחיה המלאה"),
                         ok=self.identity in ("yes", "no"))
        return self.identity == "yes"

    async def run_d(self) -> str:
        await self.say_parts(config.greeting_parts(self.cfg, self.known, "D"))
        prompt = None
        if config.d_asks(self.known):
            t = self.cfg["texts"]
            prompt = t["d_prompt_known"] if await self.confirm_identity() else t["d_prompt"]
        msg = await self.record_message(prompt)
        await self.say(self.cfg["texts"]["d_thanks"] if msg else self.cfg["texts"]["goodbye"])
        self.end_reason = "message" if msg else "no_message"
        return "done"

    async def run_c(self) -> str:
        dg = self.cfg["dialog"]
        parts = config.greeting_parts(self.cfg, self.known, "C")
        try:
            self.dialog = self.dialog_factory(config.system_prompt(self.cfg, self.known, self.call.get("caller"), " ".join(parts),
                                                                              self.call.get("names")))
            await self.say_parts(parts, barge=dg["barge_in"])
        except (BrainError, SpeechError) as e:
            return await self.on_failure(e)
        silent = 0
        while True:
            if self.heard_ms >= dg["max_call_s"] * 1000 or self.metrics["turns"] >= dg["max_turns"]:
                await self.event("limit", "הגבלת אורך השיחה")
                await self.say(self.cfg["texts"]["too_long"])
                self.end_reason = "limit"
                return "done"
            utt = await self.listen(dg["max_utterance_s"], dg["end_silence_ms"], dg["no_input_s"])
            if not utt:
                silent += 1
                if silent >= 3:
                    await self.say(self.cfg["texts"]["goodbye"])
                    self.end_reason = "silence"
                    return "done"
                await self.say(self.cfg["texts"]["no_input"], barge=dg["barge_in"])
                continue
            silent = 0
            try:
                t0 = time.monotonic()
                text = await self.stt.transcribe(utt)
                self.metrics["stt_ms"].append(int((time.monotonic() - t0) * 1000))
            except SpeechError as e:
                return await self.on_failure(e)
            if not text:
                await self.say(self.cfg["texts"]["not_heard"], barge=dg["barge_in"])
                continue
            self.note("caller", text)
            self.metrics["turns"] += 1
            try:
                res = await self.reply(text)
            except (BrainError, SpeechError) as e:
                return await self.on_failure(e)
            if res["end"]:
                if self.fields and not res["text"]:
                    await self.say(self.cfg["texts"]["closing"])
                self.end_reason = next((a.get("reason") for n, a in res["tools"] if n == "end_call"), "done") or "done"
                return "done"

    async def reply(self, text: str) -> dict:
        """One turn of Claude, spoken while it is written: the synthesizer gets every sentence at once, a player task plays them in order."""
        q: asyncio.Queue = asyncio.Queue()
        state = {"interrupted": False}
        barge = self.cfg["dialog"]["barge_in"]

        async def player():
            while True:
                item = await q.get()
                if item is None:
                    return
                if state["interrupted"]:
                    continue
                if not await self.play(item, barge):
                    state["interrupted"] = True

        async def on_sentence(s: str):
            pcm = await self.synth(s)
            self.note("assistant", s)
            await q.put(pcm)

        task = asyncio.create_task(player())
        try:
            res = await self.dialog.turn(text, on_sentence, self.tool)
        finally:
            await q.put(None)
            try:
                await task
            except Hangup:
                raise
        u = self.dialog.usage
        self.metrics.update(llm_ms=u["ms"], tokens_in=u["input"], tokens_out=u["output"])
        return res

    async def tool(self, name: str, args: dict) -> str:
        if name != "open_ticket":
            return "כלי לא מוכר"
        if self.fields:
            return "הקריאה כבר נרשמה בשיחה הזאת."
        self.fields = {"caller_name": str(args.get("caller_name") or "")[:120], "company": str(args.get("company") or "")[:120],
                       "subject": str(args.get("problem") or "")[:120], "details": str(args.get("details") or "")[:2000],
                       "callback_number": str(args.get("callback_number") or "")[:30], "email": str(args.get("email") or "")[:120],
                       "urgent": bool(args.get("urgent")), "has_request": True, "from": "dialog"}
        await self.event("ticket", "נרשמה בקשה לפתיחת קריאה" + (" (דחוף)" if self.fields["urgent"] else ""))
        return "הקריאה נרשמה ותיפתח במערכת מיד אחרי השיחה; טכנאי יחזור ללקוח בהקדם."

    async def on_failure(self, e: Exception) -> str:
        await self.event("error", str(e), ok=False)
        self.fallback_reason = str(e)
        if self.cfg["on_error"] == "record":
            self.switched = True
            msg = await self.record_message(self.cfg["texts"]["error_to_record"])
            await self.say(self.cfg["texts"]["d_thanks"] if msg else self.cfg["texts"]["goodbye"])
            self.end_reason = "error_message"
            return "done"
        try:
            await self.say(self.cfg["texts"]["error_to_human"])
        except SpeechError:
            pass
        self.end_reason = "error_shidurit"
        return "fallback"

    def result(self) -> dict:
        m = self.metrics
        avg = lambda xs: int(sum(xs) / len(xs)) if xs else None   # noqa: E731
        return {"transcript": self.transcript, "events": self.events, "fields": self.fields, "hung_up": self.hung_up, "switched": self.switched,
                "end_reason": self.end_reason, "fallback_reason": self.fallback_reason, "audio": bytes(self.caller_audio),
                "metrics": {"stt_ms": avg(m["stt_ms"]), "tts_ms": avg(m["tts_ms"]), "llm_ms": m["llm_ms"], "turns": m["turns"],
                            "tokens_in": m["tokens_in"], "tokens_out": m["tokens_out"], "interrupted": m["interrupted"],
                            "seconds": round(self.heard_ms / 1000, 1), "message": self.message_span, "identity": self.identity}}
