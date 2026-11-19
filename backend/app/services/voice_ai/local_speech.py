"""
Speech of «עוזר קולי» on OUR server — no outside provider (docs/asterisc/VOICE_AI.md §«Локальная речь»). Optional: chosen in the
portal like any provider; the models are downloaded once (the portal's «הורדה» button → Celery `voice_ai_models_download`, or
`python -m app.services.voice_ai.local_speech download`) from FIXED repositories at FIXED revisions (`PACKS`) into MODEL_DIR.

  local          speech-to-text, Zipformer2 streaming (ivrit.ai, CC BY 4.0) — ~0.1 s after the caller stops, light on the CPU: the live dialog
  local_whisper  speech-to-text, Whisper large-v3-turbo fine-tuned for Hebrew (ivrit.ai, Apache-2.0) — accurate, but ~10 s per 30 s of
                 audio on 4 cores: only for recordings after the call (stt.provider_long), on a low-priority thread
  local (TTS)    Piper VITS voice «noa» (thewh1teagle, CC BY 4.0) + the Hebrew G2P renikud (CC BY 4.0) — ~0.3–0.5 s a sentence

The models run inside the voice service (`servicedesk-voice`, one copy in memory); the API process (the «בדיקת קול» buttons) and
Celery (recordings) reach it on 127.0.0.1:LOCAL_PORT (service.on_local). The libraries are optional (requirements-voice-local.txt,
installed by scripts/install_voice_service.sh) and imported only here, lazily — the portal works without them.
"""
import asyncio
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

