"""Narration: the voice, how abbreviations are spoken, and one clip per caption.

Two engines: Kokoro, a neural voice run locally (the default; see README.md), and
macOS `say` (`--voice say`). Captions show the words as written ("AE form"); the
voice gets `spoken()`, where every abbreviation is spelled so that the engine reads it
letter by letter. For `say` that is "ay E form", since `say` can read a lone "A" as the
article "uh"; Kokoro reads "AE" as letters but "ay" as "eye", so it has its own table.
"""

from __future__ import annotations

import re
import subprocess  # noqa: S404 - runs macOS `say`, `afinfo` and ffmpeg with fixed arguments
import threading
import wave
from functools import cache
from pathlib import Path
from typing import Any

ENGINES = ("say", "kokoro")
engine = "kokoro"  # set by make_video's --voice

# The most natural voice first. Premium and Enhanced voices are a free download: System
# Settings > Accessibility > Spoken Content > System voice > Manage Voices. The first one
# installed is used, so downloading one and running the pipeline again is enough.
VOICES = [
    "Ava (Premium)",
    "Zoe (Premium)",
    "Evan (Premium)",
    "Ava (Enhanced)",
    "Samantha (Enhanced)",
    "Zoe (Enhanced)",
    "Samantha (English (US))",
    "Samantha",
]
RATE = 160  # words per minute; `say` speaks about 180 by default
PAUSE_MS = 700  # the silence after every sentence

# Written as on screen -> spoken letter by letter. Longest first, so "AE form" wins over "AE".
SPOKEN: dict[str, str] = {
    "Adjudicator A": "Adjudicator ay",
    "Download .xlsx": "Download, dot X L S X",
    ".xlsx": " dot X L S X",
    "AEs": "ay Ees",
    "AE": "ay E",
    "AI": "ay I",
    "CEC": "C E C",
    "DM": "D M",
    "EDC": "E D C",
    "ID": "I D",
    "PDF": "P D F",
    "UAT": "U ay T",
    "ZIP": "zip",
    "OK": "okay",
}

# Kokoro (checked against its phonemes): capitals such as AE, AI and DM come out as letters,
# "ay" comes out as "eye", and EDC, CEC and UAT as words unless spelled.
KOKORO_SPOKEN: dict[str, str] = {
    **SPOKEN,
    "Adjudicator A": "Adjudicator A",
    "AEs": "AEs",
    "AE": "AE",
    "AI": "AI",
    "UAT": "U.A.T.",
}
KOKORO_LETTERS = {"AE", "AI"}  # left in capitals on purpose: Kokoro spells them
KOKORO_VOICE = "af_heart"  # the best-rated English voice in Kokoro's list
KOKORO_SPEED = 1.0  # about 155 words a minute, close to RATE
# Kokoro speaks about 6 dB quieter than `say`. Each clip's speech (pauses left out) is
# raised to this RMS level, as loud as `say` measures, and a limiter keeps its peaks at
# -1 dBFS, so the gain never clips.
KOKORO_SPEECH_DB = -16.0
LIMIT = 0.891  # -1 dBFS
KOKORO_DIR = Path.home() / ".cache" / "kokoro"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
DIGITS = "zero one two three four five six seven eight nine".split()
CASE_ID = re.compile(r"\b([A-Z]+)(\d{2})-(\d{3,4})\b")  # DEMO01-0001
NUMBER = re.compile(r"\b\d{3,}\b")  # site 101, said digit by digit


def digits(s: str) -> str:
    return " ".join(DIGITS[int(c)] for c in s)


def table() -> dict[str, str]:
    """Written -> spoken, for the engine in use."""
    return KOKORO_SPOKEN if engine == "kokoro" else SPOKEN


