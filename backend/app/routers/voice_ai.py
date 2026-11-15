"""
«עוזר קולי» — the AI that answers instead of Shidurit (docs/asterisc/VOICE_AI.md). The calls themselves are handled by the service
`servicedesk-voice` (services/voice_ai/service.py); this router is the portal's side: settings, the switch, the journal, tests.

GET  /voice-ai/status                     on / off, mode, the service heartbeat, what is missing, today's numbers      voice_ai.calls | voice_ai.settings read
GET  /voice-ai/settings                   the settings (keys: only «set / not set»), the dialplan task for the PBX      voice_ai.settings read
PUT  /voice-ai/settings                   mode, texts, scenario, providers, PBX addresses                                voice_ai.settings write
POST /voice-ai/switch                     on / off at once (off = every call goes to Shidurit, as before)                voice_ai.settings write
PUT  /voice-ai/secrets                    set / clear one API key (never returned, never logged)                         voice_ai.settings write
POST /voice-ai/token                      a new token for the dialplan — shown ONCE                                      voice_ai.settings write
POST /voice-ai/test/tts | /test/stt | /test/llm | /test/vapi   hear a text / transcribe with each provider / ping Claude / the Vapi key  voice_ai.settings write
POST /voice-ai/simulate/start | /simulate | /simulate/extract   a typed dialog with the same scenario (nothing opened)  voice_ai.settings write
GET  /voice-ai/local                      our own speech models: downloaded? libraries? the download job, the engine     voice_ai.settings read
POST /voice-ai/local/download             download packs (Celery, fixed repositories / revisions); DELETE /local/{key}     voice_ai.settings write
GET  /voice-ai/prompts, /prompts/{key}/audio   the owner's recordings of the fixed texts                                 voice_ai.settings read
PUT  /voice-ai/prompts/{key} (WAV upload) | DELETE /voice-ai/prompts/{key}                                               voice_ai.settings write
GET  /voice-ai/costs?calls=&minutes=&mode=   what every option costs a call / a month (list prices; costs.py)               voice_ai.settings read
GET  /voice-ai/spend                      Claude: credit state and the estimated spend (today / month / 30 days / a call)   voice_ai.settings read
GET  /voice-ai/calls, /calls/{id}, /calls/{id}/audio   the journal (personal data)                                voice_ai.calls read
POST /voice-ai/calls/{id}/retry | /ack    open the ticket again / «טופל»                                                 voice_ai.calls write
The test buttons call only the fixed provider addresses of services/voice_ai/speech.py with the STORED keys (core/secret_guard).
"""
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.user import User
from app.models.voice_ai import VoiceAiAudio, VoiceAiCall, VoiceAiPrompt
from app.services.voice_ai import audio, brain, config, costs, credit, local_speech, speech, store
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/voice-ai", tags=["voice-ai"])
set_read = check_permission("voice_ai.settings", "read")
set_write = check_permission("voice_ai.settings", "write")
calls_read = check_permission("voice_ai.calls", "read")
calls_write = check_permission("voice_ai.calls", "write")
any_read = check_any_permission(["voice_ai.calls", "voice_ai.settings"], "read")
MAX_UPLOAD = 10 * 1024 * 1024


def _iso(v):
    return v.isoformat() if v else None


async def _audit(request: Request, user: User, action: str, details: Optional[dict] = None, target: Optional[str] = None):
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="voice_ai", target_id=target, status=200,
                          ip_address=client_ip(request), details=details or {})


async def _heartbeat() -> Optional[dict]:
    try:
        async with store.redis() as r:
            raw = await r.get("voice_ai:hb")
        return json.loads(raw) if raw else None
    except Exception:
        return None


