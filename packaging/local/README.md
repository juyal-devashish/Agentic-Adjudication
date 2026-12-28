# Local test build (no Docker)

A zip that testers extract and run on their own laptop. It is separate from the Docker path
(`Dockerfile`, `docker-compose.yml`), which this folder does not touch. Testers' steps are in
[README-TESTERS.md](README-TESTERS.md); this file is for whoever builds the zip.

**What runs.** `start` runs `launcher.py start`, which starts the same two processes as
Docker Compose (`python -m adjud.api` and `python -m adjud.runner`) on `127.0.0.1`. The
Teams bot and Mailpit are not part of it. Both processes get:
- `ADJUD_AI_MODE=live` and the key from `config/api_key.txt`;
- `NOTIFY_CHANNELS=console`, or `console,teams` when `config/settings.txt` sets
  `TEAMS_NOTIFICATIONS=on` with a webhook;
- `PYTHONUTF8=1`, because the code reads its YAML in the platform's default encoding, which
  is not UTF-8 on Windows.

Setup uses the bundled `uv` to install the uv-managed Python 3.12 and `uv sync --frozen
--no-dev --no-install-project`. It needs internet access to github.com (Python and the spaCy
model) and pypi.org. It then loads the Demo Study with `tools.reset_demo --preload`.

**Build.**
1. Put the uv binaries for version 0.12.5 (the Dockerfile's pin) in `vendor/`, which is never
   committed:
   - `vendor/uv-0.12.5/windows-x86_64/uv.exe`, from `uv-x86_64-pc-windows-msvc.zip` on
     https://github.com/astral-sh/uv/releases/tag/0.12.5. Check the zip against its `.sha256`
     file.
   - `vendor/uv-0.12.5/macos-aarch64/uv`, from `uv-aarch64-apple-darwin.tar.gz`, or a local
     `uv` 0.12.5 on Apple Silicon.
2. Commit your changes, then run `uv run python packaging/local/build.py`. It writes
   `packaging/local/dist/adjudication-test-<date>.zip`, which is ignored by git.
3. Share the zip and, separately, the key. The build refuses any file that looks like a key
   or a `.env` file, so the key never goes in the zip.

**Testers' state.**
- **Python environment:** `%LOCALAPPDATA%\AdjudicationTest\venv` on Windows and
  `~/.adjudication-test/venv` on a Mac, outside the extracted folder. That keeps the path
  short on Windows and out of OneDrive.
- **Test data:** `app/data/` inside the extracted folder.
- **Fresh data:** run `launcher.py seed --reset` with that Python.
