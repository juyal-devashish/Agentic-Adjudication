"""The local test build's launcher: no Docker, one laptop (packaging/local/README.md).

    python launcher.py check            # setup: is the install complete?
    python launcher.py seed [--reset]   # setup: the synthetic pilot study and its people
    python launcher.py start            # the web app and the runner, then the browser

It sits in the zip's `app/` folder, next to `adjud/` and `tools/`; the zip's root holds
`config/`, `logs/` and `sample-documents/`. It starts the same two processes Docker Compose
runs (`python -m adjud.api`, `python -m adjud.runner`), with settings from
`config/settings.txt` and the Claude API key from `config/api_key.txt`. The key goes only
into the environment of those two processes; it is never printed or written anywhere.

Every failure ends with a plain message and a non-zero exit; details go to logs/launcher.log.
"""

from __future__ import annotations

import argparse
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
CONFIG = ROOT / "config"
LOGS = ROOT / "logs"
DATA = APP / "data"
SAMPLES = ROOT / "sample-documents"
KEY_FILE = CONFIG / "api_key.txt"
SETTINGS_FILE = CONFIG / "settings.txt"
KEY_PREFIX = "sk-ant-"
STUDY = "DEMO01"  # the pilot study a reset loads
READY_SECONDS = 180  # the first start loads the spaCy model

# Settings that would send notices or reach Teams, removed unless the settings ask for them.
NOTICE_ENV = (
    "NOTIFY_CHANNELS",
    "TEAMS_WEBHOOK_URL",
    "CLIENT_ID",
    "CLIENT_SECRET",
    "TENANT_ID",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "EMAIL_TRANSPORT",
    "APP_ENV",
)

log = logging.getLogger("launcher")


class Stop(Exception):
    """A problem the tester can act on: its text is the whole message."""


@dataclass(frozen=True)
class Settings:
    port: int = 8000
    teams: bool = False
    teams_webhook: str = ""


def read_settings(path: Path | None = None) -> Settings:
    """`config/settings.txt`: KEY=value lines, # for comments. A missing file means defaults."""
    path = path or SETTINGS_FILE
    values: dict[str, str] = {}
    if path.exists():
        for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise Stop(f"config/settings.txt, line {n}: expected NAME=value.")
            name, value = (s.strip() for s in line.split("=", 1))
            values[name.upper()] = value
    teams = values.get("TEAMS_NOTIFICATIONS", "off").lower()
    if teams not in ("on", "off"):
        raise Stop("config/settings.txt: TEAMS_NOTIFICATIONS must be on or off.")
    port = values.get("PORT", "8000")
    if not port.isdigit() or not 1024 <= int(port) <= 65535:
        raise Stop("config/settings.txt: PORT must be a number from 1024 to 65535.")
    webhook = values.get("TEAMS_WEBHOOK_URL", "")
    if teams == "on" and not webhook:
        raise Stop(
            "config/settings.txt: TEAMS_NOTIFICATIONS is on, but TEAMS_WEBHOOK_URL is "
            "empty. Set it, or set TEAMS_NOTIFICATIONS=off."
        )
    return Settings(port=int(port), teams=teams == "on", teams_webhook=webhook)


def read_key(path: Path | None = None) -> str:
    """The Claude API key: the first line of `config/api_key.txt` that is not a comment."""
    path = path or KEY_FILE
    if not path.exists():
        raise Stop(
            "No Claude API key: the file config/api_key.txt is missing.\n"
            "Copy config/api_key.template.txt to config/api_key.txt, put the key from "
            "the person who shared this folder on its own line, save it and start "
            "again."
        )
    lines = [s.strip() for s in path.read_text(encoding="utf-8-sig").splitlines()]
    keys = [s for s in lines if s and not s.startswith("#")]
    if not keys:
        raise Stop(
            "config/api_key.txt has no key in it. Put the key on its own line, save "
            "the file and start again."
        )
    key = keys[0]
    if "REPLACE" in key:
        raise Stop(
            "config/api_key.txt still holds the template's placeholder. Replace that "
            "line with the key, save the file and start again."
        )
    if not key.startswith(KEY_PREFIX) or any(c.isspace() for c in key) or len(key) < 40:
        raise Stop(
            f"config/api_key.txt does not hold a Claude API key (it should start with "
            f"{KEY_PREFIX}). Check it was pasted whole, on one line."
        )
    return key