def dialplan(token_hint: Optional[str]) -> str:
    """The dialplan part for the PBX agent (the full task: docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md) — the token itself is never in it.
    Three entries, each with its own «as before» target: day (after group 601, instead of the Misc Destination «Shidurit»), night (instead of the
    «We_are_closed» announcement) and holiday (instead of the holiday message). «off», no answer within 3 s, or a failed call → that target."""
    a, h, p = config.PORTAL_ADDR, config.HTTP_PORT, config.AUDIO_PORT
    return f"""; /etc/asterisk/extensions_custom.conf — «עוזר קולי» (portal: עוזר קולי). FreePBX: Custom Destinations compu-voice-ai,day|night|holiday,1
; VAI_TOKEN — the token from the portal (…{token_hint or '????'}), only on the PBX: /etc/asterisk/globals_custom.conf  VAI_TOKEN=<token>
[compu-voice-ai]
exten => day,1,Set(VAI_CTX=day)
 same => n,Set(VAI_BACK=ext-miscdests,<Shidurit id>,1)
 same => n,Goto(run,1)
exten => night,1,Set(VAI_CTX=night)
 same => n,Set(VAI_BACK=<the current target of the closed branch: app-announcement-<We_are_closed id>,s,1>)
 same => n,Goto(run,1)
exten => holiday,1,Set(VAI_CTX=holiday)
 same => n,Set(VAI_BACK=<the current target of the holiday branch>)
 same => n,Goto(run,1)
exten => run,1,NoOp(voice-ai ${{VAI_CTX}} ${{CALLERID(num)}})
 same => n,Set(CURLOPT(conntimeout)=2)
 same => n,Set(CURLOPT(httptimeout)=3)
 same => n,Set(CURLOPT(httpheader)=X-Voice-Token: ${{VAI_TOKEN}})
 same => n,Set(VAI=${{CURL(http://{a}:{h}/route?cid=${{URIENCODE(${{CALLERID(num)}})}}&lid=${{CHANNEL(linkedid)}}&ctx=${{VAI_CTX}})}})
 same => n,GotoIf($[${{LEN(${{VAI}})}} != 36]?back)
 same => n,Answer()
 same => n,AudioSocket(${{VAI}},{a}:{p})
 same => n,Set(VAR=${{CURL(http://{a}:{h}/result?id=${{VAI}})}})
 same => n,GotoIf($["${{VAR}}" = "done"]?bye)
 same => n(back),Goto(${{VAI_BACK}})
 same => n(bye),Hangup()
"""


async def _mail_out(db: AsyncSession) -> dict:
    """Where «e-mail instead of a ticket» goes when ticket.email_to is empty: the system SMTP and its ticket-notification recipients."""
    from app.services.system_mail import is_server, split_recipients, system_config
    sysc = await system_config(db)
    return {"server": is_server(sysc), "recipients": split_recipients(sysc.recipients if sysc else None)[:10]}


def _settings_out(row, hb, mail: Optional[dict] = None, credit_state: Optional[dict] = None) -> dict:
    cfg = config.normalize(row.config)
    sec = store.read_secrets(row)
    return {"mail": mail or {"server": False, "recipients": []}, "credit": credit_state or {"state": "unknown"},
        "enabled": bool(row.enabled), "mode": row.mode, "config": cfg, "allowed_ips": config.normalize_ips(row.allowed_ips),
        "secrets": {k: bool(sec.get(k)) for k in config.SECRETS}, "token": {"set": bool(row.token_hash), "hint": row.token_hint, "at": _iso(row.token_set_at)},
        "readiness": store.readiness(row, cfg, credit_state), "service": hb, "dialplan": dialplan(row.token_hint),
        "listen": {"address": config.PORTAL_ADDR, "http_port": config.HTTP_PORT, "audio_port": config.AUDIO_PORT},
        "catalog": {"models": config.LLM_MODELS, "efforts": list(config.EFFORTS), "stt": config.STT_PROVIDERS, "tts": config.TTS_PROVIDERS,
                    "vapi": {"models": config.VAPI_MODELS, "model_providers": config.VAPI_MODEL_PROVIDER, "tuning": config.VAPI_TUNING, "transcribers": {k: v["label"] for k, v in config.VAPI_TRANSCRIBERS.items()},
                             "voices": config.VAPI_VOICES},
                    "texts": {k: v["label"] for k, v in config.TEXTS.items()}, "text_modes": config.TEXT_MODES, "steps": config.STEPS, "max_own_steps": config.MAX_OWN_STEPS, "defaults": config.DEFAULTS["texts"], "recordable": config.RECORDABLE,
                    "available": {"stt": {p: speech.missing("stt", cfg, sec, p) is None for p in config.STT_PROVIDERS},
                                  "tts": {p: speech.missing("tts", cfg, sec, p) is None for p in config.TTS_PROVIDERS}}},
        "updated_at": _iso(row.updated_at), "updated_by": row.updated_by,
    }


