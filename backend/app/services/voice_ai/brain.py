"""
The «brain» of «עוזר קולי» — Claude through the official `anthropic` SDK (docs/asterisc/VOICE_AI.md §«Мозг»).

  Dialog.turn     mode C: one streamed reply to the caller; every finished sentence goes to the synthesizer at once (low latency),
                  the tools are only `open_ticket` and `end_call` — the model physically cannot do anything else
  extract         mode D (and a C call that ended before open_ticket): the ticket fields from what the caller said (structured output)
  ping            the settings page's «בדיקה» and the credit check of voice_ai_tick (credit.check)

Every answer marks the Anthropic credit «ok» and counts its tokens (credit.mark / credit.spent: call / sim / check); the error «credit balance
is too low» marks it «empty» (the PBX then gets «off»).

Opus 5.5 / Sonnet 5.5 requests carry the server-side refusal fallback (beta `server-side-fallback-2026-07-01`, `fallbacks: "default"`);
a refusal that still comes back is an error of the call (the session falls back to recording / Shidurit).
"""
import json
import re
import time
from typing import Any, Awaitable, Callable, Optional

import anthropic
from anthropic import AsyncAnthropic

from app.services.voice_ai import credit
from app.services.voice_ai.config import EXTRACT_RULES

FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
SENTENCE_END = re.compile(r"[.!?…:;]\s+|\n+")
MIN_SENTENCE = 12                     # a shorter piece waits for the next one (no «כן.» said as its own clip)

TOOLS = [
    {
        "name": "open_ticket",
        "description": "Open the service ticket in the company's ticket system. Call it once, only after the caller confirmed the summary.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "caller_name": {"type": "string", "description": "The caller's name as they said it (Hebrew letters if Hebrew)."},
                "company": {"type": "string", "description": "The caller's company."},
                "problem": {"type": "string", "description": "Short subject of the problem, up to 60 characters, Hebrew."},
                "details": {"type": "string", "description": "Everything useful for the technician, 1-5 sentences, Hebrew."},
                "callback_number": {"type": "string", "description": "Digits only, the number to call back."},
                "email": {"type": "string", "description": "E-mail if given, else empty."},
                "urgent": {"type": "boolean"},
            },
            "required": ["caller_name", "company", "problem", "details", "callback_number", "email", "urgent"],
            "additionalProperties": False,
        },
    },
    {
        "name": "end_call",
        "description": "Hang up after your last sentence was said.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string", "enum": ["done", "caller_request", "no_request", "wrong_number", "not_cooperating", "other"]}},
            "required": ["reason"],
            "additionalProperties": False,
        },
    },
]

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "has_request": {"type": "boolean"},
        "caller_name": {"type": "string"},
        "company": {"type": "string"},
        "subject": {"type": "string"},
        "details": {"type": "string"},
        "callback_number": {"type": "string"},
        "email": {"type": "string"},
        "urgent": {"type": "boolean"},
    },
    "required": ["has_request", "caller_name", "company", "subject", "details", "callback_number", "email", "urgent"],
    "additionalProperties": False,
}


class BrainError(Exception):
    """kind: credit | auth | rate | model | permission | http | connection | other (credit = no money on the Anthropic account)."""

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(message)
        self.kind = kind


def client_for(api_key: str, timeout: float = 25.0) -> AsyncAnthropic:
    if not api_key:
        raise BrainError("חסר מפתח API של Anthropic (Claude)")
    return AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=1)


