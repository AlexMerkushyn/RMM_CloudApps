"""PCM helpers of «עוזר קולי»: the PBX speaks signed 16-bit little-endian mono at 8 kHz (AudioSocket), 20 ms = 320 bytes a frame.
Pure Python (`array`), no audioop (gone in Python 3.13) and no numpy: the phone audio is small."""
import io
import math
import struct
import wave
from array import array

RATE = 8000
FRAME_MS = 20
FRAME_BYTES = RATE * 2 * FRAME_MS // 1000          # 320


def samples(pcm: bytes) -> array:
    a = array("h")
    a.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    return a


def rms(pcm: bytes) -> int:
    a = samples(pcm)
    if not a:
        return 0
    return int(math.sqrt(sum(x * x for x in a) / len(a)))


def seconds(pcm: bytes, rate: int = RATE) -> float:
    return len(pcm) / (2 * rate)


def resample(pcm: bytes, src: int, dst: int) -> bytes:
    """Linear interpolation; down-sampling averages the source window first (a cheap low-pass, enough for speech)."""
    if src == dst or not pcm:
        return pcm
    a = samples(pcm)
    n = len(a)
    out = array("h")
    ratio = src / dst
    m = int(n / ratio)
    if src > dst:
        w = max(1, int(round(ratio)))
        for i in range(m):
            start = int(i * ratio)
            seg = a[start:start + w]
            out.append(int(sum(seg) / len(seg)) if seg else 0)
    else:
        for i in range(m):
            pos = i * ratio
            j = int(pos)
            frac = pos - j
            x0 = a[j]
            x1 = a[j + 1] if j + 1 < n else x0
            out.append(int(x0 + (x1 - x0) * frac))
    return out.tobytes()


def to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def from_wav(data: bytes) -> tuple[bytes, int]:
    """(pcm16 mono, rate) of a WAV; stereo is mixed down. Raises ValueError for anything that is not 16-bit PCM WAV."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as e:
        raise ValueError(f"not a WAV file: {e}") from e
    if width != 2:
        raise ValueError("only 16-bit PCM WAV")
    if ch == 2:
        a = samples(raw)
        raw = array("h", [(a[i] + a[i + 1]) // 2 for i in range(0, len(a) - 1, 2)]).tobytes()
    elif ch != 1:
        raise ValueError("mono or stereo only")
    return raw, rate


def to_8k(data: bytes) -> bytes:
    """Any 16-bit WAV (a test upload) → 8 kHz mono PCM."""
    pcm, rate = from_wav(data)
    return resample(pcm, rate, RATE)


_ULAW = []
for _i in range(256):
    _u = ~_i & 0xFF
    _t = ((_u & 0x0F) << 3) + 0x84
    _t <<= (_u & 0x70) >> 4
    _ULAW.append((0x84 - _t) if (_u & 0x80) else (_t - 0x84))


def ulaw_to_pcm(data: bytes) -> bytes:
    return array("h", [_ULAW[b] for b in data]).tobytes()


def tone(ms: int = 300, hz: int = 1000, level: int = 6000) -> bytes:
    n = RATE * ms // 1000
    return array("h", [int(level * math.sin(2 * math.pi * hz * i / RATE)) for i in range(n)]).tobytes()


def level(pcm: bytes, peak: float = 0.8) -> bytes:
    """A recording at a steady loudness: the peak brought to `peak` of full scale (an owner's recording next to the synthesizer)."""
    a = samples(pcm)
    top = max((abs(x) for x in a), default=0)
    if not top:
        return pcm
    k = peak * 32767 / top
    return array("h", [max(-32768, min(32767, int(x * k))) for x in a]).tobytes()


def trim(pcm: bytes, threshold: int = 300, keep_ms: int = 150) -> bytes:
    """Cuts the silence at both ends of a recording (keeps `keep_ms`)."""
    fr = [pcm[i:i + FRAME_BYTES] for i in range(0, len(pcm), FRAME_BYTES)]
    loud = [i for i, f in enumerate(fr) if rms(f) >= threshold]
    if not loud:
        return pcm
    k = keep_ms // FRAME_MS
    return b"".join(fr[max(0, loud[0] - k): loud[-1] + 1 + k])


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (RATE * ms // 1000)


def frames(pcm: bytes):
    """20 ms frames; the last one padded with silence."""
    for i in range(0, len(pcm), FRAME_BYTES):
        f = pcm[i:i + FRAME_BYTES]
        yield f + b"\x00" * (FRAME_BYTES - len(f))


class Vad:
    """Energy voice detection on 20 ms frames: speech starts after `start_frames` loud frames in a row and ends after `end_ms` of quiet.
    `level` is the RMS threshold (phone line noise is usually 50–300, speech 600–5000)."""

    def __init__(self, level: int = 450, start_frames: int = 3):
        self.level, self.start_frames = level, start_frames
        self.run = 0

    def loud(self, frame: bytes) -> bool:
        return rms(frame) >= self.level

    def feed(self, frame: bytes) -> bool:
        """True once the speech has started (several loud frames in a row)."""
        self.run = self.run + 1 if self.loud(frame) else 0
        return self.run >= self.start_frames


def pack_header(kind: int, payload: bytes) -> bytes:
    return struct.pack(">BH", kind, len(payload)) + payload
