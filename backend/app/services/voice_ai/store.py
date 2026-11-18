"""
Database side of «עוזר קולי»: the settings row and its decrypted snapshot, the decision for a call (`route`: take it or leave it to
Shidurit), claiming a routed call when its audio arrives, and writing the result. Everything here is our DB only — no outside call,
so the PBX gets its answer in milliseconds.

The decision is «off» (= Shidurit, exactly as before the assistant) whenever anything is not right: the module or the switch is off,
this time of day is not enabled, a key is missing, too many calls at once, an emergency or a hidden number in mode C without
a way to call back is still taken (the caller can say a number). Only a call the assistant takes gets a row.
"""
import hashlib
import hmac
import json
import secrets as pysecrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import module_enabled
from app.core.security import decrypt_password, encrypt_password
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxCall
from app.models.voice_ai import VoiceAiAudio, VoiceAiCall, VoiceAiPrompt, VoiceAiSettings
from app.services.pbx import calls as pbx_calls
from app.services.voice_ai import config
from app.services.voice_ai.speech import long_provider, missing

CLAIM_SECONDS = 120              # a routed call whose audio did not come within 2 minutes is not taken any more
ACTIVE_WINDOW = timedelta(minutes=20)


@asynccontextmanager
async def redis():
    """A Redis client for one use (closed after it) — the service, the API and Celery each run their own event loop."""
    from app.core.sessions import _client
    r = _client()
    try:
        yield r
    finally:
        await r.aclose()


def now() -> datetime:
    return datetime.now(timezone.utc)


async def get_or_create(db: AsyncSession) -> VoiceAiSettings:
    row = await db.get(VoiceAiSettings, 1)
    if row is None:
        row = VoiceAiSettings(id=1, enabled=False, mode="D", config=config.normalize({}), allowed_ips=list(config.DEFAULT_PBX_IPS))
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def read_secrets(row: Optional[VoiceAiSettings]) -> dict:
    if not row or not row.secrets_enc:
        return {}
    try:
        data = json.loads(decrypt_password(bytes(row.secrets_enc)))
    except Exception:
        return {}
    return {k: v for k, v in data.items() if k in config.SECRETS and isinstance(v, str) and v}


def write_secret(row: VoiceAiSettings, name: str, value: Optional[str]) -> None:
    data = read_secrets(row)
    if value:
        data[name] = value.strip()
    else:
        data.pop(name, None)
    row.secrets_enc = encrypt_password(json.dumps(data)) if data else None


def new_token(row: VoiceAiSettings) -> str:
    """A new token for the dialplan; only its hash stays here — the value is shown once."""
    token = pysecrets.token_urlsafe(24)
    row.token_hash = hashlib.sha256(token.encode()).hexdigest()
    row.token_hint = token[-4:]
    row.token_set_at = now()
    return token


def token_ok(row: Optional[VoiceAiSettings], token: Optional[str]) -> bool:
    if not row or not row.token_hash or not token:
        return False
    return hmac.compare_digest(row.token_hash, hashlib.sha256(token.encode()).hexdigest())


def readiness(row: Optional[VoiceAiSettings], cfg: Optional[dict] = None, credit_state: Optional[dict] = None) -> list[dict]:
    """What the assistant needs before it may take calls: [{key, label, ok}]. `credit_state` (credit.read): «empty» adds a missing item."""
    cfg = cfg or config.normalize(row.config if row else None)
    sec = read_secrets(row)
    vapi_live = cfg.get("engine") == "vapi" and bool(row) and row.mode == "C"
    if vapi_live:
        # Vapi runs the dialog AND fills the ticket fields (its structured output, billed by Vapi) — our Claude key / credit is not needed
        # (owner 2026-11-15: no credit at Anthropic must not stop Vapi). Without Vapi's fields the call waits for a person.
        out = [{"key": "vapi", "label": "מפתח Vapi (השיחה החיה ושדות הקריאה — דרך Vapi)", "ok": bool(sec.get("vapi"))}]
    else:
        out = [{"key": "anthropic", "label": "מפתח Claude (Anthropic)", "ok": bool(sec.get("anthropic"))}]
        if sec.get("anthropic") and credit_state and credit_state.get("state") == "empty":
            out.append({"key": "credit", "label": "קרדיט בחשבון Anthropic — נגמר (לטעון ב-console.anthropic.com, ואז «בדיקה»)", "ok": False})
    for key, kind, prov, what in () if vapi_live else (("stt", "stt", cfg["stt"]["provider"], "תמלול"), ("stt_long", "stt", long_provider(cfg), "תמלול הקלטות"),
                                                      ("tts", "tts", cfg["tts"]["provider"], "הקראה")):
        if key == "stt_long" and prov == cfg["stt"]["provider"]:
            continue
        spec = (config.STT_PROVIDERS if kind == "stt" else config.TTS_PROVIDERS)[prov]
        need = missing(kind, cfg, sec, prov)
        if spec.get("local"):
            out.append({"key": key, "label": f"{what}: {spec['label']}" + (f" — {need}" if need else ""), "ok": need is None})
        else:
            out.append({"key": key, "label": f"מפתח {what} ({spec['label']})", "ok": need is None})
    return out + [
        {"key": "token", "label": "טוקן למרכזייה (נמסר לסוכן המרכזייה)", "ok": bool(row and row.token_hash)},
        {"key": "ips", "label": "כתובת המרכזייה", "ok": bool(row and config.normalize_ips(row.allowed_ips))},
    ]