@router.get("/status")
async def status(db: AsyncSession = Depends(get_db), _u: User = Depends(any_read)):
    row = await store.get_or_create(db)
    since = datetime.now(timezone.utc) - timedelta(days=1)
    q = select(VoiceAiCall.ticket_status, func.count()).where(VoiceAiCall.started_at >= since, VoiceAiCall.source == "pbx").group_by(VoiceAiCall.ticket_status)
    counts = {k: n for k, n in (await db.execute(q)).all()}
    cfg = config.normalize(row.config)
    return {"enabled": bool(row.enabled), "mode": row.mode, "module": await store.module_on(db), "service": await _heartbeat(),
            "readiness": store.readiness(row, cfg, await credit.read()), "dry_run": cfg["ticket"]["dry_run"], "contexts": cfg["contexts"],
            "day": {"calls": sum(counts.values()), "tickets": counts.get("created", 0) + counts.get("merged", 0) + counts.get("emailed", 0), "review": counts.get("review", 0) + counts.get("failed", 0)}}


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(set_read)):
    return _settings_out(await store.get_or_create(db), await _heartbeat(), await _mail_out(db), await credit.read())


class SettingsIn(BaseModel):
    mode: str = Field("D", pattern="^[DC]$")
    config: dict[str, Any] = Field(default_factory=dict)
    allowed_ips: list[str] = Field(default_factory=list, max_length=10)


@router.put("/settings")
async def put_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    row = await store.get_or_create(db)
    ips = config.normalize_ips(body.allowed_ips)
    if body.allowed_ips and len(ips) != len({x.strip() for x in body.allowed_ips if x.strip()}):
        raise HTTPException(422, "כתובת IP לא תקינה")
    before = {"mode": row.mode}
    row.mode, row.config, row.allowed_ips = body.mode, config.normalize(body.config), ips
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await _audit(request, user, "VOICE_AI_SETTINGS", {**before, "after_mode": body.mode, "dry_run": row.config["ticket"]["dry_run"], "ips": ips})
    return _settings_out(row, await _heartbeat(), await _mail_out(db), await credit.read())


class SwitchIn(BaseModel):
    enabled: bool


