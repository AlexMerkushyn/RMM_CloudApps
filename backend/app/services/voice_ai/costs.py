"""
«עוזר קולי» — what each option costs us (owner 2026-11-15, docs/asterisc/VOICE_AI.md §«Стоимость вариантов»).

List prices checked 2026-11-15 on the providers' official pages (USD, pay-as-you-go, no volume tiers; the free monthly allowances are
listed but NOT subtracted — at our volume they would make the small options free, which is a nice surprise, not a plan). The phone line
itself (the PBX trunk) is the same in every option and is left out.

A call is modelled from a few numbers the owner can change on the page (calls a month, minutes a call, the mode); when the portal has
already measured Claude (credit.spend_report: the real cost of a call this month) that figure is shown next to the estimate.

  C (live dialog), a call of M minutes:  turns T ≈ 3 a minute; the caller speaks ≈ 40 % of the time (only that audio is transcribed);
      the assistant says ≈ 90 characters a turn (the fixed texts are synthesized once and cached — free afterwards);
      Claude gets the instructions (≈ 1,100 tokens with the tools) every turn plus the growing conversation (≈ 250 tokens a turn,
      the reasoning included), and writes ≈ 200 tokens a turn.
  D (voice message): the message ≈ 75 % of the call is transcribed once; no synthesis (all fixed texts); Claude reads it once
      (≈ 1,500 tokens in, ≈ 400 out).
  Vapi (C only): Vapi transcribes BOTH channels of the whole call (the caller and the assistant — docs.vapi.ai «understanding cost»)
      and adds $0.05 a minute; the providers at cost (no markup — vapi.ai/pricing). Claude there: the ids Vapi accepts (Sonnet 5, Haiku 5.5).
"""
from typing import Optional

CHECKED = "2026-11-15"

# speech-to-text: USD a minute of audio
STT = {
    "google": {"usd_min": 0.024, "label": "Google Speech-to-Text (V1, בלי שיתוף נתונים)", "free": "60 דקות בחודש",
               "source": "cloud.google.com/speech-to-text/pricing"},
    "azure": {"usd_min": 1.00 / 60, "label": "Azure Speech — זמן אמת", "free": "5 שעות בחודש", "source": "Azure Retail Prices API (S1 Speech To Text)"},
    "openai:gpt-4o-transcribe": {"usd_min": 0.006, "label": "OpenAI gpt-4o-transcribe", "free": "", "source": "developers.openai.com/api/docs/pricing"},
    "openai:gpt-4o-mini-transcribe": {"usd_min": 0.003, "label": "OpenAI gpt-4o-mini-transcribe", "free": "", "source": "developers.openai.com/api/docs/pricing"},
    "openai:whisper-1": {"usd_min": 0.006, "label": "OpenAI whisper-1", "free": "", "source": "developers.openai.com/api/docs/pricing"},
    "elevenlabs": {"usd_min": 0.20 / 60, "label": "ElevenLabs Scribe", "free": "", "source": "elevenlabs.io/pricing/api"},
    "local": {"usd_min": 0.0, "label": "השרת שלנו — Zipformer", "free": "", "source": "בלי ספק — רק השרת"},
    "local_whisper": {"usd_min": 0.0, "label": "השרת שלנו — Whisper", "free": "", "source": "בלי ספק — רק השרת"},
    "deepgram": {"usd_min": 0.0048, "label": "Deepgram Nova-3 (דרך Vapi)", "free": "", "source": "deepgram.com/pricing"},
    "gladia": {"usd_min": None, "label": "Gladia Solaria (דרך Vapi)", "free": "", "source": "לא נבדק"},
}

# text-to-speech: USD a million characters
TTS = {
    "google:standard": {"usd_m": 4.0, "label": "Google — Standard / WaveNet", "free": "4M תווים בחודש", "source": "cloud.google.com/text-to-speech/pricing"},
    "azure": {"usd_m": 15.0, "label": "Azure Neural (Hila / Avri)", "free": "0.5M תווים בחודש", "source": "Azure Retail Prices API (S1 Neural TTS)"},
    "openai:tts-1": {"usd_m": 15.0, "label": "OpenAI tts-1", "free": "", "source": "developers.openai.com/api/docs/pricing"},
    "openai:gpt-4o-mini-tts": {"usd_m": None, "label": "OpenAI gpt-4o-mini-tts", "free": "",
                               "source": "developers.openai.com/api/docs/pricing — לפי טוקנים ($0.60 / $12 למיליון), אין מחיר לתו"},
    "elevenlabs:eleven_v3": {"usd_m": 80.0, "label": "ElevenLabs Eleven v3", "free": "10K תווים", "source": "elevenlabs.io/pricing/api"},
    "local": {"usd_m": 0.0, "label": "השרת שלנו — Piper «noa»", "free": "", "source": "בלי ספק — רק השרת"},
}

