"""The testers' Docker package (packaging/docker/): Teams off by default, seed data loaded only
into a new volume, the app on this laptop only, and an example settings file with names only."""

from __future__ import annotations

import importlib.util
import re
import zipfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parents[1] / "packaging" / "docker"


def compose() -> dict:
    return yaml.safe_load((HERE / "docker-compose.yml").read_text(encoding="utf-8"))


def test_only_the_app_runs_and_teams_is_off_by_default() -> None:
    services = compose()["services"]
    assert set(services) == {"seed", "web", "runner"}  # no Teams bot, no mailbox
    for name in services:
        assert services[name]["environment"]["NOTIFY_CHANNELS"] == "${NOTIFY_CHANNELS:-console}"


def test_seed_data_loads_only_into_a_new_volume_before_the_app_starts() -> None:
    c = compose()
    script = c["services"]["seed"]["command"][-1]
    guard, reset = script.index("studies/studies.jsonl"), script.index("tools.reset_demo")
    assert script.startswith("if [ -f /app/data/studies/studies.jsonl ]") and guard < reset
    for name in ("web", "runner"):
        assert c["services"][name]["depends_on"] == {
            "seed": {"condition": "service_completed_successfully"}
        }
        assert "test-data:/app/data" in c["services"][name]["volumes"]
    assert "test-data" in c["volumes"]  # so `docker compose down -v` deletes the test data


def test_the_app_listens_on_this_laptop_only() -> None:
    assert compose()["services"]["web"]["ports"] == ["127.0.0.1:${WEB_PORT:-8000}:8000"]


def test_the_example_settings_hold_names_only() -> None:
    lines = (HERE / ".env.example").read_text(encoding="utf-8").splitlines()
    settings = [line for line in lines if line.strip() and not line.startswith("#")]
    assert settings == ["ANTHROPIC_API_KEY="]
    commented = [line for line in lines if re.match(r"# [A-Z_]+=", line)]
    assert commented and all(line.endswith("=") for line in commented)


def build_module():
    spec = importlib.util.spec_from_file_location("tester_build_zip", HERE / "build_zip.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_zip_build_refuses_keys_and_secret_files_but_packs_the_example() -> None:
    build = build_module()
    key = ("sk-ant-" + "test01-" + "a" * 40).encode()  # built here, so no key-like text in git
    found = build.problems(
        {
            ".env": b"x",
            "app/.env.local": b"x",
            "api_key.txt": b"x",
            "old.zip": b"x",
            "notes.md": b"ANTHROPIC_API_KEY=" + key,
            ".env.example": b"ANTHROPIC_API_KEY=\n",
            "README-TESTERS.md": b"Put the key after ANTHROPIC_API_KEY=",
        }
    )
    assert [f.split(":")[0] for f in found] == [
        ".env",
        "app/.env.local",
        "api_key.txt",
        "old.zip",
        "notes.md",
    ]


def test_the_windows_start_file_gets_windows_line_ends() -> None:
    assert build_module().windows_lines(b"a\nb\r\nc\n") == b"a\r\nb\r\nc\r\n"


def test_the_mac_start_file_stays_executable_in_the_zip(tmp_path: Path) -> None:
    build, out = build_module(), tmp_path / "t.zip"
    build.write_zip({"start.command": b"#!/bin/bash\n", "README-TESTERS.md": b"x"}, out, "top")
    modes = {i.filename: i.external_attr >> 16 for i in zipfile.ZipFile(out).infolist()}
    assert modes["top/start.command"] == 0o100755  # a regular file, so macOS keeps the x bit
    assert modes["top/README-TESTERS.md"] == 0o100644
