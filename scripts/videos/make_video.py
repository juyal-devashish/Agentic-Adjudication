"""Make a role's training video from the synthetic demo (recorded AI answers, no API calls).

    uv run python -m scripts.videos.make_video committee-chair   # one role
    uv run python -m scripts.videos.make_video all               # every role
    uv run python -m scripts.videos.make_video --scripts         # only the written scripts
    uv run python -m scripts.videos.make_video --samples         # voices and abbreviations

Each run builds its own demo folder and app on a spare port (never ./data), stages the
steps before the role's own, records the role's scenes in a fixed 1440x900 window, speaks
the narration with macOS `say`, and joins it all with ffmpeg: the captions in a band below
the app. The MP4 and its working files go to --out (default ~/Movies/Adjudication training
videos, outside git); the written script and the checklist go to scripts/videos/.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess  # noqa: S404 - git for the commit a video was made from
import time
from pathlib import Path

from scripts.videos import compose, speech
from scripts.videos.recorder import HEIGHT, WIDTH, Take, record
from scripts.videos.roles import ROLES, Role
from scripts.videos.stage import REPO, Demo

HERE = Path(__file__).resolve().parent
OUT = Path.home() / "Movies" / "Adjudication training videos"
MAX_SECONDS, MIN_SECONDS = 180, 60


def written(role: Role) -> str:
    """The narration script: what is said, and what is on screen meanwhile."""
    words = sum(len(b.says.split()) for s in role.scenes for b in s.beats)
    out = [
        f"# Training video: {role.title}",
        "",
        f"Source: the [{role.title} guide](../../../docs/user-guide/roles/{role.guide}.md). "
        f"Made by `uv run python -m scripts.videos.make_video {role.slug}`; this file is "
        f"written from the same scenes, so it matches the video. {words} words.",
        "",
    ]
    for i, scene in enumerate(role.scenes, start=1):
        who = scene.person or "nobody yet (the sign-in page)"
        out += [
            f"## {i}. {scene.title}",
            "",
            f"Signed in as: {who}.",
            "",
            "| Narration | On screen |",
            "|---|---|",
        ]
        for b in scene.beats:
            shown = "; ".join(a.desc for a in b.do) or "(no action)"
            out.append(f"| {b.says} | {shown} |")
        out.append("")
    spelled = sorted(
        {w for w in speech.SPOKEN if any(w in b.says for s in role.scenes for b in s.beats)}
    )
    if spelled:
        out += ["## How abbreviations are spoken", "", "| Written | Spoken |", "|---|---|"]
        out += [f"| {w} | {speech.table()[w].strip()} |" for w in spelled]
        out.append("")
    return "\n".join(out)


def lint(role: Role) -> list[str]:
    return [
        f"{b.says!r}: {w}" for s in role.scenes for b in s.beats for w in speech.unspelled(b.says)
    ]


def make(role: Role, out: Path, port: int) -> Path:
    problems = lint(role)
    if problems:
        raise SystemExit("the voice would guess at these words:\n  " + "\n  ".join(problems))
    work = out / ".work" / role.slug
    demo = Demo(work, port)
    t0 = time.time()
    print(f"[{role.slug}] building the demo in {work}", flush=True)
    demo.build()
    demo.start_app()
    try:
        print(f"[{role.slug}] staging the steps before the role's own", flush=True)
        role.stage(demo)
        print(f"[{role.slug}] recording {len(role.scenes)} scenes", flush=True)
        takes, offset = record(demo, role.scenes, work / "takes")
    finally:
        demo.stop()
    parts = []
    for i, take in enumerate(takes, start=1):
        part = work / f"part{i:02d}.mp4"
        compose.scene_mp4(take, role.title, part)
        parts.append(part)
    mp4 = out / f"{role.slug}.mp4"
    compose.join(parts, mp4)
    checklist = check(role, takes, offset, mp4, work)
    (HERE / "checklists").mkdir(exist_ok=True)
    (HERE / "checklists" / f"{role.slug}.md").write_text(checklist)
    (HERE / "scripts").mkdir(exist_ok=True)
    (HERE / "scripts" / f"{role.slug}.md").write_text(written(role))
    print(f"[{role.slug}] {mp4} in {time.time() - t0:.0f} s", flush=True)
    return mp4


def check(role: Role, takes: list[Take], offset: float, mp4: Path, work: Path) -> str:
    info = compose.probe(mp4)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    seconds = float(info["format"]["duration"])
    size_ok = (v["width"], v["height"]) == (WIDTH, HEIGHT + compose.BAND)
    raw = [compose.probe(t.video)["streams"][0] for t in takes]
    raw_ok = all((r["width"], r["height"]) == (WIDTH, HEIGHT) for r in raw)
    gaps = [
        t.starts[j + 1] - (t.starts[j] + t.clips[j][1])
        for t in takes
        for j in range(len(t.starts) - 1)
    ]
    gaps += [t.length - (t.starts[-1] + t.clips[-1][1]) for t in takes]
    sentences = sum(len(speech.sentences(b.says)) for s in role.scenes for b in s.beats)
    inside = sum(len(t.checks) for t in takes)
    wide = sorted({u for t in takes for u in t.wide})
    seen = compose.addresses(compose.frames_text(mp4, 4, work / "frames"))
    # synthetic addresses end in .example; OCR may clip the last letters ("exampl")
    real = [a for a in seen if not re.search(r"\.exam(p(le?)?)?$", a)]
    domains = sorted({a.split("@")[1] for a in seen})
    spelled = sorted(
        {w for w in speech.SPOKEN if any(w in b.says for s in role.scenes for b in s.beats)}
    )
    commit = subprocess.run(  # noqa: S603
        ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
        cwd=REPO,
        capture_output=True,
        text=True,
    ).stdout.strip()
    ok = "machine-checked, passed"
    fail = "machine-checked, **FAILED**"
    if speech.engine == "kokoro":
        tone = (
            f"Voice *{speech.voice()}* (a neural voice, run locally), speed "
            f"{speech.KOKORO_SPEED}, about 155 words a minute"
        )
    else:
        tone = (
            f"Voice *{speech.voice()}* (the most natural one installed; a Premium or Enhanced "
            f"voice is picked up automatically once downloaded), {speech.RATE} words a minute "
            "(slower than the default of about 180)"
        )
    rows = [
        (
            "Presentation tone, not monotone",
            tone + ", the script written as spoken language.",
            "needs ear",
        ),
        (
            "Abbreviations read letter by letter",
            "Spoken as: "
            + (", ".join(f'{w} as "{speech.table()[w].strip()}"' for w in spelled) or "none used")
            + ". No all-capital or letters-and-digits word is "
            "left for the voice to guess (0 found). Listen to "
            + (
                "`pronunciation - Kokoro.aiff`"
                if speech.engine == "kokoro"
                else "`pronunciation.aiff`"
            )
            + " in the "
            "output folder to confirm each.",
            f"{ok}; needs ear",
        ),
        (
            "A clear pause after every sentence",
            f"{speech.PAUSE_MS} ms of silence after each of the {sentences} sentences (inside a "
            "caption: "
            + (
                "silence added between sentences"
                if speech.engine == "kokoro"
                else f"`[[slnc {speech.PAUSE_MS}]]`"
            )
            + "). Shortest gap measured between captions: "
            f"{min(gaps):.2f} s.",
            ok if min(gaps) >= speech.PAUSE_MS / 1000 - 0.02 else fail,
        ),
        (
            "Nothing cut off",
            f"Every scene recorded in a fixed {WIDTH}x{HEIGHT} window, 1:1 "
            f"({len(raw)} recordings, {'all' if raw_ok else 'NOT all'} {WIDTH}x{HEIGHT}). Each "
            f"of the {inside} things pointed at, and any open window, lay wholly inside it "
            "when acted on. "
            + (
                f"Pages wider than the window: {', '.join(wide)}."
                if wide
                else "No page was wider than the window."
            ),
            (ok if raw_ok and not wide else fail) + "; needs eye",
        ),
        (
            "Captions never cover the interface",
            f"Captions are in a {compose.BAND} px band below the app; the app's "
            f"{WIDTH}x{HEIGHT} picture is never drawn over. Video size {v['width']}x{v['height']}.",
            ok if size_ok else fail,
        ),
        (
            "No real names, e-mails, keys or patient data",
            "Synthetic demo only, company e-mail domain masked in the demo's own config, recorded "
            f"AI answers, no API key. {len(seen)} addresses read on screen (OCR every 4 s), "
            f"every one synthetic (.example) unless listed here: {', '.join(real) or 'none'}. "
            f"Domains seen: {', '.join(domains) or 'none'}.",
            ok if not real else fail,
        ),
        (
            "Picture and sound in step",
            "A page showing its own clock, recorded in the same run, is read back at known "
            f"times: the recording is within {offset:.2f} s of the clock the narration is "
            "placed by.",
            ok if offset <= 0.3 else fail,
        ),
        (
            "1 to 3 minutes",
            f"{seconds:.0f} s.",
            ok if MIN_SECONDS <= seconds <= MAX_SECONDS else fail,
        ),
    ]
    out = [
        f"# Checklist: {role.title} video",
        "",
        f"`{mp4.name}`, {seconds // 60:.0f}:{seconds % 60:02.0f}, {v['width']}x{v['height']}, "
        f"made {time.strftime('%d %b %Y %H:%M')} from commit {commit}. Picture and sound "
        f"in step to within {offset:.2f} s (clock test recorded in the same run).",
        "",
        "| Nirav's point | How the video meets it | Check |",
        "|---|---|---|",
        *[f"| {a} | {b} | {c} |" for a, b, c in rows],
        "",
        "*needs ear* / *needs eye*: play the video to confirm; a machine cannot judge it.",
        "",
    ]
    return "\n".join(out)


# Every abbreviation the narration can use, each in a sentence like the videos' own
PRONUNCIATION = [
    "Open the AE form.",
    "Two AEs were imported.",
    "The AI Suggestion is advice only.",
    "Ask the CEC Coordinator.",
    "The DM assigns the adjudicators.",
    "Records come from the EDC.",
    "Type your user ID.",
    "Each document is a PDF.",
    "Record your results in the UAT workbook.",
    "Drop a ZIP file here.",
    "Click OK.",
    "Click Download .xlsx.",
    "Sign in as Adjudicator A.",
    "Open case DEMO01-0001 at site 101.",
]


def samples(out: Path) -> None:
    """One sentence in three voices, and every abbreviation in a sentence, to listen to."""
    out.mkdir(parents=True, exist_ok=True)
    line = "Open the AE form, check each value, and click Submit the AE form."
    if speech.engine == "kokoro":
        for v in [speech.KOKORO_VOICE, "bf_emma", "am_michael"]:
            speech.render(line, out / f"voice - Kokoro {v}.aiff", voice_name=v)
    else:
        have = speech.installed()
        for prefix in [speech.voice(), "Daniel", "Karen"]:
            v = next((n for n in have if n.startswith(prefix)), None)
            if v:
                speech.render(line, out / f"voice - {v}.aiff", voice_name=v)
    missing = [w for w in speech.SPOKEN if not any(w in s for s in PRONUNCIATION)]
    if missing:
        raise SystemExit(f"add a sentence for {missing} to PRONUNCIATION")
    name = "pronunciation - Kokoro" if speech.engine == "kokoro" else "pronunciation"
    speech.render(" ".join(PRONUNCIATION), out / f"{name}.aiff")
    (out / f"{name}.txt").write_text(
        "What pronunciation.aiff says, in order (written, then as given to the voice):\n\n"
        + "\n".join(f"{s}\n    {speech.spoken(s)}" for s in PRONUNCIATION)
        + "\n"
    )
    print(f"voice samples and {name}.aiff in {out}")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("roles", nargs="*", help=f"all, or any of: {', '.join(ROLES)}")
    p.add_argument("--out", type=Path, default=OUT, help=f"where the MP4s go (default {OUT})")
    p.add_argument("--port", type=int, default=8310, help="the demo app's port (default 8310)")
    p.add_argument("--scripts", action="store_true", help="only write the narration scripts")
    p.add_argument("--samples", action="store_true", help="voice and pronunciation samples")
    p.add_argument("--keep", action="store_true", help="keep the working files")
    p.add_argument(
        "--voice",
        choices=speech.ENGINES,
        default="kokoro",
        help="kokoro (a local neural voice, the default; see README.md) or say (macOS)",
    )
    a = p.parse_args()
    speech.engine = a.voice
    if a.samples:
        samples(a.out)
    names = list(ROLES) if a.roles == ["all"] else a.roles
    unknown = [n for n in names if n not in ROLES]
    if unknown:
        p.error(f"no such role: {', '.join(unknown)}")
    for name in names:
        if a.scripts:
            (HERE / "scripts").mkdir(exist_ok=True)
            (HERE / "scripts" / f"{name}.md").write_text(written(ROLES[name]))
            continue
        make(ROLES[name], a.out, a.port)
        if not a.keep:
            shutil.rmtree(a.out / ".work" / name, ignore_errors=True)


if __name__ == "__main__":
    main()