def _api_error(e: Exception) -> BrainError:
    if isinstance(e, anthropic.AuthenticationError):
        return BrainError("Claude: מפתח ה-API נדחה", "auth")
    if isinstance(e, anthropic.RateLimitError):
        return BrainError("Claude: חריגה ממגבלת הקצב", "rate")
    if isinstance(e, anthropic.APIStatusError):
        body = e.body if isinstance(e.body, dict) else {}
        err = body.get("error") if isinstance(body.get("error"), dict) else {}
        said = str(err.get("message") or "").strip()              # Anthropic's own reason (never carries the key)
        if "credit balance" in said.lower():
            return BrainError("Claude: אין יתרה בחשבון Anthropic — צריך לטעון קרדיט ב-console.anthropic.com ← Plans & Billing (המפתח עצמו תקין)", "credit")
        if e.status_code == 404 or err.get("type") == "not_found_error":
            return BrainError(f"Claude: המודל לא זמין בחשבון הזה ({said[:160]})" if said else "Claude: המודל לא זמין בחשבון הזה", "model")
        if e.status_code == 403 or err.get("type") == "permission_error":
            return BrainError("Claude: למפתח אין הרשאה" + (f" — {said[:160]}" if said else ""), "permission")
        return BrainError(f"Claude: HTTP {e.status_code}" + (f" — {said[:200]}" if said else ""), "http")
    if isinstance(e, anthropic.APIConnectionError):
        return BrainError("Claude: אין חיבור לשרת", "connection")
    return BrainError(f"Claude: {type(e).__name__}")


async def _failed(e: Exception) -> BrainError:
    err = _api_error(e)
    if err.kind == "credit":
        await credit.mark(False, str(err))
    return err


async def _answered(model: str, msg, source: str, checked: bool = False) -> None:
    u = getattr(msg, "usage", None)
    await credit.mark(True, checked=checked)
    await credit.spent(model, int(getattr(u, "input_tokens", 0) or 0) if u else 0, int(getattr(u, "output_tokens", 0) or 0) if u else 0, source)


def block_dicts(content) -> list[dict]:
    """The assistant turn as plain dicts (kept in the call / returned to the simulator and sent back unchanged — thinking blocks included)."""
    out = []
    for b in content:
        out.append(b.model_dump(mode="json", exclude_none=True) if hasattr(b, "model_dump") else dict(b))
    return out


