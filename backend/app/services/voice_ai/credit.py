"""
«עוזר קולי» — is there money on the Anthropic account, and what the assistant spends (owner 2026-11-15, docs/asterisc/VOICE_AI.md §«Баланс и расходы»).

Anthropic gives no balance through the API (neither the API key nor the Admin API — only console.anthropic.com → Billing shows it). What the
portal can know:

  state   «ok» / «empty» / «unknown» in Redis `voice_ai:credit`: every Claude answer marks «ok», an answer «Your credit balance is too low»
          marks «empty» (brain._seen); voice_ai_tick checks with a tiny request (`check`) — every 30 minutes while «empty», else when
          nothing confirmed the credit for 3 hours. While «empty» the PBX gets «off» (calls go to Shidurit as before) — except while Vapi runs the live dialog (`stops_calls`), the readiness shows it,
          the bell shows it and ONE e-mail goes to the alert addresses per outage (`alert`).
  spend   tokens of every Claude request, by source (call / sim / check) and model, in Redis hashes per day and per month
          (`voice_ai:spend:YYYY-MM-DD`, `voice_ai:spend:YYYY-MM`) → an estimate in USD by Anthropic's list prices (`PRICES`). An estimate:
          only this portal's requests; the account may be used by other programs too.
"""
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

log = logging.getLogger(__name__)

KEY = "voice_ai:credit"
SPEND = "voice_ai:spend:"
# USD per million tokens (input, output) — Anthropic's list prices of 2026-11 (Haiku: prompts up to 100K tokens; ours are far below)
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
SOURCES = ("call", "sim", "check", "svc")       # svc: «קריאות שירות» — Claude for a ticket (services/service_calls/assist.py)
RECHECK_EMPTY = timedelta(minutes=30)
RECHECK_OK = timedelta(hours=3)
_last: dict = {"state": None, "at": 0.0}           # this process: «ok» is written at most every 10 minutes


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def read() -> dict:
    """{state, at (last confirmation), checked_at (last own check), since (empty since), alerted_at, message} — never raises."""
    from app.services.voice_ai import store
    try:
        async with store.redis() as r:
            raw = await r.get(KEY)
        st = json.loads(raw) if raw else {}
    except Exception:
        st = {}
    return {"state": st.get("state") or "unknown", "at": st.get("at"), "checked_at": st.get("checked_at"), "since": st.get("since"),
            "alerted_at": st.get("alerted_at"), "message": st.get("message")}


async def _write(**kw) -> dict:
    from app.services.voice_ai import store
    async with store.redis() as r:
        raw = await r.get(KEY)
        st = json.loads(raw) if raw else {}
        st.update(kw)
        await r.set(KEY, json.dumps(st, ensure_ascii=False))
    return st


async def mark(ok: bool, message: str = "", checked: bool = False) -> None:
    """A Claude answer: ok → «ok»; the credit error → «empty». Never raises (the call must not fail on this)."""
    state = "ok" if ok else "empty"
    if ok and not checked and _last["state"] == "ok" and time.monotonic() - _last["at"] < 600:
        return
    try:
        cur = await read()
        now = _now().isoformat()
        kw = {"state": state, "at": now if ok else cur.get("at"), "message": message[:300] or None}
        if checked:
            kw["checked_at"] = now
        if state == "empty" and cur["state"] != "empty":
            kw.update(since=now, alerted_at=None)
        if state == "ok":
            kw.update(since=None, alerted_at=None)
        await _write(**kw)
        _last.update(state=state, at=time.monotonic())
    except Exception as e:                                   # Redis down: the state is only shown, never needed
        log.debug("credit mark failed: %s", type(e).__name__)


async def spent(model: str, tokens_in: int, tokens_out: int, source: str = "call") -> None:
    """Add one request's tokens to today's and this month's counters. Never raises."""
    from app.services.voice_ai import store
    src = source if source in SOURCES else "call"
    day = _now().strftime("%Y-%m-%d")
    try:
        async with store.redis() as r:
            for key, ttl in ((SPEND + day, 40 * 86400), (SPEND + day[:7], 400 * 86400)):
                await r.hincrby(key, f"{src}|{model}|in", int(tokens_in or 0))
                await r.hincrby(key, f"{src}|{model}|out", int(tokens_out or 0))
                await r.hincrby(key, f"{src}|{model}|n", 1)
                await r.expire(key, ttl)
    except Exception as e:
        log.debug("spend count failed: %s", type(e).__name__)


def usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = PRICES.get(model, PRICES["claude-opus-5-5"])
    return (tokens_in * p_in + tokens_out * p_out) / 1_000_000


def _sum(h: dict) -> dict:
    """A spend hash → {usd, tokens_in, tokens_out, requests, by_source: {src: usd}, by_model: {model: usd}}."""
    rows: dict = {}
    for field, v in (h or {}).items():
        if isinstance(field, bytes):                         # the shared Redis client returns bytes
            field = field.decode()
        try:
            src, model, what = field.split("|")
        except ValueError:
            continue
        rows.setdefault((src, model), {"in": 0, "out": 0, "n": 0})[what] = int(v)
    out = {"usd": 0.0, "tokens_in": 0, "tokens_out": 0, "requests": 0, "by_source": {}, "by_model": {}}
    for (src, model), t in rows.items():
        cost = usd(model, t["in"], t["out"])
        out["usd"] += cost
        out["tokens_in"] += t["in"]
        out["tokens_out"] += t["out"]
        out["requests"] += t["n"]
        out["by_source"][src] = out["by_source"].get(src, 0.0) + cost
        out["by_model"][model] = out["by_model"].get(model, 0.0) + cost
    out["usd"] = round(out["usd"], 4)
    out["by_source"] = {k: round(v, 4) for k, v in out["by_source"].items()}
    out["by_model"] = {k: round(v, 4) for k, v in out["by_model"].items()}
    return out