# Claude: USD a million tokens (input, output) — the same table credit.py prices the measured spend with
LLM = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5": (2.0, 10.0),                    # the Sonnet Vapi accepts — the same price as Sonnet 5.5
    # the other models Vapi can run the dialog with (config.VAPI_MODELS; checked 2026-11-15: developers.openai.com/api/docs/pricing,
    # aistudio.google.com/docs/pricing, docs.x.ai/docs/models — standard tier, short prompts)
    "gpt-4.1": (2.0, 8.0),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "grok-4.20-0309-non-reasoning": (1.25, 2.50),
}
LLM_SOURCE = "Anthropic — platform.claude.com pricing"

VAPI_USD_MIN = 0.05
VAPI_STT_CHANNELS = 2.0
VAPI_STT = {"deepgram": "deepgram", "azure": "azure", "11labs": "elevenlabs", "openai": "openai:gpt-4o-transcribe", "gladia": "gladia"}
VAPI_TTS = {"azure": "azure", "11labs": "elevenlabs:eleven_v3", "openai": "openai:gpt-4o-mini-tts"}
VAPI_SOURCE = "vapi.ai/pricing — $0.05 לדקה + הספקים במחיר עלות"

# the call model
TURNS_PER_MIN = 3.0
CALLER_SHARE = 0.4
CHARS_PER_TURN = 90
SYSTEM_TOKENS = 1100
GROWTH_TOKENS = 250
OUT_PER_TURN = 200
D_SPEECH_SHARE = 0.75
D_IN, D_OUT = 1500, 400


def stt_key(provider: str, model: str = "") -> str:
    return f"openai:{model or 'gpt-4o-transcribe'}" if provider == "openai" else provider


def tts_key(provider: str, voice: str = "", model: str = "") -> str:
    if provider == "google":
        return "google:standard"
    if provider == "openai":
        return f"openai:{model or 'gpt-4o-mini-tts'}"
    if provider == "elevenlabs":
        return "elevenlabs:eleven_v3"
    return provider


def llm_usd(model: str, tokens_in: float, tokens_out: float) -> float:
    p_in, p_out = LLM.get(model, LLM["claude-opus-5-5"])
    return (tokens_in * p_in + tokens_out * p_out) / 1_000_000


def dialog_tokens(minutes: float) -> tuple[float, float]:
    t = max(1.0, minutes * TURNS_PER_MIN)
    return t * SYSTEM_TOKENS + GROWTH_TOKENS * t * (t - 1) / 2, t * OUT_PER_TURN


def call_cost(mode: str, minutes: float, stt: str, tts: str, llm: str, stt_long: Optional[str] = None, vapi: bool = False) -> dict:
    """One call: {stt, tts, llm, vapi, total, unknown} in USD (unknown: a part without a per-unit price)."""
    unknown = []
    if mode == "D" and not vapi:
        s = STT.get(stt_long or stt, {}).get("usd_min")
        stt_usd = (s or 0.0) * minutes * D_SPEECH_SHARE
        tts_usd = 0.0
        llm_c = llm_usd(llm, D_IN, D_OUT)
        vapi_usd = 0.0
    else:
        t = max(1.0, minutes * TURNS_PER_MIN)
        s = STT.get(stt, {}).get("usd_min")
        stt_usd = (s or 0.0) * minutes * (VAPI_STT_CHANNELS if vapi else CALLER_SHARE)
        p = TTS.get(tts, {}).get("usd_m")
        if p is None:
            unknown.append(tts)
        tts_usd = (p or 0.0) * t * CHARS_PER_TURN / 1_000_000
        tin, tout = dialog_tokens(minutes)
        llm_c = llm_usd(llm, tin, tout)
        vapi_usd = VAPI_USD_MIN * minutes if vapi else 0.0
    if s is None:
        unknown.append(stt)
    total = stt_usd + tts_usd + llm_c + vapi_usd
    return {"stt": round(stt_usd, 5), "tts": round(tts_usd, 5), "llm": round(llm_c, 5), "vapi": round(vapi_usd, 5), "total": round(total, 5),
            "unknown": unknown}


def current_keys(cfg: dict) -> dict:
    from app.services.voice_ai.speech import long_provider
    lp = long_provider(cfg)
    return {"stt": stt_key(cfg["stt"]["provider"], cfg["stt"].get("model", "")),
            "stt_long": stt_key(lp, cfg["stt"].get("model", "") if lp == cfg["stt"]["provider"] else ""),
            "tts": tts_key(cfg["tts"]["provider"], cfg["tts"].get("voice", ""), cfg["tts"].get("model", "")),
            "llm": cfg["llm"]["model_live"], "llm_extract": cfg["llm"]["model_extract"]}


