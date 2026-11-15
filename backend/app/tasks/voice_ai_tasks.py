"""«עוזר קולי» (docs/asterisc/VOICE_AI.md) — the work after a call, in Celery:
- voice_ai_finalize(call_id): the ticket of one call (services/voice_ai/actions.finalize) under the Redis lock `vai:fin:<id>` — queued by the voice
  service when a call ends, and by «ניסיון חוזר» on the page.
- voice_ai_tick (beat, 5 min): calls still «pending» after 3 minutes (the queueing was lost) and «failed» ones (up to 3 attempts, 10 minutes apart);
  the Anthropic credit check (services/voice_ai/credit.py: every 30 min while empty, else after 3 h without an answer) and its one e-mail
  are finalized again; routed calls whose audio never came / active calls of a dead service are closed; recordings older than `retention_days` and
  calls older than 12 months (personal data, like the PBX journal) are removed.
- voice_ai_models_download(keys): our own speech models (services/voice_ai/local_speech.PACKS — fixed repositories and revisions) into the
  model folder, one job at a time (Redis `voice_ai:models`, also the progress the settings page shows); queued only by the settings button.
The module switch is checked first: a switched-off module does nothing."""
import logging
from datetime import datetime, timedelta, timezone

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
RETENTION_MONTHS = 12


async def _module_on(db) -> bool:
    from app.services.voice_ai import store
    return await store.module_on(db)


async def _finalize(call_id: str) -> str:
    import uuid
    from app.db.session import AsyncSessionLocal
    from app.services.voice_ai import actions, store
    key = f"vai:fin:{call_id}"
    async with store.redis() as r:
        if not await r.set(key, "1", nx=True, ex=600):
            return "locked"
        try:
            async with AsyncSessionLocal() as db:
                if not await _module_on(db):
                    return "module off"
                return await actions.finalize(db, uuid.UUID(call_id))
        finally:
            await r.delete(key)


@celery_app.task(name="voice_ai_finalize")
def voice_ai_finalize(call_id: str):
    return run_async(_finalize(call_id))


async def _tick() -> dict:
    from sqlalchemy import delete, select
    from app.db.session import AsyncSessionLocal
    from app.models.voice_ai import VoiceAiAudio, VoiceAiCall
    from app.services.voice_ai import actions, config, store
    now = datetime.now(timezone.utc)
    out = {"retried": 0, "closed": 0, "audio_removed": 0, "calls_removed": 0}
    async with AsyncSessionLocal() as db:
        if not await _module_on(db):
            return {"skipped": "module off"}
        out["closed"] = await store.close_stale(db)
        await db.commit()
        row = await store.get_or_create(db)
        cfg = config.normalize(row.config)
        api_key = store.read_secrets(row).get("anthropic", "")   # read before the commit below expires the row
        ids = (await db.execute(select(VoiceAiCall.id).where(VoiceAiCall.status == "done", (
            ((VoiceAiCall.ticket_status == "pending") & (VoiceAiCall.ended_at < now - timedelta(minutes=3)))
            | ((VoiceAiCall.ticket_status == "failed") & (VoiceAiCall.ticket_attempts < actions.MAX_ATTEMPTS)
               & (VoiceAiCall.ended_at < now - timedelta(minutes=10 * 1)))), VoiceAiCall.started_at >= now - timedelta(days=2)).limit(20))).scalars().all()
        old_audio = select(VoiceAiCall.id).where(VoiceAiCall.started_at < now - timedelta(days=cfg["retention_days"]))
        out["audio_removed"] = (await db.execute(delete(VoiceAiAudio).where(VoiceAiAudio.call_id.in_(old_audio)))).rowcount or 0
        out["calls_removed"] = (await db.execute(delete(VoiceAiCall).where(VoiceAiCall.started_at < now - timedelta(days=30 * RETENTION_MONTHS)))).rowcount or 0
        await db.commit()
    for cid in ids:
        voice_ai_finalize.delay(str(cid))
        out["retried"] += 1
    out["credit"] = await _credit(cfg, api_key)
    return out


async def _credit(cfg: dict, api_key: str, send_mail=None) -> str:
    """Is there credit on the Anthropic account: a tiny request when due (credit.due), then ONE e-mail per outage."""
    from app.db.session import AsyncSessionLocal
    from app.services.voice_ai import credit
    if not api_key:
        return "no key"
    st = await credit.read()
    if credit.due(st):
        st = {**st, **await credit.check(api_key, cfg["llm"]["model_extract"])}
    async with AsyncSessionLocal() as db:
        if await credit.alert(db, cfg, send_mail):
            return "empty, mailed"
    return st["state"]


@celery_app.task(name="voice_ai_tick")
def voice_ai_tick():
    return run_async(_tick())


MODELS_KEY = "voice_ai:models"


def _models_state(r, **kw):
    import json as _json
    cur = r.get(MODELS_KEY)
    st = _json.loads(cur) if cur else {}
    st.update(kw, at=datetime.now(timezone.utc).isoformat())
    r.set(MODELS_KEY, _json.dumps(st, ensure_ascii=False), ex=6 * 3600)


@celery_app.task(name="voice_ai_models_download")
def voice_ai_models_download(keys: list):
    """Synchronous on purpose (huggingface_hub is blocking): the progress goes to Redis after every file."""
    import redis as _redis
    from app.core.config import settings
    from app.services.voice_ai import local_speech
    r = _redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    keys = [k for k in keys or [] if k in local_speech.PACKS]
    if not keys:
        return "nothing"
    _models_state(r, state="running", keys=keys, error=None, done=[])
    done = []
    try:
        def progress(key, i, n):
            _models_state(r, state="running", current=key, file=i, files=n, done=done)
            if i == n:
                done.append(key)
        local_speech.download(keys, progress)
        _models_state(r, state="done", current=None, done=done)
        return "ok"
    except Exception as e:
        log.warning("voice models download failed: %s", type(e).__name__)
        _models_state(r, state="error", error=f"{type(e).__name__}: {str(e)[:200]}", done=done)
        return "error"