class Dialog:
    """One live call: the system prompt and the history; `turn` sends what the caller said and streams the reply."""

    def __init__(self, api_key: str, model: str, effort: str, system: str, client: Optional[AsyncAnthropic] = None):
        self.client = client or client_for(api_key)
        self.model, self.effort, self.system = model, effort, system
        self.messages: list[dict] = []
        self.usage = {"input": 0, "output": 0, "requests": 0, "ms": 0}
        self.source = "call"                                 # the simulator sets «sim» (credit.spent)

    async def _stream(self, on_sentence: Callable[[str], Awaitable[None]]):
        kw: dict[str, Any] = dict(model=self.model, max_tokens=4096, system=[{"type": "text", "text": self.system}], messages=self.messages,
                                  tools=TOOLS, output_config={"effort": self.effort})
        t0 = time.monotonic()
        buf = ""
        try:
            if self.model in FALLBACK_MODELS:
                cm = self.client.beta.messages.stream(**kw, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                cm = self.client.messages.stream(**kw)
            async with cm as stream:
                async for text in stream.text_stream:
                    buf += text
                    while True:
                        m = None
                        for mm in SENTENCE_END.finditer(buf):
                            if mm.end() >= MIN_SENTENCE:
                                m = mm
                                break
                        if not m:
                            break
                        piece, buf = buf[:m.end()].strip(), buf[m.end():]
                        if piece:
                            await on_sentence(piece)
                if buf.strip():
                    await on_sentence(buf.strip())
                msg = await stream.get_final_message()
        except anthropic.APIError as e:
            raise await _failed(e) from e
        await _answered(self.model, msg, self.source)
        self.usage["requests"] += 1
        self.usage["ms"] += int((time.monotonic() - t0) * 1000)
        u = getattr(msg, "usage", None)
        if u is not None:
            self.usage["input"] += int(getattr(u, "input_tokens", 0) or 0)
            self.usage["output"] += int(getattr(u, "output_tokens", 0) or 0)
        if msg.stop_reason == "refusal":
            raise BrainError("Claude סירב להמשיך את השיחה")
        return msg

    async def turn(self, caller_text: str, on_sentence: Callable[[str], Awaitable[None]],
                   on_tool: Callable[[str, dict], Awaitable[str]]) -> dict:
        """What the caller said → the reply (spoken through `on_sentence`) and the tools it called (each answered by `on_tool`).
        Returns {"text": all that was said, "tools": [(name, input)], "end": bool}."""
        self.messages.append({"role": "user", "content": caller_text})
        said, tools, end = [], [], False

        async def speak(s: str):
            said.append(s)
            await on_sentence(s)

        for _ in range(4):                                   # reply → tool → reply → … (at most a few rounds a turn)
            msg = await self._stream(speak)
            self.messages.append({"role": "assistant", "content": block_dicts(msg.content)})
            uses = [b for b in msg.content if getattr(b, "type", "") == "tool_use"]
            if not uses or msg.stop_reason == "max_tokens":
                break
            results = []
            for b in uses:
                args = b.input if isinstance(b.input, dict) else {}
                tools.append((b.name, args))
                if b.name == "end_call":
                    end = True
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": "השיחה תסתיים אחרי המשפט האחרון."})
                    continue
                try:
                    res = await on_tool(b.name, args)
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": res})
                except Exception as e:                       # a tool error goes back to the model, it tells the caller
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": f"שגיאה: {e}", "is_error": True})
            self.messages.append({"role": "user", "content": results})
            if end:
                break
        return {"text": " ".join(said), "tools": tools, "end": end}


async def extract(api_key: str, model: str, transcript: str, caller: Optional[str], known: dict, client: Optional[AsyncAnthropic] = None,
                  source: str = "call", rules: Optional[str] = None) -> dict:
    """The ticket fields from what the caller said. Never raises for an empty text (has_request false)."""
    if not (transcript or "").strip():
        return {"has_request": False, "caller_name": "", "company": "", "subject": "", "details": "", "callback_number": "", "email": "", "urgent": False}
    c = client or client_for(api_key, timeout=60.0)
    who = f"Caller ID: {caller or 'hidden'}. What the portal knows about this number: " + (json.dumps(known, ensure_ascii=False) if known else "nothing") + "."
    try:
        msg = await c.messages.create(model=model, max_tokens=4096, system=rules or EXTRACT_RULES,
                                      messages=[{"role": "user", "content": f"{who}\n\nWhat was said:\n{transcript}"}],
                                      output_config={"effort": "low", "format": {"type": "json_schema", "schema": EXTRACT_SCHEMA}})
    except anthropic.APIError as e:
        raise await _failed(e) from e
    await _answered(model, msg, source)
    if msg.stop_reason == "refusal":
        raise BrainError("Claude סירב לעבד את ההודעה")
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise BrainError("Claude החזיר תשובה לא תקינה") from e
    return {k: data.get(k, False if k in ("has_request", "urgent") else "") for k in EXTRACT_SCHEMA["properties"]}


async def ping(api_key: str, model: str, client: Optional[AsyncAnthropic] = None, max_tokens: int = 512, source: str = "check") -> dict:
    """The «בדיקה» button (and credit.check with a few tokens): an answer at all = the key works and the account has credit."""
    c = client or client_for(api_key, timeout=30.0)
    t0 = time.monotonic()
    try:
        msg = await c.messages.create(model=model, max_tokens=max_tokens, output_config={"effort": "low"},
                                      messages=[{"role": "user", "content": "ענו במילה אחת בעברית: שלום"}])
    except anthropic.APIError as e:
        raise await _failed(e) from e
    await _answered(model, msg, source, checked=True)
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
    return {"ok": True, "ms": int((time.monotonic() - t0) * 1000), "model": msg.model, "text": text[:80]}