PRESETS = [
    ("cheapest", "הכי זול — השרת שלנו + Claude Haiku", "local", "local", "claude-haiku-5-5", False),
    ("local_sonnet", "השרת שלנו + Claude Sonnet", "local", "local", "claude-sonnet-5-5", False),
    ("google_haiku", "Google (תמלול + הקראה) + Claude Haiku", "google", "google:standard", "claude-haiku-5-5", False),
    ("azure_sonnet", "Azure (Hila) + Claude Sonnet", "azure", "azure", "claude-sonnet-5-5", False),
    ("openai_sonnet", "OpenAI תמלול + Azure הקראה + Claude Sonnet", "openai:gpt-4o-transcribe", "azure", "claude-sonnet-5-5", False),
    ("eleven_opus", "ElevenLabs v3 (הכי טבעי) + Claude Opus", "elevenlabs", "elevenlabs:eleven_v3", "claude-opus-5-5", False),
    ("vapi_sonnet", "Vapi — Deepgram + Azure Hila + Claude Sonnet 5", "deepgram", "azure", "claude-sonnet-5", True),
    ("vapi_haiku", "Vapi — Deepgram + Azure Hila + Claude Haiku", "deepgram", "azure", "claude-haiku-5-5", True),
]


def report(cfg: dict, calls_month: int, minutes: float, mode: str, measured_call_usd: Optional[float] = None,
           measured_vapi_usd: Optional[float] = None) -> dict:
    """The page's table: the current settings, the presets, and every single option, a call and a month."""
    calls_month = max(0, int(calls_month))
    minutes = max(0.2, float(minutes))
    k = current_keys(cfg)
    vapi = cfg.get("engine") == "vapi" and mode == "C"

    def row(key, label, stt, tts, llm, use_vapi, stt_long=None):
        c = call_cost(mode, minutes, stt, tts, llm, stt_long, use_vapi and mode == "C")
        return {"key": key, "label": label, "call": c, "month": round(c["total"] * calls_month, 2),
                "parts": {"stt": STT.get(stt_long if mode == "D" and stt_long else stt, {}).get("label", stt),
                          "tts": TTS.get(tts, {}).get("label", tts), "llm": llm}, "vapi": bool(use_vapi and mode == "C")}

    if vapi:
        va = cfg["vapi"]
        current = row("current", "ההגדרות השמורות עכשיו (Vapi)", VAPI_STT[va["transcriber"]], VAPI_TTS[va["voice"]], va["model"], True)
    else:
        current = row("current", "ההגדרות השמורות עכשיו", k["stt"], k["tts"], k["llm"] if mode == "C" else k["llm_extract"], False, k["stt_long"])
    presets = [row(key, label, s, t, m, v) for key, label, s, t, m, v in PRESETS if not (v and mode == "D")]
    per_minute = {"stt": {k2: v["usd_min"] for k2, v in STT.items()}, "tts_per_m_chars": {k2: v["usd_m"] for k2, v in TTS.items()},
                  "llm_per_m_tokens": LLM, "vapi_per_min": VAPI_USD_MIN}
    singles = {
        "stt": [{"key": k2, "label": v["label"], "usd_min": v["usd_min"], "free": v["free"], "source": v["source"],
                 "call": round(v["usd_min"] * minutes * (D_SPEECH_SHARE if mode == "D" else CALLER_SHARE), 5)} for k2, v in STT.items() if k2 not in ("deepgram", "gladia")],
        "tts": [{"key": k2, "label": v["label"], "usd_m": v["usd_m"], "free": v["free"], "source": v["source"],
                 "call": None if v["usd_m"] is None else round(v["usd_m"] * (0 if mode == "D" else max(1.0, minutes * TURNS_PER_MIN) * CHARS_PER_TURN) / 1e6, 5)}
                for k2, v in TTS.items()],
        "llm": [{"key": m, "usd_in": p[0], "usd_out": p[1],
                 "call": round(llm_usd(m, *(dialog_tokens(minutes) if mode == "C" else (D_IN, D_OUT))), 5)} for m, p in LLM.items()],
    }
    return {"checked": CHECKED, "profile": {"calls_month": calls_month, "minutes": minutes, "mode": mode,
                                            "turns": round(max(1.0, minutes * TURNS_PER_MIN), 1), "tokens": dialog_tokens(minutes) if mode == "C" else (D_IN, D_OUT)},
            "current": current, "presets": presets, "singles": singles, "rates": per_minute, "measured_call_usd": measured_call_usd, "measured_vapi_usd": measured_vapi_usd,
            "sources": {"llm": LLM_SOURCE, "vapi": VAPI_SOURCE},
            "notes": ["מחירי מחירון בדולר, בלי מע\"מ ובלי הנחות כמות; המכסות החינמיות החודשיות לא מקוזזות.",
                      "קו הטלפון עצמו (הספק של המרכזייה) זהה בכל האפשרויות — לא נכלל.",
                      "«השרת שלנו» — אפס לכל שיחה; מעל 2 שיחות חיות במקביל מומלצים 8 מעבדים בשרת."]}