async def prompts(db: AsyncSession, cfg: dict) -> dict:
    """{text: 8 kHz PCM} of the owner's recordings whose text is still the current one (speech.PromptTts)."""
    out = {}
    for p in (await db.execute(select(VoiceAiPrompt))).scalars():
        cur = cfg["texts"].get(p.key)
        if cur and cur.strip() == (p.text or "").strip():
            out[cur.strip()] = bytes(p.pcm)
    return out


async def module_on(db: AsyncSession) -> bool:
    from app.dependencies import get_module_settings
    return module_enabled(await get_module_settings(db), "voice_ai")


async def active_count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(VoiceAiCall).where(
        VoiceAiCall.status.in_(("routed", "active")), VoiceAiCall.source == "pbx", VoiceAiCall.started_at >= now() - ACTIVE_WINDOW))).scalar() or 0


async def known_of(db: AsyncSession, caller: Optional[str]) -> tuple[dict, dict]:
    """(the match of the number, what the greeting may say: name / company / email). A «many» match gives only a shared company."""
    m = await pbx_calls.match(db, caller)
    known: dict = {}
    if m.get("company_id"):
        c = await db.get(Company, m["company_id"])
        if c:
            known["company"] = c.name
    if m.get("match") == "one" and m.get("employee_id"):
        e = await db.get(Employee, m["employee_id"])
        if e:
            known["name"] = e.full_name
            if e.email:
                known["email"] = e.email
    return m, known


MAX_NAMES = 60


async def names_of(db: AsyncSession, company_id) -> list[str]:
    """The names of the company's people (the number's company) — only a hint for the dialog model to spell a misheard name right
    (owner's test calls 2026-11-18: our own speech recognition got the name wrong); never stored with the call."""
    if not company_id:
        return []
    q = select(Employee.full_name).where(Employee.company_id == company_id, Employee.terminated_date.is_(None))
    if hasattr(Employee, "hidden_at"):
        q = q.where(Employee.hidden_at.is_(None))
    rows = (await db.execute(q.order_by(Employee.full_name).limit(MAX_NAMES))).scalars().all()
    return [n.strip() for n in rows if n and n.strip()]


async def route(db: AsyncSession, caller: Optional[str], linkedid: Optional[str], context: Optional[str]) -> str:
    """The answer to the dialplan: a new call id (the assistant takes the call) or «off» (Shidurit, as before)."""
    row = await db.get(VoiceAiSettings, 1)
    if row is None or not row.enabled or not await module_on(db):
        return "off"
    cfg = config.normalize(row.config)
    ctx = context if context in config.CONTEXTS else "day"
    if not cfg["contexts"][ctx]:
        return "off"
    from app.services.voice_ai import credit
    if not all(r["ok"] for r in readiness(row, cfg, await credit.read()) if r["key"] in ("anthropic", "credit", "vapi", "stt", "stt_long", "tts")):
        return "off"                                              # no credit on the Anthropic account → Shidurit, as before
    if pbx_calls.is_emergency(caller):
        return "off"
    if await active_count(db) >= cfg["max_calls"]:
        return "off"
    m, known = await known_of(db, caller)
    call = VoiceAiCall(call_uuid=str(uuid.uuid4()), linkedid=(linkedid or "")[:64] or None, source="pbx", caller=(caller or "")[:40] or None,
                       number_key=pbx_calls.number_key(caller), context=ctx, mode=row.mode if row.mode in config.MODES else "D", status="routed",
                       company_id=m.get("company_id"), employee_id=m.get("employee_id"), match=m.get("match") or "none", known=known,
                       ticket_status="pending")
    db.add(call)
    await db.commit()
    return call.call_uuid


