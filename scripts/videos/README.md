# Training videos

One short video per role, made from the synthetic demo with recorded AI answers (no API
calls, no key needed). Each follows the role's guide in
[docs/user-guide/roles/](../../docs/user-guide/roles/).

## Make a video

From the repository root, on a Mac (the narration uses `say`), with ffmpeg and Tesseract
installed (`brew install ffmpeg tesseract`) and Playwright's browser once
(`uv run playwright install chromium`):

```sh
uv run python -m scripts.videos.make_video committee-chair   # one role
uv run python -m scripts.videos.make_video all               # every role, one after another
```

The roles: `admin`, `database-programmer`, `data-manager`, `site-user`,
`safety-specialist`, `adjudicator`, `cec-coordinator`, `committee-chair`.

Each run takes a few minutes. It builds its own demo folder and starts its own app on port
8310 (`--port` to change), so it never touches `./data` or a demo already running. The MP4 goes
to `~/Movies/Adjudication training videos/` (`--out` to change), outside git.

Two files per role are written here and committed:

- `scripts/<role>.md`: the narration, scene by scene, with what is on screen meanwhile. It is
  written from the same definitions as the video, so the two always match.
  `--scripts` writes these alone, without recording.
- `checklists/<role>.md`: how the video meets each point of the brief (voice, abbreviations,
  pauses, nothing cut off, captions outside the app, no real data, length), with the measured
  values. Lines marked *needs ear* or *needs eye* are for a person to confirm by playing it.

## Listen before you share

```sh
uv run python -m scripts.videos.make_video --samples
```

This writes, to the same output folder, one sentence in three voices and
`pronunciation.aiff`: every abbreviation the narration uses, each in a sentence
(`pronunciation.txt` lists them in order). If one sounds wrong, change its spelling in
`SPOKEN` in [speech.py](speech.py) and make the videos again.

**A better voice.** Only compact voices come with macOS. A Premium or Enhanced voice (for
example *Ava* or *Zoe*) is a free download: System Settings > Accessibility > Spoken Content >
System voice > Manage Voices. Once installed, it is used automatically (the order is `VOICES`
in [speech.py](speech.py)).

**A neural voice: Kokoro.** `--voice kokoro` narrates with Kokoro, an open neural voice
(Kokoro-82M) that runs on the Mac, with no service and no key. It needs two model files,
about 350 MB, once, in `~/.cache/kokoro/` (outside git), and the `kokoro-onnx` package
for that run only:

```sh
mkdir -p ~/.cache/kokoro && cd ~/.cache/kokoro
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  curl -LO "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$f"
done
cd -
uv run --with kokoro-onnx python -m scripts.videos.make_video committee-chair --voice kokoro
uv run --with kokoro-onnx python -m scripts.videos.make_video --samples --voice kokoro
```

Kokoro reads abbreviations differently from `say` ("AE" as letters, "ay" as "eye"), so it
has its own spellings, `KOKORO_SPOKEN` in [speech.py](speech.py), checked against its
phonemes. Its voice is `KOKORO_VOICE` (default `af_heart`); `--samples` also writes
`bf_emma` (British) and `am_michael`. The default voice stays `say`.

## How it works

| File | What it does |
|---|---|
| [roles.py](roles.py) | Each role's video: the steps staged off camera, then the scenes. A scene is a list of beats: one caption and what is shown while it is said |
| [stage.py](stage.py) | The demo: a fresh short demo with the seeded studies, the company e-mail domain masked in its own config; the app and runner with recorded AI answers, notices to the console only and no API key; the steps before the role's own, through the app's API |
| [recorder.py](recorder.py) | Records each scene with Playwright in a fixed 1440x900 window. The pointer moves to each target and outlines it while the sentence is said; the click comes when it ends; a pause follows. Each target and dialog is checked to lie wholly inside the window |
| [speech.py](speech.py) | The voice, the speaking rate (160 words a minute), the pause after every sentence (700 ms), and how each abbreviation is spelled for `say` |
| [compose.py](compose.py) | Joins picture, sound and captions with ffmpeg. The captions are drawn in a band below the app, never over it. Reads sampled frames back (OCR) to list every e-mail address on screen |
| [make_video.py](make_video.py) | The command: build, stage, record, join, check; writes the script and the checklist |

If a screen changes, a run fails at the step whose button or heading it cannot find; change
that beat in [roles.py](roles.py).
