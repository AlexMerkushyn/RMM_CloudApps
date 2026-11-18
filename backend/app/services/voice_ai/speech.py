"""
Speech of «עוזר קולי»: speech-to-text (STT) and text-to-speech (TTS) for Hebrew, each provider behind one small interface so the
owner switches providers in the portal (docs/asterisc/VOICE_AI.md §«Голос»). Every address is FIXED in this file — a test button
never sends a stored key to an address from a form (core/secret_guard); the Azure region and the voice are validated by config.normalize.
All audio in and out is 8 kHz 16-bit mono PCM (what the PBX speaks).
"""
import base64
import hashlib
import re
import json
import time
from typing import Optional
from xml.sax.saxutils import escape

import httpx

from app.services.voice_ai import audio

TIMEOUT = httpx.Timeout(12.0, connect=4.0)
LONG_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
CHUNK_S = 50                          # Google / Azure short-audio APIs take up to ~60 s per request


class SpeechError(Exception):
    pass


def _err(r: httpx.Response, who: str) -> SpeechError:
    try:
        body = r.json()
        msg = (body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else body.get("error") or body.get("detail") or body.get("message")
    except ValueError:
        msg = r.text[:200]
    return SpeechError(f"{who}: HTTP {r.status_code} {str(msg or '')[:200]}".strip())


def _chunks(pcm: bytes, rate: int, seconds_: int = CHUNK_S):
    step = rate * 2 * seconds_
    for i in range(0, len(pcm), step):
        yield pcm[i:i + step]


# ------------------------------------------------------------------ STT

class Stt:
    name = "base"

    async def transcribe(self, pcm8k: bytes, long: bool = False) -> str:
        raise NotImplementedError


class GoogleStt(Stt):
    name = "google"

    def __init__(self, key: str, model: str = "default"):
        self.key, self.model = key, model

    async def transcribe(self, pcm8k, long=False):
        out = []
        async with httpx.AsyncClient(timeout=LONG_TIMEOUT if long else TIMEOUT) as c:
            for part in _chunks(pcm8k, audio.RATE):
                cfg = {"encoding": "LINEAR16", "sampleRateHertz": audio.RATE, "languageCode": "he-IL", "enableAutomaticPunctuation": True}
                if self.model and self.model != "default":
                    cfg["model"] = self.model
                r = await c.post("https://speech.googleapis.com/v1/speech:recognize", params={"key": self.key},
                                 json={"config": cfg, "audio": {"content": base64.b64encode(part).decode()}})
                if r.status_code != 200:
                    raise _err(r, "Google STT")
                for res in r.json().get("results") or []:
                    alt = (res.get("alternatives") or [{}])[0]
                    if alt.get("transcript"):
                        out.append(alt["transcript"].strip())
        return " ".join(out).strip()


class OpenAiStt(Stt):
    name = "openai"

    def __init__(self, key: str, model: str = "gpt-4o-transcribe"):
        self.key, self.model = key, model

    async def transcribe(self, pcm8k, long=False):
        async with httpx.AsyncClient(timeout=LONG_TIMEOUT if long else TIMEOUT) as c:
            r = await c.post("https://api.openai.com/v1/audio/transcriptions", headers={"Authorization": f"Bearer {self.key}"},
                             data={"model": self.model, "language": "he", "response_format": "json"},
                             files={"file": ("speech.wav", audio.to_wav(audio.resample(pcm8k, audio.RATE, 16000), 16000), "audio/wav")})
        if r.status_code != 200:
            raise _err(r, "OpenAI STT")
        return (r.json().get("text") or "").strip()


class AzureStt(Stt):
    name = "azure"

    def __init__(self, key: str, region: str):
        self.key, self.region = key, region

    async def transcribe(self, pcm8k, long=False):
        out = []
        url = f"https://{self.region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"
        async with httpx.AsyncClient(timeout=LONG_TIMEOUT if long else TIMEOUT) as c:
            for part in _chunks(audio.resample(pcm8k, audio.RATE, 16000), 16000):
                r = await c.post(url, params={"language": "he-IL", "format": "simple"},
                                 headers={"Ocp-Apim-Subscription-Key": self.key, "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000"},
                                 content=audio.to_wav(part, 16000))
                if r.status_code != 200:
                    raise _err(r, "Azure STT")
                body = r.json()
                if body.get("RecognitionStatus") == "Success" and body.get("DisplayText"):
                    out.append(body["DisplayText"].strip())
        return " ".join(out).strip()


class ElevenStt(Stt):
    name = "elevenlabs"

    def __init__(self, key: str, model: str = "scribe_v1"):
        self.key, self.model = key, model

    async def transcribe(self, pcm8k, long=False):
        async with httpx.AsyncClient(timeout=LONG_TIMEOUT if long else TIMEOUT) as c:
            r = await c.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": self.key},
                             data={"model_id": self.model, "language_code": "heb"},
                             files={"file": ("speech.wav", audio.to_wav(audio.resample(pcm8k, audio.RATE, 16000), 16000), "audio/wav")})
        if r.status_code != 200:
            raise _err(r, "ElevenLabs STT")
        return (r.json().get("text") or "").strip()


