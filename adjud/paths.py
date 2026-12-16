"""Locations of the data folder and its fixed subfolders."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @classmethod
    def from_env(cls) -> DataPaths:
        return cls(Path(os.environ.get("ADJUD_DATA_DIR") or "data").resolve())

    @property
    def config(self) -> Path:
        return self.root / "config"

    def study_config(self, study: str) -> Path:
        return self.config / study

    @property
    def edc_mock(self) -> Path:
        return self.root / "edc_mock"

    @property
    def uploads(self) -> Path:
        """One folder per case for the site's ZIP (plan P-31). ADJUD_UPLOAD_DIR can put it
        elsewhere, e.g. in a OneDrive-synced folder standing in for SharePoint."""
        return Path(os.environ.get("ADJUD_UPLOAD_DIR") or self.root / "uploads")

    @property
    def inbox(self) -> Path:
        return self.root / "inbox"

    def waiting_files(self, inbox: Path | None = None) -> list[Path]:
        """AE files in the import queue (a study's own, P-67), as process_inbox sees them:
        no hidden files and no folders (other studies' queues)."""
        inbox = inbox or self.inbox
        if not inbox.exists():
            return []
        return sorted(f for f in inbox.iterdir() if f.is_file() and not f.name.startswith("."))

    @property
    def processed(self) -> Path:
        return self.root / "processed"

    @property
    def intake(self) -> Path:
        return self.root / "intake"

    @property
    def cases(self) -> Path:
        return self.root / "cases"

    @property
    def outbox(self) -> Path:
        return self.root / "outbox"

    @property
    def edc_exports(self) -> Path:
        """Outcome files for the EDC (Flow 4, P-50); the mock EDC reads them from here."""
        return self.root / "exports" / "edc"

    @property
    def ai(self) -> Path:
        return self.root / "ai"

    @property
    def metrics(self) -> Path:
        return self.root / "metrics"

    @property
    def logs(self) -> Path:
        return self.root / "logs"


REPO_DATA = Path(__file__).resolve().parents[1] / "data"  # the kit, for a demo folder


def seeded_identities_path(root: Path, rel: str | None) -> Path | None:
    """`study.yaml: seeded_identities` (synthetic data only), relative to the data folder;
    a separate demo folder (data/demo, P-57) has no kit of its own, so the repository's
    data folder is tried next. None when neither has it."""
    if not rel:
        return None
    for base in (root, REPO_DATA):
        if (base / rel).exists():
            return base / rel
    return None
