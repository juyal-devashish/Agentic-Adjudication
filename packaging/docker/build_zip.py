"""Build the testers' Docker package: adjudication-testers-<date>.zip in packaging/docker/dist/.

    uv run python packaging/docker/build_zip.py

The zip holds what `docker compose up --build` needs on a tester's laptop: this folder's
compose file, example settings, start files and README at the top, and the app's source with
its study config and the synthetic test kit (the image is built there, so it matches the
laptop's processor and needs no image registry). Every file comes from the last commit
(`git archive HEAD`), so a .env or a key on this machine can't get in; the build also refuses
to run with uncommitted changes in what it packs, and fails if any file looks like a key or a
secrets file. Nothing is uploaded anywhere.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tarfile
import zipfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = REPO / "packaging" / "docker"
DIST = HERE / "dist"
# The image's build context: what the Dockerfile copies, plus the config and kit the seed loads.
APP_PATHS = [
    "Dockerfile",
    ".dockerignore",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "README.md",
    "LICENSE",
    "adjud",
    "tools",
    "web",
    "data/config",
    "data/flow1-testkit",
]
TOP_FILES = [
    "docker-compose.yml",
    ".env.example",
    "start.cmd",
    "start.command",
    "README-TESTERS.md",
]
EXECUTABLE = {"start.command"}
KEY_RE = re.compile(rb"sk-ant-[a-z]+\d+-[A-Za-z0-9_\-]{20,}")
FORBIDDEN_NAMES = re.compile(
    r"(^|/)(\.env(\.(?!example$).*)?|api_key\.txt|.*\.zip|.*\.pem|.*\.key)$"
)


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
            found.append(f"{name}: looks like it holds an API key")
    return found


def committed(paths: list[str]) -> dict[str, bytes]:
    """The files under these paths as in HEAD."""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", "HEAD", *paths))) as tar:
        for member in tar.getmembers():
            if member.isfile():
                f = tar.extractfile(member)
                assert f is not None
                files[member.name] = f.read()
    return files


def collect() -> dict[str, bytes]:
    packed = [*APP_PATHS, "packaging/docker"]
    if git("status", "--porcelain", "--", *packed).strip():
        raise BuildError("commit or stash the changes in the packed files first (git status)")
    files = committed(APP_PATHS)
    ours = committed([f"packaging/docker/{name}" for name in TOP_FILES])
    for name in TOP_FILES:
        content = ours[f"packaging/docker/{name}"]
        files[name] = windows_lines(content) if name.endswith(".cmd") else content
    files["VERSION.txt"] = (
        f"commit {git('rev-parse', '--short', 'HEAD').decode().strip()}\n"
        f"built {date.today().isoformat()}\n"
    ).encode()
    return files


def write_zip(files: dict[str, bytes], out: Path, top: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{top}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3  # unix, so the mode below is kept
            info.external_attr = (
                0o100755 if name in EXECUTABLE else 0o100644
            ) << 16  # regular file
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
        folder = zipfile.ZipInfo(f"{top}/sample-documents/")  # filled on the first start
        folder.external_attr = (0o40755 << 16) | 0x10
        z.writestr(folder, b"")


def main() -> int:
    try:
        files = collect()
        found = problems(files)
        if found:
            raise BuildError("refusing to build:\n  " + "\n  ".join(found))
    except BuildError as e:
        print(f"PROBLEM: {e}", file=sys.stderr)
        return 2
    top = f"adjudication-test-{date.today().isoformat()}"
    out = DIST / f"adjudication-testers-{date.today().isoformat()}.zip"
    write_zip(files, out, top)
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB, {len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