def app_env(settings: Settings, key: str, base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment of the web app and the runner."""
    env = dict(os.environ if base is None else base)
    for name in NOTICE_ENV:
        env.pop(name, None)
    env.update(
        {
            "ADJUD_DATA_DIR": str(DATA),
            "ANTHROPIC_API_KEY": key,
            "ADJUD_AI_MODE": "live",
            "APP_BASE_URL": f"http://localhost:{settings.port}",
            "ADJUD_WEB_HOST": "127.0.0.1",  # this computer only: no firewall prompt
            "ADJUD_WEB_PORT": str(settings.port),
            "ADJUD_SESSION_SECRET": secrets.token_urlsafe(32),
            "PYTHONUTF8": "1",  # the code reads its YAML in the platform's default encoding
            "PYTHONUNBUFFERED": "1",
            "NOTIFY_CHANNELS": "console,teams" if settings.teams else "console",
        }
    )
    if settings.teams:
        env["TEAMS_WEBHOOK_URL"] = settings.teams_webhook
    return env


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def tail(path: Path, lines: int = 15) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    return "\n".join("    " + s for s in text)


def seeded() -> bool:
    return (DATA / "studies" / "studies.jsonl").exists()


# -- commands ------------------------------------------------------------------------------
def check() -> None:
    """The install works: the packages import and the language model loads."""
    print("Checking the install (the language model takes a moment) ...")
    os.environ["PYTHONUTF8"] = "1"
    try:
        import pymupdf  # noqa: F401
        import spacy

        spacy.load("en_core_web_lg")
        sys.path.insert(0, str(APP))
        import adjud.api.app  # noqa: F401
        import adjud.runner  # noqa: F401
    except Exception as exc:
        log.exception("install check failed")
        raise Stop(
            f"The install is not complete ({type(exc).__name__}: {exc}). "
            "Run setup again; if it fails again, send logs/setup.log."
        ) from exc
    sys.path.insert(0, str(APP))
    from adjud.deid import ocr

    if ocr.available():
        print("OCR (Tesseract): found, scanned pages are read.")
    else:
        print(
            "OCR (Tesseract): not installed. Text PDFs and spreadsheets work; scanned pages "
            "and photos are blocked as 'cannot verify'."
        )
    print("Install check passed.")


def seed(reset: bool) -> None:
    """The synthetic pilot study, its people and its import file, once (or again with --reset)."""
    if seeded() and not reset:
        print("Test data already loaded: kept as it is.")
        return
    print("Loading the synthetic pilot study (Demo Study, DEMO01) ...")
    env = {**os.environ, "ADJUD_DATA_DIR": str(DATA), "PYTHONUTF8": "1"}
    for name in NOTICE_ENV:
        env.pop(name, None)
    with open(LOGS / "setup.log", "a", encoding="utf-8") as out:
        done = subprocess.run(
            [sys.executable, "-m", "tools.reset_demo", "--preload"],
            cwd=APP,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if done.returncode != 0:
        raise Stop("Loading the test data failed. Send logs/setup.log.")
    if SAMPLES.exists():
        shutil.rmtree(SAMPLES)
    shutil.copytree(DATA / "demo_uploads", SAMPLES)
    print(f"Test data loaded. Sample documents to upload: {SAMPLES}")


def start() -> int:
    settings = read_settings()
    key = read_key()
    if not seeded():
        raise Stop("The test data is not loaded yet. Run setup first.")
    if not port_free(settings.port):
        raise Stop(
            f"Port {settings.port} is already in use on this computer: the app may "
            "already be running in another window. Close it, or set another PORT in "
            "config/settings.txt."
        )
    env = app_env(settings, key)
    url = f"http://localhost:{settings.port}"
    procs: dict[str, subprocess.Popen] = {}
    files = []
    try:
        for name, module in (("web", "adjud.api"), ("runner", "adjud.runner")):
            out = open(LOGS / f"{name}.log", "a", encoding="utf-8")  # noqa: SIM115
            out.write(f"\n--- started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            out.flush()
            files.append(out)
            procs[name] = subprocess.Popen(  # noqa: S603 (our own modules)
                [sys.executable, "-m", module],
                cwd=APP,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        print("Starting the app (the first start can take a minute) ...")
        deadline = time.monotonic() + READY_SECONDS
        while not _answers(url):
            _all_running(procs)
            if time.monotonic() > deadline:
                raise Stop(
                    f"The app did not answer within {READY_SECONDS} seconds. Send logs/web.log."
                )
            time.sleep(1)
        print(f"\nThe app is running: {url}")
        print("Sign in as any synthetic person; the password is: demo")
        print("Keep this window open while you test. To stop, close it or press Ctrl+C.\n")
        webbrowser.open(url)
        while True:
            _all_running(procs)
            time.sleep(2)
    except KeyboardInterrupt:
        print("\nStopping ...")
        return 0
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
        for p in procs.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        for f in files:
            f.close()


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/session/people", timeout=2):  # noqa: S310
            return True
    except OSError:
        return False


def _all_running(procs: dict[str, subprocess.Popen]) -> None:
    for name, p in procs.items():
        if p.poll() is not None:
            raise Stop(
                f"The {name} process stopped (exit code {p.returncode}). The last lines "
                f"of logs/{name}.log:\n{tail(LOGS / f'{name}.log')}\n"
                f"Send logs/{name}.log with your report."
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Adjudication local test build")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    s = sub.add_parser("seed")
    s.add_argument("--reset", action="store_true", help="wipe the test data and load it again")
    sub.add_parser("start")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]  # each line at once
    LOGS.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=LOGS / "launcher.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    try:
        if args.command == "check":
            check()
        elif args.command == "seed":
            seed(args.reset)
        else:
            return start()
        return 0
    except Stop as exc:
        log.info("stopped: %s", str(exc).splitlines()[0])
        print(f"\nPROBLEM: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        log.error("unexpected failure\n%s", traceback.format_exc())
        print(
            f"\nPROBLEM: something unexpected went wrong ({type(exc).__name__}). "
            "Send logs/launcher.log with your report.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
