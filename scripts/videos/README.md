# Training videos

One short video per role, made from the synthetic demo with recorded AI answers (no API
calls, no key needed). Each follows the role's guide in
[docs/user-guide/roles/](../../docs/user-guide/roles/).

## Make a video

From the repository root, on a Mac, with ffmpeg and Tesseract installed
(`brew install ffmpeg tesseract`) and, once, Playwright's browser
(`uv run playwright install chromium`) and the voice's model files (below):

```sh
uv run --group videos python -m scripts.videos.make_video committee-chair   # one role
uv run --group videos python -m scripts.videos.make_video all               # every role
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

## The voice

The narration is Kokoro (Kokoro-82M), an open neural voice that runs on the Mac, with no
service and no key. Its package, `kokoro-onnx`, is the `videos` dependency group, pinned in
`uv.lock` and installed only with `--group videos`, never in the app or its image. Its two
model files, about 350 MB, are downloaded once to `~/.cache/kokoro/`, outside git:

```sh
mkdir -p ~/.cache/kokoro && cd ~/.cache/kokoro
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  curl -LO "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$f"
done
shasum -a 256 kokoro-v1.0.onnx voices-v1.0.bin
cd -
```

The checksums of the files the videos were made with:

```text
7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5  kokoro-v1.0.onnx
bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d  voices-v1.0.bin
```

The voice is `KOKORO_VOICE` in [speech.py](speech.py) (`af_heart`). Kokoro speaks about
6 dB quieter than `say`, so each clip's speech is raised to `KOKORO_SPEECH_DB` and a limiter
keeps the peaks at -1 dBFS.

`--voice say` uses macOS `say` instead, with no download. Only compact voices come with
macOS; a Premium or Enhanced one (for example *Ava* or *Zoe*) is a free download (System
Settings > Accessibility > Spoken Content > System voice > Manage Voices) and is then used
automatically (the order is `VOICES` in [speech.py](speech.py)).

## Listen before you share

```sh
uv run --group videos python -m scripts.videos.make_video --samples
```

This writes, to the same output folder, one sentence in three Kokoro voices (`af_heart`,
`bf_emma`, British, and `am_michael`) and `pronunciation - Kokoro.aiff`: every abbreviation
the narration uses, each in a sentence (the `.txt` beside it lists them in order). If one
sounds wrong, change its spelling in `KOKORO_SPOKEN` in [speech.py](speech.py) (`SPOKEN`
for `say`) and make the videos again. Kokoro reads "AE" as letters but "ay" as "eye", and
"EDC" as a word, so its spellings differ from those for `say`.

## How it works

| File | What it does |
|---|---|
| [roles.py](roles.py) | Each role's video: the steps staged off camera, then the scenes. A scene is a list of beats: one caption and what is shown while it is said |
| [stage.py](stage.py) | The demo: a fresh short demo with the seeded studies, the company e-mail domain masked in its own config; the app and runner with recorded AI answers, notices to the console only and no API key; the steps before the role's own, through the app's API |
| [recorder.py](recorder.py) | Records each scene with Playwright in a fixed 1440x900 window. The pointer moves to each target and outlines it while the sentence is said; the click comes when it ends; a pause follows. Each target and dialog is checked to lie wholly inside the window |
| [speech.py](speech.py) | The voice (Kokoro, or `say`), its pace (about 155 words a minute; 160 for `say`), the pause after every sentence (700 ms), Kokoro's loudness, and how each abbreviation is spelled for each voice |
| [compose.py](compose.py) | Joins picture, sound and captions with ffmpeg. The captions are drawn in a band below the app, never over it. Reads sampled frames back (OCR) to list every e-mail address on screen |
| [make_video.py](make_video.py) | The command: build, stage, record, join, check; writes the script and the checklist |

If a screen changes, a run fails at the step whose button or heading it cannot find; change
that beat in [roles.py](roles.py).