async def result(db: AsyncSession, call_uuid: str) -> str:
    """After the audio part: «done» → the dialplan hangs up; anything else (fallback, error, a call never connected) → Shidurit."""
    try:
        uuid.UUID(call_uuid)
    except (ValueError, TypeError):
        return "fallback"
    call = (await db.execute(select(VoiceAiCall).where(VoiceAiCall.call_uuid == call_uuid))).scalars().first()
    return "done" if call is not None and call.status == "done" else "fallback"


async def claim(db: AsyncSession, call_uuid: str) -> Optional[VoiceAiCall]:
    """The audio of a routed call arrived: the call becomes «active» (once; only within CLAIM_SECONDS of the decision)."""
    res = await db.execute(update(VoiceAiCall).where(
        VoiceAiCall.call_uuid == call_uuid, VoiceAiCall.status == "routed", VoiceAiCall.started_at >= now() - timedelta(seconds=CLAIM_SECONDS)
    ).values(status="active", answered_at=now()).returning(VoiceAiCall.id))
    cid = res.scalar()
    await db.commit()
    return await db.get(VoiceAiCall, cid) if cid else None


async def finish(db: AsyncSession, call: VoiceAiCall, outcome: str, res: dict, store_audio: bool) -> None:
    """Writes what the session collected; a «done» call waits for the ticket (actions.finalize, Celery)."""
    call = await db.get(VoiceAiCall, call.id)
    call.status = "done" if outcome == "done" else "fallback"
    call.ended_at = now()
    if call.answered_at:
        call.duration_s = max(int((call.ended_at - call.answered_at).total_seconds()), 0)
    call.transcript = res["transcript"][:400]
    call.events = res["events"][:300]
    call.metrics = {**res["metrics"], "end_reason": res["end_reason"], "switched": res["switched"], "hung_up": res["hung_up"]}
    call.fields = res["fields"] or {}
    call.urgent = bool((res["fields"] or {}).get("urgent"))
    call.fallback_reason = (res["fallback_reason"] or None) and res["fallback_reason"][:500]
    if outcome != "done":
        call.ticket_status = "skipped"
    if store_audio and res.get("audio"):
        from app.services.voice_ai import audio
        db.add(VoiceAiAudio(call_id=call.id, wav=audio.to_wav(res["audio"]), seconds=audio.seconds(res["audio"])))
    if call.linkedid and outcome == "done":
        await mark_journal(db, call.linkedid)
    await db.commit()


async def complete(db: AsyncSession, call: VoiceAiCall, res: dict) -> None:
    """A Vapi call already saved as «done» (the line was released first): what Vapi reported afterwards — the transcript, the events,
    the real cost and the ticket fields of its structured output. The audio and the times stay as finish() wrote them."""
    call = await db.get(VoiceAiCall, call.id)
    call.transcript = res["transcript"][:400]
    call.events = res["events"][:300]
    call.metrics = {**(call.metrics or {}), **res["metrics"], "end_reason": res["end_reason"], "hung_up": res["hung_up"]}
    call.fields = res["fields"] or {}
    call.urgent = bool((res["fields"] or {}).get("urgent"))
    await db.commit()


async def mark_journal(db: AsyncSession, linkedid: str) -> None:
    """The PBX journal: a call the assistant handled is not a missed call (calls.missed_cond), whichever came first — this or the AMI Hangup."""
    await db.execute(update(PbxCall).where(PbxCall.linkedid == linkedid[:64], func.coalesce(PbxCall.disposition, "missed").in_(("missed", "busy")))
                     .values(disposition="ai"))


async def ai_handled(db: AsyncSession, linkedid: str) -> bool:
    return (await db.execute(select(func.count()).select_from(VoiceAiCall).where(
        VoiceAiCall.linkedid == linkedid[:64], VoiceAiCall.status.in_(("active", "done"))))).scalar() > 0


async def close_stale(db: AsyncSession) -> int:
    """Routed calls whose audio never came and active calls whose service died: closed, they never get a ticket by themselves."""
    rows = (await db.execute(select(VoiceAiCall).where(
        ((VoiceAiCall.status == "routed") & (VoiceAiCall.started_at < now() - timedelta(seconds=CLAIM_SECONDS * 2)))
        | ((VoiceAiCall.status == "active") & (VoiceAiCall.started_at < now() - timedelta(hours=1)))))).scalars().all()
    for c in rows:
        c.status = "abandoned" if c.status == "routed" else "error"
        c.ticket_status = "skipped" if c.ticket_status == "pending" else c.ticket_status
        c.ended_at = c.ended_at or now()
    return len(rows)
