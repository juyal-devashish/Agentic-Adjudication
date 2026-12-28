"""The local test build (packaging/local): the key file, the settings, the processes'
environment and the zip's refusals. No network, no processes started."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

LOCAL = Path(__file__).resolve().parents[1] / "packaging" / "local"
FAKE_KEY = "sk-ant-" + "test01-" + "a" * 40  # built here, so no key-like literal in the repo


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"local_{name}", LOCAL / f"{name}.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[spec.name] = module  # type: ignore[union-attr]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


launcher = load("launcher")
build = load("build")


def test_a_missing_key_file_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(launcher.Stop, match="api_key.template.txt"):
        launcher.read_key(tmp_path / "api_key.txt")


@pytest.mark.parametrize(
    ("content", "words"),
    [
        ("# only a comment\n\n", "has no key"),
        ("sk-ant-REPLACE-WITH-THE-KEY\n", "placeholder"),
        ("not-a-key-but-long-enough-to-pass-the-length-check-0123456789\n", "start with"),
        (FAKE_KEY[:20] + " " + FAKE_KEY[20:] + "\n", "one line"),
    ],
)
def test_a_wrong_key_file_is_refused_in_plain_words(tmp_path: Path, content: str, words: str):
    f = tmp_path / "api_key.txt"
    f.write_text(content)
    with pytest.raises(launcher.Stop, match=words):
        launcher.read_key(f)


def test_the_key_is_the_first_line_that_is_not_a_comment(tmp_path: Path) -> None:
    f = tmp_path / "api_key.txt"
    f.write_text("﻿# the key\n\n  " + FAKE_KEY + "  \n")  # Notepad's BOM, stray spaces
    assert launcher.read_key(f) == FAKE_KEY


def test_the_template_is_refused_as_a_key(tmp_path: Path) -> None:
    f = tmp_path / "api_key.txt"
    f.write_bytes((LOCAL / "config" / "api_key.template.txt").read_bytes())
    with pytest.raises(launcher.Stop, match="placeholder"):
        launcher.read_key(f)


def test_start_without_a_key_stops_with_a_message_and_starts_nothing(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(launcher, "KEY_FILE", tmp_path / "config" / "api_key.txt")
    monkeypatch.setattr(launcher, "LOGS", tmp_path / "logs")
    started = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *a, **k: started.append(a))
    assert launcher.main(["start"]) == 2
    err = capsys.readouterr().err
    assert "PROBLEM: No Claude API key" in err and "Traceback" not in err
    assert started == []


def test_the_shipped_settings_keep_teams_off() -> None:
    s = launcher.read_settings(LOCAL / "config" / "settings.txt")
    assert (s.teams, s.port) == (False, 8000)


def test_teams_on_needs_a_webhook_and_a_bad_port_is_refused(tmp_path: Path) -> None:
    f = tmp_path / "settings.txt"
    f.write_text("TEAMS_NOTIFICATIONS=on\n")
    with pytest.raises(launcher.Stop, match="TEAMS_WEBHOOK_URL"):
        launcher.read_settings(f)
    f.write_text("PORT=80\n")
    with pytest.raises(launcher.Stop, match="PORT"):
        launcher.read_settings(f)
    f.write_text("TEAMS_NOTIFICATIONS=maybe\n")
    with pytest.raises(launcher.Stop, match="on or off"):
        launcher.read_settings(f)


def test_with_teams_off_no_notice_setting_reaches_the_app() -> None:
    inherited = {
        "PATH": "/bin",
        "CLIENT_ID": "x",
        "TEAMS_WEBHOOK_URL": "https://example.test",
        "NOTIFY_CHANNELS": "teams,email",
        "SMTP_HOST": "smtp.example.test",
    }
    env = launcher.app_env(launcher.Settings(), FAKE_KEY, base=inherited)
    assert env["NOTIFY_CHANNELS"] == "console"
    assert not {"CLIENT_ID", "TEAMS_WEBHOOK_URL", "SMTP_HOST"} & env.keys()
    assert env["ANTHROPIC_API_KEY"] == FAKE_KEY and env["ADJUD_AI_MODE"] == "live"
    assert env["ADJUD_WEB_HOST"] == "127.0.0.1" and env["PYTHONUTF8"] == "1"
    assert env["PATH"] == "/bin"


def test_with_teams_on_the_webhook_is_the_only_teams_setting() -> None:
    s = launcher.Settings(teams=True, teams_webhook="https://example.test/hook")
    env = launcher.app_env(s, FAKE_KEY, base={"CLIENT_ID": "x"})
    assert env["NOTIFY_CHANNELS"] == "console,teams"
    assert env["TEAMS_WEBHOOK_URL"] == "https://example.test/hook" and "CLIENT_ID" not in env


def test_the_build_refuses_keys_and_secret_files() -> None:
    found = build.problems(
        {
            "app/.env": b"X=1",
            "config/api_key.txt": b"",
            "app/data/x.zip": b"",
            "app/adjud/leak.py": b"KEY = '" + FAKE_KEY.encode() + b"'",
            "config/api_key.template.txt": (LOCAL / "config" / "api_key.template.txt").read_bytes(),
            "config/settings.txt": (LOCAL / "config" / "settings.txt").read_bytes(),
        }
    )
    assert [f.split(":")[0] for f in found] == [
        "app/.env",
        "config/api_key.txt",
        "app/data/x.zip",
        "app/adjud/leak.py",
    ]


def test_windows_scripts_get_windows_line_ends() -> None:
    assert build.windows_lines(b"@echo off\nrem x\r\npause\n") == b"@echo off\r\nrem x\r\npause\r\n"