class LocalStt(Stt):
    """Our own server (local_speech): in the voice service the engine itself, elsewhere (API, Celery) its port on 127.0.0.1."""

    def __init__(self, model: str = "fast"):
        self.model = model
        self.name = "local_whisper" if model == "whisper" else "local"

    async def transcribe(self, pcm8k, long=False):
        from app.services.voice_ai import local_speech as ls
        if ls.ENGINE is not None:
            try:
                return await ls.ENGINE.astt(pcm8k, self.model)
            except Exception as e:
                raise SpeechError(f"תמלול מקומי: {type(e).__name__}: {str(e)[:160]}")
        timeout = httpx.Timeout(540.0 if self.model == "whisper" else (120.0 if long else 20.0), connect=2.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as c:
                r = await c.post(f"http://{ls.LOCAL_HOST}:{ls.LOCAL_PORT}/stt", params={"model": self.model}, content=pcm8k,
                                 headers={"Content-Type": "application/octet-stream"})
        except httpx.HTTPError as e:
            raise SpeechError(f"תמלול מקומי: שירות הקול לא זמין ({type(e).__name__})")
        if r.status_code != 200:
            raise _err(r, "תמלול מקומי")
        return (r.json().get("text") or "").strip()


class FakeStt(Stt):
    """Tests: `script` is the list of texts to return, one per call (then empty)."""
    name = "fake"

    def __init__(self, script: Optional[list] = None, fail: bool = False):
        self.script, self.fail, self.calls = list(script or []), fail, 0

    async def transcribe(self, pcm8k, long=False):
        self.calls += 1
        if self.fail:
            raise SpeechError("fake STT failure")
        return self.script.pop(0) if self.script else ""


# ------------------------------------------------------------------ TTS

class Tts:
    name = "base"

    async def synthesize(self, text: str) -> bytes:
        raise NotImplementedError


class GoogleTts(Tts):
    name = "google"

    def __init__(self, key: str, voice: str, speed: float = 1.0):
        self.key, self.voice, self.speed = key, voice, speed

    async def synthesize(self, text):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post("https://texttospeech.googleapis.com/v1/text:synthesize", params={"key": self.key},
                             json={"input": {"text": text}, "voice": {"languageCode": "he-IL", "name": self.voice},
                                   "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": audio.RATE, "speakingRate": self.speed}})
        if r.status_code != 200:
            raise _err(r, "Google TTS")
        data = base64.b64decode(r.json().get("audioContent") or "")
        pcm, rate = audio.from_wav(data) if data[:4] == b"RIFF" else (data, audio.RATE)
        return audio.resample(pcm, rate, audio.RATE)


class AzureTts(Tts):
    name = "azure"

    def __init__(self, key: str, region: str, voice: str, speed: float = 1.0):
        self.key, self.region, self.voice, self.speed = key, region, voice, speed

    async def synthesize(self, text):
        rate = f"{int(round((self.speed - 1) * 100)):+d}%"
        ssml = (f"<speak version='1.0' xml:lang='he-IL'><voice name='{self.voice}'><prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>")
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1", content=ssml.encode(),
                             headers={"Ocp-Apim-Subscription-Key": self.key, "Content-Type": "application/ssml+xml",
                                      "X-Microsoft-OutputFormat": "raw-8khz-16bit-mono-pcm", "User-Agent": "servicedesk-voice"})
        if r.status_code != 200:
            raise _err(r, "Azure TTS")
        return r.content