@router.post("/switch")
async def switch(body: SwitchIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    row = await store.get_or_create(db)
    if body.enabled:
        missing = [r["label"] for r in store.readiness(row) if not r["ok"]]
        if missing:
            raise HTTPException(409, "אי אפשר להפעיל — חסר: " + ", ".join(missing))
    row.enabled = body.enabled
    row.updated_by = user.username
    await db.commit()
    await _audit(request, user, "VOICE_AI_SWITCH", {"enabled": body.enabled, "mode": row.mode})
    return {"enabled": row.enabled}


class SecretIn(BaseModel):
    name: str = Field(..., pattern="^(anthropic|google|openai|azure|elevenlabs|vapi)$")
    value: Optional[str] = Field(None, max_length=400)


@router.put("/secrets")
async def put_secret(body: SecretIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    row = await store.get_or_create(db)
    value = (body.value or "").strip()
    if value and (len(value) < 8 or any(c.isspace() for c in value)):
        raise HTTPException(422, "המפתח לא נראה תקין")
    store.write_secret(row, body.name, value or None)
    row.updated_by = user.username
    await db.commit()
    await _audit(request, user, "VOICE_AI_SECRET", {"name": body.name, "set": bool(value)})              # never the value
    return {"secrets": {k: bool(store.read_secrets(row).get(k)) for k in config.SECRETS}, "readiness": store.readiness(row)}


@router.post("/token")
async def rotate_token(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    row = await store.get_or_create(db)
    token = store.new_token(row)
    row.updated_by = user.username
    await db.commit()
    await _audit(request, user, "VOICE_AI_TOKEN", {"hint": row.token_hint})
    return Response(content=json.dumps({"token": token, "hint": row.token_hint}), media_type="application/json", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- tests of the voice

async def _cfg_secrets(db):
    row = await store.get_or_create(db)
    return row, config.normalize(row.config), store.read_secrets(row)


class TtsIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)


@router.post("/test/tts")
async def test_tts(body: TtsIn, db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    _row, cfg, sec = await _cfg_secrets(db)
    try:
        t0 = time.monotonic()
        pcm = await speech.make_tts(cfg, sec).synthesize(body.text)
        ms = int((time.monotonic() - t0) * 1000)
    except speech.SpeechError as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        raise HTTPException(502, f"ההקראה נכשלה: {type(e).__name__}")
    return Response(content=audio.to_wav(pcm), media_type="audio/wav", headers={"Cache-Control": "no-store", "X-Synth-Ms": str(ms)})


@router.post("/test/stt")
async def test_stt(file: UploadFile = File(...), providers: str = Form(""), db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    """Stage 0 of the plan: the same recording through every provider that has a key — the text and the time of each."""
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "הקובץ גדול מ-10MB")
    try:
        pcm = audio.to_8k(data)
    except ValueError:
        raise HTTPException(422, "צריך קובץ WAV (‏16 ביט)")
    if audio.seconds(pcm) > 120:
        raise HTTPException(422, "עד 2 דקות הקלטה")
    _row, cfg, sec = await _cfg_secrets(db)
    wanted = [p for p in (providers.split(",") if providers else config.STT_PROVIDERS) if p in config.STT_PROVIDERS]
    out = []
    for p in wanted:
        need = speech.missing("stt", cfg, sec, p)
        if need:
            out.append({"provider": p, "label": config.STT_PROVIDERS[p]["label"], "ok": False,
                        "error": need if config.STT_PROVIDERS[p].get("local") else "אין מפתח"})
            continue
        try:
            t0 = time.monotonic()
            text = await speech.make_stt(cfg, sec, p).transcribe(pcm, long=True)
            out.append({"provider": p, "label": config.STT_PROVIDERS[p]["label"], "ok": True, "text": text, "ms": int((time.monotonic() - t0) * 1000)})
        except speech.SpeechError as e:
            out.append({"provider": p, "label": config.STT_PROVIDERS[p]["label"], "ok": False, "error": str(e)})
        except Exception as e:
            out.append({"provider": p, "label": config.STT_PROVIDERS[p]["label"], "ok": False, "error": type(e).__name__})
    return {"seconds": round(audio.seconds(pcm), 1), "results": out}


@router.post("/test/llm")
async def test_llm(db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    _row, cfg, sec = await _cfg_secrets(db)
    try:
        return await brain.ping(sec.get("anthropic", ""), cfg["llm"]["model_live"])      # also marks the credit (credit.mark)
    except brain.BrainError as e:
        raise HTTPException(502, str(e))


@router.post("/test/vapi")
async def test_vapi(db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    """The Vapi key works (a read of the call list — nothing is created, nothing is charged)."""
    from app.services.voice_ai import vapi
    _row, _cfg, sec = await _cfg_secrets(db)
    try:
        return await vapi.ping(sec.get("vapi", ""))
    except vapi.VapiError as e:
        raise HTTPException(502, str(e))


@router.get("/costs")
async def costs_report(calls: Optional[int] = None, minutes: Optional[float] = None, mode: Optional[str] = None,
                       db: AsyncSession = Depends(get_db), _u: User = Depends(set_read)):
    """Each option a call and a month. Defaults: the calls that went to Shidurit / the assistant in the last 30 days (the PBX journal)."""
    from app.models.pbx import PbxCall
    row = await store.get_or_create(db)
    cfg = config.normalize(row.config)
    m = mode if mode in config.MODES else row.mode
    since = datetime.now(timezone.utc) - timedelta(days=30)
    seen = (await db.execute(select(func.count()).select_from(PbxCall).where(PbxCall.started_at >= since,
                                                                            PbxCall.disposition.in_(("shidurit", "ai"))))).scalar() or 0
    n = calls if calls is not None and 0 <= calls <= 100_000 else (seen or 100)          # no history yet: an example of 100 calls
    mins = minutes if minutes is not None and 0.2 <= minutes <= 30 else (2.5 if m == "C" else 1.0)
    measured = None
    try:
        measured = (await credit.spend_report(db)).get("per_call_usd")
    except Exception:
        pass
    vapi_costs = [float((c or {}).get("vapi_cost")) for c in (await db.execute(select(VoiceAiCall.metrics).where(
        VoiceAiCall.started_at >= since, VoiceAiCall.source == "pbx"))).scalars() if isinstance((c or {}).get("vapi_cost"), (int, float))]
    vapi_avg = round(sum(vapi_costs) / len(vapi_costs), 4) if vapi_costs else None      # what Vapi really charged a call (GET /call)
    return {**costs.report(cfg, n, mins, m, measured, vapi_avg), "seen_30_days": seen, "vapi_calls_30_days": len(vapi_costs)}


@router.get("/spend")
async def spend(db: AsyncSession = Depends(get_db), _u: User = Depends(set_read)):
    """Is there credit (Anthropic gives no balance through the API) and what the assistant spent — an estimate by list prices."""
    return {"credit": await credit.read(), **await credit.spend_report(db)}


# ---------------------------------------------------------------- our own speech models

MODELS_KEY = "voice_ai:models"


async def _models_job() -> Optional[dict]:
    try:
        async with store.redis() as r:
            raw = await r.get(MODELS_KEY)
        return json.loads(raw) if raw else None
    except Exception:
        return None


@router.get("/local")
async def local_status(_u: User = Depends(set_read)):
    hb = await _heartbeat()
    return {**local_speech.status(), "job": await _models_job(), "engine": (hb or {}).get("local"), "service": bool(hb),
            "needs": local_speech.NEEDS}


class DownloadIn(BaseModel):
    keys: list[str] = Field(..., min_length=1, max_length=4)


@router.post("/local/download")
async def local_download(body: DownloadIn, request: Request, user: User = Depends(set_write)):
    keys = [k for k in dict.fromkeys(body.keys) if k in local_speech.PACKS]
    if not keys:
        raise HTTPException(422, "מודל לא מוכר")
    job = await _models_job()
    if job and job.get("state") == "running":
        raise HTTPException(409, "הורדה כבר רצה")
    need_mb = sum(local_speech.PACKS[k]["mb"] for k in keys)
    free = local_speech.status()["disk_free_mb"]
    if free is not None and free < need_mb + 2000:
        raise HTTPException(409, f"אין מספיק מקום בדיסק: צריך כ-{need_mb + 2000} MB, פנוי {free} MB")
    async with store.redis() as r:
        await r.set(MODELS_KEY, json.dumps({"state": "running", "keys": keys, "done": [], "at": datetime.now(timezone.utc).isoformat()}), ex=6 * 3600)
    from app.tasks.voice_ai_tasks import voice_ai_models_download
    voice_ai_models_download.delay(keys)
    await _audit(request, user, "VOICE_AI_MODELS_DOWNLOAD", {"keys": keys})
    return {"queued": keys}


@router.delete("/local/{key}")
async def local_remove(key: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    if key not in local_speech.PACKS:
        raise HTTPException(404, "מודל לא מוכר")
    row = await store.get_or_create(db)
    cfg = config.normalize(row.config)
    used = {"zipformer": cfg["stt"]["provider"] == "local" or speech.long_provider(cfg) == "local",
            "whisper": speech.long_provider(cfg) == "local_whisper",
            "noa": cfg["tts"]["provider"] == "local", "renikud": cfg["tts"]["provider"] == "local"}
    if used.get(key):
        raise HTTPException(409, "המודל בשימוש בהגדרות — בחרו קודם ספק אחר")
    local_speech.remove(key)
    await _audit(request, user, "VOICE_AI_MODELS_REMOVE", {"key": key})
    return {"removed": key}


# ---------------------------------------------------------------- the owner's recordings of the fixed texts

MAX_PROMPT_S = 30


def _prompt_out(p: Optional[VoiceAiPrompt], key: str, cfg: dict) -> dict:
    cur = cfg["texts"].get(key, "")
    return {"key": key, "label": config.TEXTS[key]["label"], "text": cur, "recorded": bool(p),
            "matches": bool(p) and (p.text or "").strip() == cur.strip(), "recorded_text": p.text if p else None,
            "seconds": round(p.seconds, 1) if p else None, "updated_at": _iso(p.updated_at) if p else None, "updated_by": p.updated_by if p else None}


@router.get("/prompts")
async def list_prompts(db: AsyncSession = Depends(get_db), _u: User = Depends(set_read)):
    row = await store.get_or_create(db)
    cfg = config.normalize(row.config)
    have = {p.key: p for p in (await db.execute(select(VoiceAiPrompt))).scalars()}
    return {"items": [_prompt_out(have.get(k), k, cfg) for k in config.RECORDABLE]}


@router.put("/prompts/{key}")
async def put_prompt(key: str, request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    if key not in config.RECORDABLE:
        raise HTTPException(404, "אי אפשר להקליט את הטקסט הזה")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "הקובץ גדול מ-10MB")
    try:
        pcm = audio.to_8k(data)
    except ValueError:
        raise HTTPException(422, "צריך קובץ WAV (‏16 ביט)")
    if not any(audio.rms(f) >= 300 for f in audio.frames(pcm)):
        raise HTTPException(422, "לא נשמע קול בהקלטה")
    pcm = audio.level(audio.trim(pcm))
    secs = audio.seconds(pcm)
    if secs < 0.5:
        raise HTTPException(422, "ההקלטה ריקה או קצרה מדי")
    if secs > MAX_PROMPT_S:
        raise HTTPException(422, f"עד {MAX_PROMPT_S} שניות להקלטה")
    row = await store.get_or_create(db)
    cfg = config.normalize(row.config)
    p = await db.get(VoiceAiPrompt, key)
    if p is None:
        p = VoiceAiPrompt(key=key)
        db.add(p)
    p.text, p.pcm, p.seconds, p.updated_by = cfg["texts"][key], pcm, secs, user.username
    await db.commit()
    await db.refresh(p)
    await _audit(request, user, "VOICE_AI_PROMPT", {"key": key, "seconds": round(secs, 1)})
    return _prompt_out(p, key, cfg)


@router.delete("/prompts/{key}")
async def delete_prompt(key: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(set_write)):
    p = await db.get(VoiceAiPrompt, key)
    if p is None:
        raise HTTPException(404, "אין הקלטה")
    await db.delete(p)
    await db.commit()
    await _audit(request, user, "VOICE_AI_PROMPT", {"key": key, "removed": True})
    return {"removed": key}


@router.get("/prompts/{key}/audio")
async def prompt_audio(key: str, db: AsyncSession = Depends(get_db), _u: User = Depends(set_read)):
    p = await db.get(VoiceAiPrompt, key)
    if p is None:
        raise HTTPException(404, "אין הקלטה")
    return Response(content=audio.to_wav(bytes(p.pcm)), media_type="audio/wav", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- simulator (typed, nothing is opened)

class SimStartIn(BaseModel):
    mode: str = Field("C", pattern="^[DC]$")
    name: str = Field("", max_length=80)
    company: str = Field("", max_length=120)


@router.post("/simulate/start")
async def sim_start(body: SimStartIn, db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    _row, cfg, _sec = await _cfg_secrets(db)
    known = {k: v for k, v in (("name", body.name.strip()), ("company", body.company.strip())) if v}
    return {"greeting": config.greeting(cfg, known, body.mode)}


class SimIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    history: list[dict[str, Any]] = Field(default_factory=list, max_length=80)
    name: str = Field("", max_length=80)
    company: str = Field("", max_length=120)
    caller: str = Field("0501234567", max_length=20)


@router.post("/simulate")
async def simulate(body: SimIn, db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    if len(json.dumps(body.history)) > 400_000:
        raise HTTPException(413, "השיחה ארוכה מדי — התחילו מחדש")
    _row, cfg, sec = await _cfg_secrets(db)
    known = {k: v for k, v in (("name", body.name.strip()), ("company", body.company.strip())) if v}
    said = config.greeting(cfg, known, "C")
    try:
        dlg = brain.Dialog(sec.get("anthropic", ""), cfg["llm"]["model_live"], cfg["llm"]["effort_live"], config.system_prompt(cfg, known, body.caller, said))
    except brain.BrainError as e:
        raise HTTPException(502, str(e))
    dlg.messages = list(body.history)
    dlg.source = "sim"
    replies, tickets = [], []

    async def on_sentence(s: str):
        replies.append(s)

    async def on_tool(name: str, args: dict) -> str:
        tickets.append(args)
        return "הקריאה נרשמה ותיפתח במערכת מיד אחרי השיחה; טכנאי יחזור ללקוח בהקדם."

    t0 = time.monotonic()
    try:
        res = await dlg.turn(body.text, on_sentence, on_tool)
    except brain.BrainError as e:
        raise HTTPException(502, str(e))
    return {"replies": replies, "tools": [{"name": n, "input": a} for n, a in res["tools"]], "end": res["end"], "history": dlg.messages,
            "ms": int((time.monotonic() - t0) * 1000), "usage": dlg.usage}


class ExtractIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)
    caller: str = Field("0501234567", max_length=20)


@router.post("/simulate/extract")
async def sim_extract(body: ExtractIn, db: AsyncSession = Depends(get_db), _u: User = Depends(set_write)):
    _row, cfg, sec = await _cfg_secrets(db)
    try:
        t0 = time.monotonic()
        fields = await brain.extract(sec.get("anthropic", ""), cfg["llm"]["model_extract"], body.text, body.caller, {}, source="sim")
    except brain.BrainError as e:
        raise HTTPException(502, str(e))
    return {"fields": fields, "ms": int((time.monotonic() - t0) * 1000)}


# ---------------------------------------------------------------- the journal

def _row(c: VoiceAiCall, company: Optional[str] = None) -> dict:
    f = c.fields or {}
    return {"id": str(c.id), "source": c.source, "caller": c.caller, "context": c.context, "mode": c.mode, "status": c.status,
            "started_at": _iso(c.started_at), "duration_s": c.duration_s, "company_id": str(c.company_id) if c.company_id else None,
            "company_name": company, "known": c.known or {}, "name": f.get("caller_name") or (c.known or {}).get("name"),
            "subject": f.get("subject"), "urgent": c.urgent, "ticket_status": c.ticket_status, "ticket_no": c.ticket_no,
            "ack_at": _iso(c.ack_at), "end_reason": (c.metrics or {}).get("end_reason")}


@router.get("/calls")
async def list_calls(q: str = "", status: str = "", ticket: str = "", urgent: bool = False, days: int = 30, limit: int = 100, offset: int = 0,
                     db: AsyncSession = Depends(get_db), _u: User = Depends(calls_read)):
    from app.models.company import Company
    days, limit, offset = max(1, min(days, 400)), max(1, min(limit, 500)), max(0, offset)
    cond = [VoiceAiCall.started_at >= datetime.now(timezone.utc) - timedelta(days=days)]
    if status:
        cond.append(VoiceAiCall.status == status)
    if ticket == "attention":
        cond.append(VoiceAiCall.ticket_status.in_(("review", "failed")))
    elif ticket:
        cond.append(VoiceAiCall.ticket_status == ticket)
    if urgent:
        cond.append(VoiceAiCall.urgent.is_(True))
    if q.strip():
        like = f"%{q.strip()}%"
        cond.append(or_(VoiceAiCall.caller.ilike(like), VoiceAiCall.ticket_no.ilike(like), VoiceAiCall.summary.ilike(like),
                        VoiceAiCall.fields["caller_name"].astext.ilike(like), VoiceAiCall.fields["company"].astext.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(VoiceAiCall).where(*cond))).scalar() or 0
    rows = (await db.execute(select(VoiceAiCall, Company.name).outerjoin(Company, Company.id == VoiceAiCall.company_id).where(*cond)
                             .order_by(VoiceAiCall.started_at.desc()).limit(limit).offset(offset))).all()
    return {"total": total, "items": [_row(c, n) for c, n in rows]}


async def _get_call(db, call_id: str) -> VoiceAiCall:
    try:
        cid = uuid.UUID(call_id)
    except ValueError:
        raise HTTPException(404, "השיחה לא נמצאה")
    c = await db.get(VoiceAiCall, cid)
    if c is None:
        raise HTTPException(404, "השיחה לא נמצאה")
    return c


@router.get("/calls/{call_id}")
async def get_call(call_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(calls_read)):
    from app.models.company import Company
    c = await _get_call(db, call_id)
    company = await db.get(Company, c.company_id) if c.company_id else None
    rec = (await db.execute(select(VoiceAiAudio.seconds).where(VoiceAiAudio.call_id == c.id))).scalar()
    can_company = user_can(user, "portfolio.employees", "read") or user_can(user, "companies", "read")
    return {**_row(c, company.name if company and can_company else None), "linkedid": c.linkedid, "transcript": c.transcript or [], "events": c.events or [],
            "metrics": c.metrics or {}, "fields": c.fields or {}, "contact": c.contact or {}, "summary": c.summary, "ticket_error": c.ticket_error,
            "ticket_attempts": c.ticket_attempts, "confirm_status": c.confirm_status, "fallback_reason": c.fallback_reason, "answered_at": _iso(c.answered_at),
            "ended_at": _iso(c.ended_at), "ack_by": c.ack_by, "audio_seconds": rec, "match": c.match,
            "can_company": bool(company and can_company)}


@router.get("/calls/{call_id}/audio")
async def call_audio(call_id: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_read)):
    c = await _get_call(db, call_id)
    rec = await db.get(VoiceAiAudio, c.id)
    if rec is None:
        raise HTTPException(404, "אין הקלטה לשיחה הזאת")
    await _audit(request, user, "VOICE_AI_AUDIO", target=str(c.id))
    return Response(content=bytes(rec.wav), media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/calls/{call_id}/retry")
async def retry(call_id: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_write)):
    c = await _get_call(db, call_id)
    if c.status != "done" or c.ticket_status not in ("failed", "review", "dry_run", "skipped"):
        raise HTTPException(409, "אין מה לנסות שוב בשיחה הזאת")
    if (c.fields or {}).get("from") == "extract":
        c.fields = {}                                         # read the call again (maybe with other settings); a dialog's open_ticket stays
    c.ticket_status, c.ticket_attempts, c.ticket_error = "pending", 0, None
    await db.commit()
    from app.tasks.voice_ai_tasks import voice_ai_finalize
    voice_ai_finalize.delay(str(c.id))
    await _audit(request, user, "VOICE_AI_RETRY", target=str(c.id))
    return {"ticket_status": "pending"}


@router.post("/calls/{call_id}/ack")
async def ack(call_id: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(calls_write)):
    c = await _get_call(db, call_id)
    c.ack_at, c.ack_by = datetime.now(timezone.utc), user.username
    await db.commit()
    await _audit(request, user, "VOICE_AI_ACK", target=str(c.id))
    return {"ack_at": _iso(c.ack_at), "ack_by": c.ack_by}
