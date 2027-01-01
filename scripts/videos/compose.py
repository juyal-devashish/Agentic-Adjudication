"""Join a role's recordings, narration and captions into one MP4, and check the result.

The app's window stays exactly as recorded; the captions sit in a band added below it, so
they never cover the interface. ffmpeg here has no text filters, so each caption is drawn
as an image (Pillow) and stacked under the picture.
"""

from __future__ import annotations

import json
import re
import subprocess  # noqa: S404 - runs ffmpeg and ffprobe with fixed arguments
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from scripts.videos.recorder import HEIGHT, WIDTH, Take

BAND = 140  # the caption band's height, below the app
FPS = 25
FONT = "/System/Library/Fonts/HelveticaNeue.ttc"
BG, FG, DIM = (22, 33, 62), (255, 255, 255), (170, 182, 210)


def caption(text: str, title: str, out: Path) -> None:
    img = Image.new("RGB", (WIDTH, BAND), BG)
    d = ImageDraw.Draw(img)
    small = ImageFont.truetype(FONT, 19)
    big = ImageFont.truetype(FONT, 30)
    d.text((28, 12), title, font=small, fill=DIM)
    lines = textwrap.wrap(text, width=80)[:2]
    y = 44 if len(lines) == 2 else 62
    for line in lines:
        w = d.textlength(line, font=big)
        d.text(((WIDTH - w) / 2, y), line, font=big, fill=FG)
        y += 40
    img.save(out)


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)  # noqa: S603, S607


def probe(path: Path) -> dict:
    out = subprocess.run(  # noqa: S603
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


def scene_mp4(take: Take, title: str, out: Path) -> None:
    folder = take.video.parent
    length = take.length
    # captions: each beat's caption from its start to the next beat's start
    bounds = [*take.starts, length]
    lines = []
    for j, beat in enumerate(take.scene.beats):
        png = folder / f"cap{j:02d}.png"
        caption(beat.says, f"{title}  |  {take.scene.title}", png)
        lines += [f"file '{png.name}'", f"duration {bounds[j + 1] - bounds[j]:.3f}"]
    lines.append(f"file '{png.name}'")  # the concat demuxer needs the last file twice
    (folder / "captions.txt").write_text("\n".join(lines) + "\n")
    inputs = [
        "-ss",
        f"{take.trim:.3f}",
        "-i",
        str(take.video),
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(folder / "captions.txt"),
    ]
    graph = [
        f"[0:v]trim=duration={length:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"scale={WIDTH}:{HEIGHT},setsar=1[app]",
        f"[1:v]fps={FPS},scale={WIDTH}:{BAND},setsar=1,trim=duration={length:.3f},"
        "setpts=PTS-STARTPTS[band]",
        "[app][band]vstack=inputs=2[v]",
    ]
    mix = []
    for j, ((clip, _secs), start) in enumerate(zip(take.clips, take.starts, strict=True)):
        inputs += ["-i", str(clip)]
        ms = int(start * 1000)
        graph.append(f"[{j + 2}:a]aresample=48000,adelay={ms}:all=1[a{j}]")
        mix.append(f"[a{j}]")
    graph.append(
        f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0,apad,atrim=duration={length:.3f}[a]"
    )
    ffmpeg(
        *inputs,
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(FPS),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out),
    )


def join(parts: list[Path], out: Path) -> None:
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p}'\n" for p in parts))
    ffmpeg(
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(listing),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(out),
    )
    listing.unlink()


def frames_text(video: Path, every: float, folder: Path) -> list[str]:
    """OCR of one frame every `every` seconds: what a viewer can read on screen."""
    import pytesseract

    folder.mkdir(parents=True, exist_ok=True)
    ffmpeg("-i", str(video), "-vf", f"fps=1/{every}", str(folder / "f%04d.png"))
    return [pytesseract.image_to_string(Image.open(f)) for f in sorted(folder.glob("f*.png"))]


def addresses(texts: list[str]) -> list[str]:
    return sorted({m for t in texts for m in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", t)})