class OpenAiTts(Tts):
    name = "openai"

    def __init__(self, key: str, voice: str, model: str = "gpt-4o-mini-tts", speed: float = 1.0):
        self.key, self.voice, self.model, self.speed = key, voice, model or "gpt-4o-mini-tts", speed

    async def synthesize(self, text):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post("https://api.openai.com/v1/audio/speech", headers={"Authorization": f"Bearer {self.key}"},
                             json={"model": self.model, "voice": self.voice, "input": text, "response_format": "pcm", "speed": self.speed})
        if r.status_code != 200:
            raise _err(r, "OpenAI TTS")
        return audio.resample(r.content, 24000, audio.RATE)          # OpenAI «pcm» is 24 kHz 16-bit mono


class ElevenTts(Tts):
    name = "elevenlabs"

    def __init__(self, key: str, voice: str, model: str = "eleven_v3", speed: float = 1.0):
        self.key, self.voice, self.model, self.speed = key, voice, model or "eleven_v3", speed

    async def synthesize(self, text):
        if not self.voice:
            raise SpeechError("ElevenLabs: לא הוגדר מזהה קול (Voice ID)")
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice}", params={"output_format": "pcm_16000"},
                             headers={"xi-api-key": self.key}, json={"text": text, "model_id": self.model, "language_code": "he",
                                                                     "voice_settings": {"speed": self.speed}})
        if r.status_code != 200:
            raise _err(r, "ElevenLabs TTS")
        return audio.resample(r.content, 16000, audio.RATE)


class LocalTts(Tts):
    name = "local"

    def __init__(self, voice: str = "noa", speed: float = 1.0):
        self.voice, self.speed = voice, speed

    async def synthesize(self, text):
        from app.services.voice_ai import local_speech as ls
        if ls.ENGINE is not None:
            try:
                return await ls.ENGINE.atts(text, self.speed)
            except Exception as e:
                raise SpeechError(f"הקראה מקומית: {type(e).__name__}: {str(e)[:160]}")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=2.0)) as c:
                r = await c.post(f"http://{ls.LOCAL_HOST}:{ls.LOCAL_PORT}/tts", json={"text": text, "speed": self.speed})
        except httpx.HTTPError as e:
            raise SpeechError(f"הקראה מקומית: שירות הקול לא זמין ({type(e).__name__})")
        if r.status_code != 200:
            raise _err(r, "הקראה מקומית")
        return r.content


class FakeTts(Tts):
    """Tests and the dry run: 40 ms of a quiet tone per character (so «speech» has a length), never a network call."""
    name = "fake"

    def __init__(self, fail: bool = False):
        self.fail, self.said = fail, []

    async def synthesize(self, text):
        if self.fail:
            raise SpeechError("fake TTS failure")
        self.said.append(text)
        return audio.tone(ms=min(40 * max(len(text), 1), 4000), hz=440, level=300)


# ------------------------------------------------------------------ factories

def missing(kind: str, cfg: dict, secrets: dict, provider: Optional[str] = None) -> Optional[str]:
    """None when the provider can run; otherwise what is missing (a key name, or — for our own server — the models / libraries)."""
    from app.services.voice_ai import local_speech
    from app.services.voice_ai.config import STT_PROVIDERS, TTS_PROVIDERS
    prov = provider or cfg["stt" if kind == "stt" else "tts"]["provider"]
    spec = (STT_PROVIDERS if kind == "stt" else TTS_PROVIDERS)[prov]
    if spec.get("local"):
        return local_speech.ready(f"{kind}:{prov}")
    return None if secrets.get(spec["secret"]) else spec["secret"]


def long_provider(cfg: dict) -> str:
    """Who transcribes the recordings after the call (D messages, a C call that became a message)."""
    p = cfg["stt"].get("provider_long") or "same"
    return cfg["stt"]["provider"] if p == "same" else p


def make_stt(cfg: dict, secrets: dict, provider: Optional[str] = None) -> Stt:
    p = provider or cfg["stt"]["provider"]
    model = cfg["stt"]["model"] if p == cfg["stt"]["provider"] else None
    if p == "local":
        return LocalStt("fast")
    if p == "local_whisper":
        return LocalStt("whisper")
    if p == "google":
        return GoogleStt(_need(secrets, "google"), model or "default")
    if p == "openai":
        return OpenAiStt(_need(secrets, "openai"), model or "gpt-4o-transcribe")
    if p == "azure":
        return AzureStt(_need(secrets, "azure"), cfg["azure_region"])
    if p == "elevenlabs":
        return ElevenStt(_need(secrets, "elevenlabs"), model or "scribe_v1")
    raise SpeechError(f"ספק תמלול לא מוכר: {p}")