RATE = 8000
LOCAL_HOST = "127.0.0.1"
LOCAL_PORT = int(os.environ.get("VOICE_AI_LOCAL_PORT", "9094"))
MODEL_DIR = Path(os.environ.get("VOICE_AI_MODEL_DIR") or Path(__file__).resolve().parents[3] / "data" / "voice_models")
CPUS = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
THREADS = max(1, min(4, CPUS // 2))              # threads of one inference: half the cores (calls run side by side)

# Every file is downloaded from this repository at this revision (a git commit: the content cannot change under us).
PACKS: dict[str, dict] = {
    "zipformer": {"label": "תמלול מהיר — Zipformer2 (ivrit.ai)", "repo": "ivrit-ai/zipformer2-66m-streaming-he",
                  "revision": "ee769a2a13b887f91572eec349458bfb0fe79e7a", "mb": 72, "license": "CC BY 4.0", "author": "Yakov Kolani / ivrit.ai",
                  "files": ["sherpa-onnx/encoder.int8.onnx", "sherpa-onnx/decoder.int8.onnx", "sherpa-onnx/joiner.int8.onnx", "sherpa-onnx/tokens.txt"],
                  "libs": ["sherpa_onnx", "numpy"]},
    "whisper": {"label": "תמלול מדויק — Whisper large-v3-turbo (ivrit.ai)", "repo": "ivrit-ai/whisper-large-v3-turbo-ct2",
                "revision": "72ad623a37947395efcc3933132353790e5a12f5", "mb": 1622, "license": "Apache-2.0", "author": "ivrit.ai",
                "files": ["config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"],
                "libs": ["faster_whisper", "numpy"]},
    "noa": {"label": "קול «נועה» — Piper", "repo": "thewh1teagle/piper-he-noa", "revision": "23f8e06909e9a1e562a50f99df63e3785451379a",
            "mb": 77, "license": "CC BY 4.0", "author": "thewh1teagle", "files": ["he_IL-noa-medium.onnx", "he_IL-noa-medium.onnx.json"],
            "libs": ["onnxruntime", "numpy"]},
    "renikud": {"label": "ניקוד והגייה — renikud", "repo": "renikud/renikud", "revision": "a59c632c8cbac0f8c63f298cad77ef3a3a2547c9",
                "mb": 21, "license": "CC BY 4.0", "author": "renikud", "files": ["model.onnx"], "libs": ["renikud_onnx", "onnxruntime"]},
}
# what each local provider needs
NEEDS = {"stt:local": ["zipformer"], "stt:local_whisper": ["whisper"], "tts:local": ["noa", "renikud"]}
MARK = ".ok"


class LocalError(Exception):
    pass


# ------------------------------------------------------------------ installed / download

def pack_dir(key: str) -> Path:
    return MODEL_DIR / key


def installed(key: str) -> bool:
    p = PACKS[key]
    mark = pack_dir(key) / MARK
    try:
        return mark.read_text().strip() == p["revision"] and all((pack_dir(key) / f).is_file() for f in p["files"])
    except OSError:
        return False


def libs_ok(key: str) -> bool:
    return all(importlib.util.find_spec(m) is not None for m in PACKS[key]["libs"])


def ready(need: str) -> Optional[str]:
    """None when the local provider `need` («stt:local» …) can run; otherwise what is missing (Hebrew, for the readiness list)."""
    for key in NEEDS.get(need, []):
        if not libs_ok(key):
            return "חסרות ספריות בשרת (scripts/install_voice_service.sh)"
        if not installed(key):
            return f"המודל לא הורד: {PACKS[key]['label']}"
    return None


def status() -> dict:
    try:
        free = shutil.disk_usage(MODEL_DIR if MODEL_DIR.exists() else MODEL_DIR.parent).free
    except OSError:
        free = None
    packs = []
    for k, p in PACKS.items():
        packs.append({"key": k, "label": p["label"], "mb": p["mb"], "license": p["license"], "author": p["author"],
                      "source": f"https://huggingface.co/{p['repo']}", "installed": installed(k), "libs": libs_ok(k)})
    return {"packs": packs, "disk_free_mb": int(free / 1e6) if free is not None else None, "cpus": CPUS, "dir": str(MODEL_DIR)}


def download(keys: list[str], progress: Optional[Callable[[str, int, int], None]] = None) -> None:
    """Downloads the packs (huggingface_hub, pinned revision) into MODEL_DIR/<key>; a pack is «installed» only when every file is there."""
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        raise LocalError("חסרות ספריות בשרת (scripts/install_voice_service.sh)")
    for key in keys:
        p = PACKS[key]
        d = pack_dir(key)
        d.mkdir(parents=True, exist_ok=True)
        (d / MARK).unlink(missing_ok=True)
        for i, f in enumerate(p["files"]):
            if progress:
                progress(key, i, len(p["files"]))
            hf_hub_download(repo_id=p["repo"], filename=f, revision=p["revision"], local_dir=str(d))
        (d / MARK).write_text(p["revision"])
        if progress:
            progress(key, len(p["files"]), len(p["files"]))


def remove(key: str) -> None:
    shutil.rmtree(pack_dir(key), ignore_errors=True)


# ------------------------------------------------------------------ text for the synthesizer

DIGITS = ["אפס", "אחת", "שתיים", "שלוש", "ארבע", "חמש", "שש", "שבע", "שמונה", "תשע"]
LETTERS = {"A": "איי", "B": "בי", "C": "סי", "D": "די", "E": "אי", "F": "אף", "G": "ג'י", "H": "אייץ'", "I": "איי", "J": "ג'יי",
           "K": "קיי", "L": "אל", "M": "אם", "N": "אן", "O": "או", "P": "פי", "Q": "קיו", "R": "אר", "S": "אס", "T": "טי",
           "U": "יו", "V": "וי", "W": "דאבל יו", "X": "אקס", "Y": "וואי", "Z": "זד"}


# Latin words the Hebrew voice would drop (the G2P passes them through, the voice has no sounds for them — owner's test calls 2026-11-18:
# the company «CloudApps» and English words were not heard). Known IT words first, then a phonetic transliteration; the owner's own
# dictionary («מילון הגייה», speech.Pronounce) is applied before this. Spellings were checked against the G2P (renikud).
IT_WORDS = {
    "outlook": "אאוטלוק", "windows": "ווינדוס", "office": "אופיס", "teams": "טימס", "excel": "אקסל", "word": "וורד", "powerpoint": "פאוורפוינט",
    "google": "גוגל", "chrome": "כרום", "gmail": "ג'ימייל", "microsoft": "מייקרוסופט", "zoom": "זום", "wifi": "וויי פיי", "router": "ראוטר",
    "server": "סרבר", "printer": "פרינטר", "email": "אימייל", "mail": "מייל", "password": "פאסוורד", "login": "לוגאין", "internet": "אינטרנט",
    "laptop": "לפטופ", "computer": "קומפיוטר", "iphone": "אייפון", "android": "אנדרואיד", "whatsapp": "וואטסאפ", "anydesk": "אניי דסק",
    "teamviewer": "טים וויואר", "priority": "פריוריטי", "sharepoint": "שרפוינט", "onedrive": "וואן דרייב", "cloud": "קלאוד", "backup": "בקאפ",
    "acronis": "אקרוניס", "fortinet": "פורטינט", "fortigate": "פורטיגייט", "linphone": "לינפון", "skype": "סקייפ", "adobe": "אדובי",
    "screen": "סקרין", "connect": "קונקט", "screenconnect": "סקרין קונקט", "update": "אפדייט", "mac": "מאק", "online": "אונליין",
    "ok": "אוקיי", "okay": "אוקיי", "hello": "הלו", "bye": "ביי", "sorry": "סורי", "phone": "פון", "app": "אפ", "apps": "אאפס",
}
_RULES = [("tion", "שן"), ("sion", "ז'ן"), ("ough", "או"), ("igh", "איי"), ("sch", "סק"), ("ee", "י"), ("ea", "י"), ("oo", "ו"), ("ou", "או"),
          ("ow", "או"), ("oa", "או"), ("ai", "יי"), ("ay", "יי"), ("ey", "יי"), ("ie", "י"), ("sh", "ש"), ("ch", "צ'"), ("th", "ת"), ("ph", "פ"),
          ("ck", "ק"), ("qu", "קו"), ("wh", "וו"), ("x", "קס"), ("w", "וו"), ("j", "ג'"), ("g", "ג"), ("k", "ק"), ("q", "ק"), ("s", "ס"),
          ("z", "ז"), ("v", "ו"), ("f", "פ"), ("p", "פ"), ("b", "ב"), ("d", "ד"), ("t", "ט"), ("l", "ל"), ("m", "מ"), ("n", "נ"), ("r", "ר"),
          ("h", "ה"), ("y", "י"), ("a", "א"), ("i", "י"), ("o", "ו"), ("u", "ו"), ("e", "")]
_FIRST = {"a": "א", "e": "א", "i": "אי", "o": "או", "u": "או"}
_FINAL = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}


def latin_word(word: str) -> str:
    """One Latin word in Hebrew letters: the IT dictionary, else phonetic rules (CloudApps → קלאודאפס, Alex → אלקס)."""
    w = word.lower().replace("'", "").replace("’", "")
    if w in IT_WORDS:
        return IT_WORDS[w]
    out, i = "", 0
    if w[:1] in _FIRST:
        out, i = _FIRST[w[0]], 1
        if w[:2] in ("ou", "ow", "ai", "ay", "ea", "ee", "oo"):          # the vowel pair is read as one sound
            i = 2
    while i < len(w):
        c = w[i]
        if c == "c":                                                 # soft c before e / i / y
            heb, n = ("ס" if w[i + 1:i + 2] in ("e", "i", "y") else "ק"), 1
        else:
            heb, n = next(((h, len(k)) for k, h in _RULES if w.startswith(k, i)), ("", 1))
        if heb and not (out.endswith(heb) and len(heb) == 1 and heb not in "יו"):          # a doubled consonant is one letter
            out += heb
        i += n
    if out and out[-1] in _FINAL:
        out = out[:-1] + _FINAL[out[-1]]
    return out


def tts_text(text: str) -> str:
    """The Hebrew G2P reads only Hebrew letters: digits become words (one by one — phone numbers, ticket numbers), short Latin
    acronyms are spelled (VPN → וי פי אן), other Latin words are written in Hebrew letters (latin_word), symbols that would be read
    as sounds are dropped."""
    t = re.sub(r"\b([A-Z]{1,5})\b", lambda m: " ".join(LETTERS[c] for c in m.group(1)), text)       # «כונן D», «VPN»
    t = re.sub(r"(?<![\u05d0-\u05ea])([ומבלהשכ]{1,3})-(?=[A-Za-z])", r"\1", t)      # «מ-CloudApps» → one word «מקלאודאפס» (read «mi…»)
    t = re.sub(r"[A-Za-z][A-Za-z'’]*", lambda m: latin_word(m.group(0)), t)
    t = re.sub(r"\d", lambda m: f" {DIGITS[int(m.group(0))]} ", t)
    t = t.replace("@", " שטרודל ").replace("%", " אחוז ")
    t = re.sub(r"[`*_#<>{}\[\]|\\/~^=+()]", " ", t)                       # ' and " stay: geresh / gershayim (ג'ירפה, צה"ל)
    t = re.sub(r"[-–—]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    return parts or [text]


# ------------------------------------------------------------------ the engine (inside the voice service)

def _low_priority():
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)      # Linux: nice of this thread (and the threads it starts)
    except (AttributeError, OSError):
        pass


class Engine:
    """Loads a model on first use and keeps it. One lock per model (the CPU is small: no two inferences of one model at once);
    Whisper has its own low-priority thread so a long recording never slows a live call."""

    def __init__(self):
        self._zip = self._g2p = self._voice = self._whisper = None
        self._voice_cfg: dict = {}
        self._locks = {k: threading.Lock() for k in ("zip", "tts", "whisper", "load")}
        self._slow = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper", initializer=_low_priority)
        self.loaded: dict[str, float] = {}
        self.errors: dict[str, str] = {}
        self.counts = {"stt": 0, "stt_long": 0, "tts": 0}

    # -- loading
    def _load_zip(self):
        if self._zip is None:
            with self._locks["load"]:
                if self._zip is None:
                    import sherpa_onnx
                    d = pack_dir("zipformer") / "sherpa-onnx"
                    self._zip = sherpa_onnx.OnlineRecognizer.from_transducer(
                        tokens=str(d / "tokens.txt"), encoder=str(d / "encoder.int8.onnx"), decoder=str(d / "decoder.int8.onnx"),
                        joiner=str(d / "joiner.int8.onnx"), model_type="zipformer2", num_threads=THREADS, sample_rate=16000)
                    self.loaded["zipformer"] = time.time()
        return self._zip

    def _load_tts(self):
        if self._voice is None:
            with self._locks["load"]:
                if self._voice is None:
                    import onnxruntime as ort
                    from renikud_onnx import G2P
                    self._g2p = G2P(str(pack_dir("renikud") / "model.onnx"))
                    so = ort.SessionOptions()
                    so.intra_op_num_threads = THREADS
                    d = pack_dir("noa")
                    self._voice_cfg = json.loads((d / "he_IL-noa-medium.onnx.json").read_text())
                    self._voice = ort.InferenceSession(str(d / "he_IL-noa-medium.onnx"), so, providers=["CPUExecutionProvider"])
                    self.loaded["noa"] = time.time()
        return self._voice

    def _load_whisper(self):
        if self._whisper is None:
            from faster_whisper import WhisperModel
            self._whisper = WhisperModel(str(pack_dir("whisper")), device="cpu", compute_type="int8", cpu_threads=THREADS)
            self.loaded["whisper"] = time.time()
        return self._whisper

    def preload(self, needs: list[str]):
        for n in needs:
            try:
                if n == "stt:local":
                    self._load_zip()
                elif n == "tts:local":
                    self._load_tts()
                self.errors.pop(n, None)
            except Exception as e:                                   # shown on the settings page; a call then falls back
                self.errors[n] = f"{type(e).__name__}: {str(e)[:160]}"

    # -- speech to text
    def stt_fast(self, pcm8k: bytes) -> str:
        import numpy as np
        rec = self._load_zip()
        x = _to_float(pcm8k)
        x16 = _resample(x, RATE, 16000)
        with self._locks["zip"]:
            st = rec.create_stream()
            st.accept_waveform(16000, x16)
            st.accept_waveform(16000, np.zeros(int(1.5 * 16000), dtype=np.float32))     # flush the last chunk (1.28 s)
            st.input_finished()
            while rec.is_ready(st):
                rec.decode_stream(st)
            text = rec.get_result(st)
        self.counts["stt"] += 1
        return (text if isinstance(text, str) else getattr(text, "text", "")).strip()

    def stt_whisper(self, pcm8k: bytes) -> str:
        x16 = _resample(_to_float(pcm8k), RATE, 16000)
        with self._locks["whisper"]:
            wm = self._load_whisper()
            segs, _info = wm.transcribe(x16, language="he", beam_size=1, vad_filter=True,   # VAD: silence in a recording made Whisper drop or invent text (2026-11-19)
                                       condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segs)
        self.counts["stt_long"] += 1
        return text.strip()

    # -- text to speech
    def tts(self, text: str, speed: float = 1.0) -> bytes:
        import numpy as np
        sess = self._load_tts()
        cfg = self._voice_cfg
        idmap = cfg["phoneme_id_map"]
        pad, bos, eos = idmap["_"][0], idmap["^"][0], idmap["$"][0]
        out = []
        with self._locks["tts"]:
            for s in sentences(tts_text(text)):
                ph = self._g2p.phonemize(s)
                ids = [bos, pad]
                for c in ph:
                    if c in idmap:
                        ids += [idmap[c][0], pad]
                ids.append(eos)
                if len(ids) < 4:
                    continue
                feed = {"input": np.array([ids], dtype=np.int64), "input_lengths": np.array([len(ids)], dtype=np.int64),
                        "scales": np.array([0.5, 1.0 / max(0.5, min(2.0, speed)), 0.6], dtype=np.float32)}
                if "sid" in [i.name for i in sess.get_inputs()]:
                    feed["sid"] = np.array([cfg.get("speaker_id_map", {}).get("noa", 0)], dtype=np.int64)
                wav = sess.run(None, feed)[0].reshape(-1)
                out.append(_resample(wav.astype(np.float32), cfg["audio"]["sample_rate"], RATE))
                out.append(np.zeros(int(RATE * 0.12), dtype=np.float32))
        self.counts["tts"] += 1
        if not out:
            return b""
        y = np.concatenate(out)
        peak = float(np.max(np.abs(y))) or 1.0
        y = y * (0.8 / peak if peak > 0.8 or peak < 0.3 else 1.0)
        return (np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()

    # -- async (the voice service's loop never blocks)
    async def astt(self, pcm8k: bytes, model: str = "fast") -> str:
        if model == "whisper":
            return await asyncio.get_running_loop().run_in_executor(self._slow, self.stt_whisper, pcm8k)
        return await asyncio.to_thread(self.stt_fast, pcm8k)

    async def atts(self, text: str, speed: float = 1.0) -> bytes:
        return await asyncio.to_thread(self.tts, text, speed)

    def state(self) -> dict:
        return {"loaded": sorted(self.loaded), "errors": self.errors, "counts": self.counts, "threads": THREADS}


ENGINE: Optional[Engine] = None          # set by the voice service; elsewhere the clients go through LOCAL_PORT


def _to_float(pcm: bytes):
    import numpy as np
    return np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="<i2").astype(np.float32) / 32768.0


def _resample(x, src: int, dst: int):
    """Windowed-sinc low-pass (when going down) + linear interpolation — clean enough for an 8 kHz phone line."""
    import numpy as np
    if src == dst or len(x) == 0:
        return x.astype(np.float32)
    if dst < src:
        fc = 0.45 * dst / src
        n = np.arange(-32, 33)
        h = 2 * fc * np.sinc(2 * fc * n) * np.hamming(len(n))
        x = np.convolve(x, h / h.sum(), mode="same")
    m = int(len(x) * dst / src)
    return np.interp(np.linspace(0, len(x) - 1, m), np.arange(len(x)), x).astype(np.float32)


# ------------------------------------------------------------------ CLI (scripts/install_voice_service.sh)

def _cli(argv: list[str]) -> int:
    if len(argv) < 1 or argv[0] not in ("download", "status"):
        print("usage: python -m app.services.voice_ai.local_speech download [zipformer noa renikud whisper] | status")
        return 2
    if argv[0] == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return 0
    keys = [k for k in argv[1:] if k in PACKS] or ["zipformer", "noa", "renikud"]
    download(keys, lambda k, i, n: print(f"{k}: {i}/{n}", flush=True))
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
