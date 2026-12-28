"""Build the local test zip: adjudication-test-<date>.zip (packaging/local/README.md).

    uv run python packaging/local/build.py              # -> packaging/local/dist/
    uv run python packaging/local/build.py --skip-web   # reuse web/dist as it is

The app's files come from the last commit (`git archive HEAD`), so the zip is exactly a
commit plus the built web app and the uv binaries in packaging/local/vendor/ (never
committed; see the README). The build refuses to run with uncommitted changes in the files
it packs, and it fails if anything in the zip looks like a key, a .env file or a zip.
Nothing is uploaded anywhere.
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = REPO / "packaging" / "local"
DIST = HERE / "dist"
UV_VERSION = "0.12.5"  # the Dockerfile's pin
VENDOR = HERE / "vendor" / f"uv-{UV_VERSION}"
UV_BINARIES = {  # path in the zip: path in vendor/
    "bin/windows/uv.exe": VENDOR / "windows-x86_64" / "uv.exe",
    "bin/macos/uv": VENDOR / "macos-aarch64" / "uv",
}
# What the app needs from the commit (the Dockerfile copies the same, plus the config and kit).
APP_PATHS = [
    "adjud",
    "tools",
    "data/config",
    "data/flow1-testkit",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "LICENSE",
]
ROOT_FILES = [
    "setup.ps1",
    "setup.cmd",
    "setup.sh",
    "start.ps1",
    "start.cmd",
    "start.command",
    "README-TESTERS.md",
]
EXECUTABLE = {"setup.sh", "start.command", "bin/macos/uv"}
KEY_RE = re.compile(rb"sk-ant-[a-z]+\d+-[A-Za-z0-9_\-]{20,}")
FORBIDDEN_NAMES = re.compile(r"(^|/)(\.env(\..*)?|api_key\.txt|.*\.zip|.*\.pem|.*\.key)$")


class BuildError(Exception):
    pass


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True).stdout  # noqa: S603, S607 (our own git)


def windows_lines(content: bytes) -> bytes:
    """CRLF line ends: cmd.exe can misread a batch file with LF only."""
    return content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def problems(files: dict[str, bytes]) -> list[str]:
    """Anything that must never be in the zip: a key, a .env file, a key file, a zip."""
    found = []
    for name, content in files.items():
        if FORBIDDEN_NAMES.search(name):
            found.append(f"{name}: a file of this kind never goes in the zip")
        if KEY_RE.search(content):
            found.append(f"{name}: holds something that looks like an API key")
    return found


def collect(skip_web: bool) -> dict[str, bytes]:
    dirty = git("status", "--porcelain", "--", *APP_PATHS, "packaging/local").decode().strip()
    if dirty:
        raise BuildError(f"Commit these first, so the zip matches a commit:\n{dirty}")
    if not skip_web:
        web = REPO / "web"
        if not (web / "node_modules").exists():
            subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web, check=True)  # noqa: S607
        subprocess.run(["npm", "run", "build"], cwd=web, check=True)  # noqa: S607
    if not (REPO / "web" / "dist" / "index.html").exists():
        raise BuildError("web/dist is not built: run without --skip-web.")
    for path in UV_BINARIES.values():
        if not path.exists():
            raise BuildError(f"Missing {path.relative_to(REPO)}: see packaging/local/README.md.")

    files: dict[str, bytes] = {}
    archive = git("archive", "--format=tar", "HEAD", "--", *APP_PATHS)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for m in tar.getmembers():
            if m.isfile():
                files[f"app/{m.name}"] = tar.extractfile(m).read()  # type: ignore[union-attr]
    for f in (REPO / "web" / "dist").rglob("*"):
        if f.is_file():
            files[f"app/web/dist/{f.relative_to(REPO / 'web' / 'dist').as_posix()}"] = (
                f.read_bytes()
            )
    committed = git("archive", "--format=tar", "HEAD", "--", "packaging/local")
    with tarfile.open(fileobj=io.BytesIO(committed)) as tar:
        local = {
            m.name.removeprefix("packaging/local/"): tar.extractfile(m).read()  # type: ignore[union-attr]
            for m in tar.getmembers()
            if m.isfile()
        }
    files["app/launcher.py"] = local["launcher.py"]
    for name in ROOT_FILES:
        files[name] = windows_lines(local[name]) if name.endswith((".cmd", ".ps1")) else local[name]
    files["config/api_key.template.txt"] = local["config/api_key.template.txt"]
    files["config/settings.txt"] = local["config/settings.txt"]
    for name, path in UV_BINARIES.items():
        files[name] = path.read_bytes()
    commit = git("rev-parse", "--short", "HEAD").decode().strip()
    files["VERSION.txt"] = (
        f"Adjudication local test build\ncommit {commit}\nbuilt "
        f"{date.today().isoformat()}\nuv {UV_VERSION}\n"
    ).encode()
    return files


def write_zip(files: dict[str, bytes], target: Path, top: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp()) / target.name
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{top}/{name}", date_time=(2026, 12, 28, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if name in EXECUTABLE else 0o644
            info.external_attr = (0o100000 | mode) << 16  # a regular file with these permissions
            info.create_system = 3  # Unix, so macOS keeps the permissions
            z.writestr(info, files[name])
    shutil.move(tmp, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-web", action="store_true", help="reuse web/dist as it is")
    args = parser.parse_args()
    top = f"adjudication-test-{date.today().isoformat()}"
    try:
        files = collect(args.skip_web)
        found = problems(files)
        if found:
            raise BuildError("Refused, nothing written:\n" + "\n".join(found))
        target = DIST / f"{top}.zip"
        write_zip(files, target, top)
    except (BuildError, subprocess.CalledProcessError) as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"Built {target.relative_to(REPO)}: {target.stat().st_size / 1e6:.1f} MB, "
        f"{len(files)} files. It holds no API key: add config/api_key.txt after extracting."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