def make_stt_long(cfg: dict, secrets: dict) -> Stt:
    return make_stt(cfg, secrets, long_provider(cfg))


class Pronounce(Tts):
    """The owner's «מילון הגייה» (cfg["pronounce"]: a word → how to say it), applied to every text before any synthesizer — names of
    customers / products the voice says wrong (a Latin name for our own Hebrew voice, owner 2026-11-18)."""

    def __init__(self, inner: Tts, words: list[dict]):
        self.inner, self.name = inner, inner.name
        self.subs = [(re.compile(r"(?<![\w])" + re.escape(w["from"]) + r"(?![\w])", re.IGNORECASE), w["to"]) for w in words if w.get("from")]

    def apply(self, text: str) -> str:
        for rx, to in self.subs:
            text = rx.sub(to, text)
        return text

    async def synthesize(self, text):
        return await self.inner.synthesize(self.apply(text))


def make_tts(cfg: dict, secrets: dict) -> Tts:
    tts = _make_tts(cfg, secrets)
    return Pronounce(tts, cfg["pronounce"]) if cfg.get("pronounce") else tts


def _make_tts(cfg: dict, secrets: dict) -> Tts:
    t = cfg["tts"]
    if t["provider"] == "local":
        return LocalTts(t["voice"], t["speed"])
    if t["provider"] == "google":
        return GoogleTts(_need(secrets, "google"), t["voice"], t["speed"])
    if t["provider"] == "azure":
        return AzureTts(_need(secrets, "azure"), cfg["azure_region"], t["voice"], t["speed"])
    if t["provider"] == "openai":
        return OpenAiTts(_need(secrets, "openai"), t["voice"], t["model"], t["speed"])
    if t["provider"] == "elevenlabs":
        return ElevenTts(_need(secrets, "elevenlabs"), t["voice"], t["model"], t["speed"])
    raise SpeechError(f"ספק הקראה לא מוכר: {t['provider']}")


def _need(secrets: dict, name: str) -> str:
    v = secrets.get(name)
    if not v:
        raise SpeechError(f"חסר מפתח API של {name}")
    return v


class CachedTts(Tts):
    """The fixed texts (the greeting, the beep prompt, goodbye) are said on every call: kept in memory per provider + voice + text."""

    def __init__(self, inner: Tts, key: str, cache: dict):
        self.inner, self.key, self.cache = inner, key, cache
        self.name = inner.name

    async def synthesize(self, text):
        k = hashlib.sha256(f"{self.key}|{text}".encode()).hexdigest()
        if k in self.cache:
            return self.cache[k]
        pcm = await self.inner.synthesize(text)
        if len(self.cache) > 300:
            self.cache.pop(next(iter(self.cache)))
        self.cache[k] = pcm
        return pcm


class PromptTts(Tts):
    """The owner's own recordings of the fixed texts (voice_ai_prompts): a text said exactly as recorded plays the recording, anything
    else goes to the synthesizer. `recordings` = {text: 8 kHz PCM} — only recordings whose text is still the current one (store.prompts)."""

    def __init__(self, inner: Tts, recordings: dict):
        self.inner, self.recordings = inner, recordings or {}
        self.name = inner.name
        self.played = 0

    async def synthesize(self, text):
        pcm = self.recordings.get((text or "").strip())
        if pcm:
            self.played += 1
            return pcm
        return await self.inner.synthesize(text)


def tts_key(cfg: dict) -> str:
    t = cfg["tts"]
    words = hashlib.sha256(json.dumps(cfg.get("pronounce") or [], ensure_ascii=False).encode()).hexdigest()[:12]   # a changed dictionary = new audio
    return f"{t['provider']}|{t['voice']}|{t['model']}|{t['speed']}|{cfg['azure_region']}|{words}"


async def timed(coro):
    t0 = time.monotonic()
    res = await coro
    return res, int((time.monotonic() - t0) * 1000)