def spoken(text: str) -> str:
    """The text as the voice should read it."""
    out = CASE_ID.sub(lambda m: f"{m[1].lower()} {digits(m[2])}, {digits(m[3])}", text)
    spelled = table()
    for written in sorted(spelled, key=len, reverse=True):
        pattern = re.escape(written)
        if written[0].isalnum():
            pattern = r"\b" + pattern
        if written[-1].isalnum():
            pattern += r"\b"
        out = re.sub(pattern, spelled[written], out)
    return NUMBER.sub(lambda m: digits(m[0]), out)


def unspelled(text: str) -> list[str]:
    """Words the voice would still guess at: all capitals, or letters mixed with digits."""
    words = re.findall(r"[A-Za-z0-9.]+", spoken(text))
    letters = KOKORO_LETTERS if engine == "kokoro" else set()
    return [
        w
        for w in words
        if (len(w) > 1 and w.isupper() and w.isalpha() and w not in letters)
        or (re.search(r"\d", w) and re.search(r"[A-Za-z]", w))
    ]


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


@cache
def installed() -> list[str]:
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, check=True)  # noqa: S603, S607
    # "Samantha (English (US)) en_US    # Hello! ...": the name is what comes before the locale
    found = (
        re.match(r"^(.+?)\s+[a-z]{2,3}_[A-Za-z0-9]+\s+#", line) for line in out.stdout.splitlines()
    )
    return [m[1] for m in found if m]


@cache
def _say_voice() -> str:
    have = installed()
    for v in VOICES:
        if v in have:
            return v
    raise SystemExit(f"None of these voices is installed: {', '.join(VOICES)}")


def voice() -> str:
    return f"Kokoro {KOKORO_VOICE}" if engine == "kokoro" else _say_voice()


def render(text: str, out: Path, *, voice_name: str | None = None) -> float:
    """Say `text` (as written) into `out` (.aiff), a pause between its sentences. Returns
    the clip's length in seconds."""
    if engine == "kokoro":
        return _kokoro(text, out, voice_name or KOKORO_VOICE)
    pause = f" [[slnc {PAUSE_MS}]] "
    words = pause.join(spoken(s) for s in sentences(text))
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["say", "-v", voice_name or _say_voice(), "-r", str(RATE), "-o", str(out), words]
    for attempt in range(3):  # `say` now and then hangs when several run at once
        try:
            subprocess.run(cmd, check=True, timeout=60)  # noqa: S603
            return length(out)
        except subprocess.TimeoutExpired:
            out.unlink(missing_ok=True)
            if attempt == 2:
                raise
    raise AssertionError("unreachable")


def length(path: Path) -> float:
    info = subprocess.run(["afinfo", str(path)], capture_output=True, text=True, check=True)  # noqa: S603, S607
    m = re.search(r"estimated duration: ([\d.]+)", info.stdout)
    if not m:
        raise RuntimeError(f"no duration for {path}")
    return float(m[1])


_KOKORO_LOCK = threading.Lock()


@cache
def _kokoro_model() -> Any:
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        raise SystemExit(
            "Kokoro is not installed in this environment: run the command as "
            "`uv run --group videos python -m scripts.videos.make_video ...`"
        ) from None
    files = [KOKORO_DIR / f for f in KOKORO_FILES]
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        raise SystemExit(
            f"Kokoro's model files are missing from {KOKORO_DIR}: {', '.join(missing)} "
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


def _kokoro(text: str, out: Path, voice_name: str) -> float:
    """Kokoro's clip: each sentence spoken, PAUSE_MS of silence between them, brought to
    KOKORO_SPEECH_DB and limited, as 16-bit AIFF."""
    import numpy as np

    model = _kokoro_model()
    parts: list[Any] = []
    rate = 24000
    with _KOKORO_LOCK:  # one model, one sentence at a time
        for s in sentences(text):
            samples, rate = model.create(spoken(s), voice=voice_name, speed=KOKORO_SPEED,
                                         lang="en-us")  # fmt: skip
            if parts:
                parts.append(np.zeros(int(rate * PAUSE_MS / 1000), dtype=np.float32))
            parts.append(samples)
    audio = np.concatenate(parts)
    gain_db = KOKORO_SPEECH_DB - speech_db(audio, rate)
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
