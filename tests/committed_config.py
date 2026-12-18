"""A test's own copy of the committed study config.

Studies created in the app (P-67), for example by `tools.seed_studies` in the live demo,
write a settings folder into the repository's data/config/. Those folders are runtime data,
listed in the demo's study register, so a test copying data/config leaves them out: a test
starts from the committed config whatever the demo on this machine has created.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from adjud.paths import DataPaths
from tools.reset_demo import created_studies

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data" / "config"


def copy_config(dst: Path) -> None:
    created = set(created_studies(DataPaths(ROOT / "data")))

    def runtime(folder: str, names: list[str]) -> list[str]:
        return [n for n in names if Path(folder) == CONFIG and n in created]

    shutil.copytree(CONFIG, dst, ignore=runtime)
