"""The mock EDC: CSV files that stand in for the study database."""

from __future__ import annotations

import csv
from pathlib import Path


def _load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


TABLES = ("demographics", "medical_history", "conmeds", "labs", "ae")


def stamp(edc_dir: Path) -> tuple[tuple[str, int, int], ...]:
    """Each table's name, change time and size: different once any table is rewritten."""
    out = []
    for t in TABLES:
        st = (Path(edc_dir) / f"{t}.csv").stat()
        out.append((t, st.st_mtime_ns, st.st_size))
    return tuple(out)


class MockEdc:
    def __init__(self, edc_dir: Path):
        edc_dir = Path(edc_dir)
        self.root = edc_dir
        self.stamp = stamp(edc_dir)
        self.demographics = {r["subject_id"]: r for r in _load(edc_dir / "demographics.csv")}
        self.medical_history = _load(edc_dir / "medical_history.csv")
        self.conmeds = _load(edc_dir / "conmeds.csv")
        self.labs = _load(edc_dir / "labs.csv")
        self.ae = _load(edc_dir / "ae.csv")

    def subject(self, subject_id: str) -> dict[str, str] | None:
        return self.demographics.get(subject_id)
