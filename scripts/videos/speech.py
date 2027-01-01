"""Narration: the voice, how abbreviations are spoken, and one `say` clip per sentence.

Captions show the words as written ("AE form"); the voice gets `spoken()`, where every
abbreviation is spelled so that macOS `say` reads it letter by letter ("ay E form"). A lone
"A" is written "ay" because `say` can read it as the article "uh".
"""

from __future__ import annotations

import re
import subprocess  # noqa: S404 - runs macOS `say` and `afinfo` with fixed arguments
from functools import cache
from pathlib import Path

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
        if (len(w) > 1 and w.isupper() and w.isalpha())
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
def voice() -> str:
    have = installed()
    for v in VOICES:
        if v in have:
            return v
    raise SystemExit(f"None of these voices is installed: {', '.join(VOICES)}")


def render(text: str, out: Path, *, voice_name: str | None = None) -> float:
    """Say `text` (as written) into `out` (.aiff), a pause between its sentences. Returns
    the clip's length in seconds."""
    pause = f" [[slnc {PAUSE_MS}]] "
    words = pause.join(spoken(s) for s in sentences(text))
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["say", "-v", voice_name or voice(), "-r", str(RATE), "-o", str(out), words]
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
