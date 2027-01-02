"""Narration: the voice, how abbreviations are spoken, and one clip per caption.

The voice is Kokoro, a neural voice run locally (see README.md). Captions show the words
as written ("AE form"); the voice gets `spoken()`, where every abbreviation Kokoro would
read as a word is spelled so that it reads it letter by letter.
"""

from __future__ import annotations

import re
import subprocess  # noqa: S404 - runs `afinfo` and ffmpeg with fixed arguments
import threading
import wave
from functools import cache
from pathlib import Path
from typing import Any

VOICE = "af_heart"  # the best-rated English voice in Kokoro's list
SPEED = 1.0  # about 155 words a minute
PAUSE_MS = 700  # the silence after every sentence
# Each clip's speech (pauses left out) is raised to this RMS level, and a limiter keeps its
# peaks at -1 dBFS, so the gain never clips. Kokoro on its own speaks about 6 dB quieter.
SPEECH_DB = -16.0
LIMIT = 0.891  # -1 dBFS
MODEL_DIR = Path.home() / ".cache" / "kokoro"
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")

# Written as on screen -> spoken (checked against Kokoro's phonemes). Longest first, so
# "AE form" wins over "AE". Kokoro reads capitals such as AE, AI and DM as letters, but
# EDC, CEC and UAT as words unless spelled, and "ay" as "eye".
SPOKEN: dict[str, str] = {
    "Download .xlsx": "Download, dot X L S X",
    ".xlsx": " dot X L S X",
    "CEC": "C E C",
    "DM": "D M",
    "EDC": "E D C",
    "ID": "I D",
    "PDF": "P D F",
    "UAT": "U.A.T.",
    "ZIP": "zip",
    "OK": "okay",
}
LETTERS = {"AE", "AI"}  # left in capitals on purpose: Kokoro spells them
DIGITS = "zero one two three four five six seven eight nine".split()
CASE_ID = re.compile(r"\b([A-Z]+)(\d{2})-(\d{3,4})\b")  # DEMO01-0001
NUMBER = re.compile(r"\b\d{3,}\b")  # site 101, said digit by digit


def digits(s: str) -> str:
    return " ".join(DIGITS[int(c)] for c in s)


def spoken(text: str) -> str:
    """The text as the voice should read it."""
    out = CASE_ID.sub(lambda m: f"{m[1].lower()} {digits(m[2])}, {digits(m[3])}", text)
    for written in sorted(SPOKEN, key=len, reverse=True):
        pattern = re.escape(written)
        if written[0].isalnum():
            pattern = r"\b" + pattern
        if written[-1].isalnum():
            pattern += r"\b"
        out = re.sub(pattern, SPOKEN[written], out)
    return NUMBER.sub(lambda m: digits(m[0]), out)


def unspelled(text: str) -> list[str]:
    """Words the voice would still guess at: all capitals, or letters mixed with digits."""
    words = re.findall(r"[A-Za-z0-9.]+", spoken(text))
    return [
        w
        for w in words
        if (len(w) > 1 and w.isupper() and w.isalpha() and w not in LETTERS)
        or (re.search(r"\d", w) and re.search(r"[A-Za-z]", w))
    ]


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def voice() -> str:
    return f"Kokoro {VOICE}"


def length(path: Path) -> float:
    info = subprocess.run(["afinfo", str(path)], capture_output=True, text=True, check=True)  # noqa: S603, S607
    m = re.search(r"estimated duration: ([\d.]+)", info.stdout)
    if not m:
        raise RuntimeError(f"no duration for {path}")
    return float(m[1])


_LOCK = threading.Lock()


@cache
def _model() -> Any:
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        raise SystemExit(
            "Kokoro is not installed in this environment: run the command as "
            "`uv run --group videos python -m scripts.videos.make_video ...`"
        ) from None
    files = [MODEL_DIR / f for f in MODEL_FILES]
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        raise SystemExit(
            f"Kokoro's model files are missing from {MODEL_DIR}: {', '.join(missing)} "
            "(scripts/videos/README.md says where to get them)"
        )
    return Kokoro(str(files[0]), str(files[1]))


def speech_db(samples: Any, rate: int) -> float:
    """RMS level in dBFS of the speech in `samples`: 20 ms frames quieter than -45 dBFS
    (the pauses) are left out."""
    import numpy as np

    n = int(rate * 0.02)
    frames = samples[: len(samples) // n * n].reshape(-1, n).astype(np.float64)
    power = (frames**2).mean(axis=1)
    active = power[power > 10 ** (-45 / 10)]
    return float(10 * np.log10(active.mean())) if active.size else -120.0


def render(text: str, out: Path, *, voice_name: str | None = None) -> float:
    """Speak `text` (as written) into `out` (16-bit AIFF): each sentence, PAUSE_MS of
    silence between them, brought to SPEECH_DB and limited. Returns its length in seconds."""
    import numpy as np

    model = _model()
    parts: list[Any] = []
    rate = 24000
    with _LOCK:  # one model, one sentence at a time
        for s in sentences(text):
            samples, rate = model.create(spoken(s), voice=voice_name or VOICE, speed=SPEED,
                                         lang="en-us")  # fmt: skip
            if parts:
                parts.append(np.zeros(int(rate * PAUSE_MS / 1000), dtype=np.float32))
            parts.append(samples)
    audio = np.concatenate(parts)
    gain_db = SPEECH_DB - speech_db(audio, rate)
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    gain = f"volume={gain_db:.2f}dB,alimiter=limit={LIMIT}:level=false:latency=true"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav),  # noqa: S607
         "-af", gain, "-c:a", "pcm_s16be", str(out)],
        check=True,
    )  # fmt: skip
    wav.unlink()
    return length(out)