async def spend_report(db) -> dict:
    """Today, this month, the last 30 days, and the average of a call this month (calls of the assistant counted in the journal)."""
    from sqlalchemy import func, select
    from app.models.voice_ai import VoiceAiCall
    from app.services.voice_ai import store
    now = _now()
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(30)]
    async with store.redis() as r:
        today = await r.hgetall(SPEND + days[0])
        month = await r.hgetall(SPEND + days[0][:7])
        last30: dict = {}
        for d in days:
            for k, v in (await r.hgetall(SPEND + d)).items():
                last30[k] = int(last30.get(k, 0)) + int(v)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls = (await db.execute(select(func.count()).select_from(VoiceAiCall).where(
        VoiceAiCall.started_at >= start, VoiceAiCall.source == "pbx", VoiceAiCall.status == "done"))).scalar() or 0
    m = _sum(month)
    call_usd = m["by_source"].get("call", 0.0)
    return {"today": _sum(today), "month": m, "last30": _sum(last30), "calls_month": calls,
            "per_call_usd": round(call_usd / calls, 4) if calls else None, "prices": PRICES}


async def check(api_key: str, model: str) -> dict:
    """A tiny request (a few tokens) that answers «is there credit?». Marks the state; returns {state, message}."""
    from app.services.voice_ai import brain
    try:
        await brain.ping(api_key, model, max_tokens=16, source="check")
        return {"state": "ok", "message": ""}
    except brain.BrainError as e:                          # ping marked «empty» itself for the credit error
        if e.kind == "credit":
            await _write(checked_at=_now().isoformat())
            return {"state": "empty", "message": str(e)}
        await _write(checked_at=_now().isoformat())
        return {"state": "error", "message": str(e)}


def due(st: dict) -> bool:
    """Time for the tick's own check: every 30 min while «empty»; else when nothing confirmed the credit for 3 hours."""
    def ago(v) -> Optional[timedelta]:
        try:
            return _now() - datetime.fromisoformat(v) if v else None
        except ValueError:
            return None
    checked = ago(st.get("checked_at"))
    if st["state"] == "empty":
        return checked is None or checked >= RECHECK_EMPTY
    seen = ago(st.get("at"))
    last = min(x for x in (seen, checked, timedelta(days=999)) if x is not None)
    return last >= RECHECK_OK


async def stops_calls(db, cfg: dict) -> bool:
    """Does an empty credit stop the assistant? Not while Vapi runs the live dialog (mode C, engine vapi): Vapi talks and fills the ticket
    fields itself, billed by Vapi (owner 2026-11-15) — then our Claude is only the fallback for a call Vapi gave no fields for, and D / the simulator."""
    from app.models.voice_ai import VoiceAiSettings
    row = await db.get(VoiceAiSettings, 1)
    return not (cfg.get("engine") == "vapi" and row is not None and row.mode == "C")


async def alert(db, cfg: dict, send_mail=None) -> bool:
    """ONE e-mail per outage to the alert addresses (system SMTP). True when sent."""
    st = await read()
    if st["state"] != "empty" or st.get("alerted_at") or not cfg["alerts"]["emails"]:
        return False
    stops = await stops_calls(db, cfg)
    title = "עוזר קולי: נגמר הקרדיט בחשבון Anthropic" + (" — העוזר לא עונה" if stops else "")
    effect = ("עד שיטען קרדיט, השיחות הולכות לשידורית כמו לפני העוזר." if stops else
              "השיחה החיה עוברת דרך Vapi וממשיכה לעבוד (Vapi ממלא גם את שדות הקריאה). Claude של הפורטל נדרש רק לשיחה ש-Vapi לא החזיר לה שדות, "
              "להודעה קולית (מצב D) ולסימולטור.")
    body = ("<div dir='rtl' style='font-family:Arial'><h3>נגמר הקרדיט בחשבון Anthropic (Claude)</h3>"
            f"<p>Anthropic מסרב לבקשות: «Your credit balance is too low». {effect}</p>"
            "<p>מה לעשות: console.anthropic.com ← Plans &amp; Billing — לטעון קרדיט (מומלץ להפעיל Auto reload), "
            "ואז בפורטל: הגדרות «עוזר קולי» ← «קול ובינה מלאכותית» ← «בדיקה» ליד מפתח Claude.</p></div>")
    try:
        if send_mail is not None:
            ok, _err = await send_mail(cfg["alerts"]["emails"], title, body)
        else:
            from app.services.domain_email_service import resolve_any_smtp, send_html
            ok, _err = await send_html(await resolve_any_smtp(db), cfg["alerts"]["emails"], title, body)
    except Exception:
        ok = False
    if ok:
        await _write(alerted_at=_now().isoformat())
    return bool(ok)
