"""'Pull data from EDC' for the demo (plan step 21, P-34; per study, P-69). Not an integration.

The study's EDC settings (its published configuration, adjud/study_config.py) decide:

- **which EDC**: the synthetic EDC (`edc_mock/`, CSV files) for every system in the demo.
  A connected system (Medidata Rave, another API) is a stub: the environment variables its
  settings name must be set (their values are never read or logged here), then the
  synthetic EDC answers in its place. "No connection" refuses: records arrive by file.
- **the field mapping**: an EDC field mapped to an AE form variable is renamed to the
  import column that variable is filled from (`ae.<column>` on the published AE form).
- **when**: on demand (this function), every N minutes or once a day (the runner), or when
  the EDC calls the webhook (adjud/api/routes_edc.py).

A study other than the Demo Study gets its own synthetic subjects the first time it pulls:
the Demo Study's, under the new study's code. The pull reads the mock EDC's AE table,
leaves out the history records the mock keeps only for the earlier-events lookup
(`edc_pull.exclude_ae_id_prefixes` in study.yaml), writes the rest as
`edc_pull_<time>.csv` to the study's inbox and imports it like any other AE file, together
with any file already waiting there (all of them are reported). Intake is idempotent on
(study, subject, AE ID), so pulling again only adds new records and updates changed ones.
"""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from typing import Any

import yaml

from adjud.edc import MockEdc
from adjud.intake import ImportResult, IntakePipeline
from adjud.store import write_atomic
from adjud.studies import LEGACY_STUDY, study_inbox
from adjud.study_config import CONNECTED, EDC_WORDS, EdcIntegration

SYSTEM_PULL = "system:edc_pull"
MOCK_TABLES = ("demographics", "medical_history", "conmeds", "labs", "ae")


class EdcRefused(Exception):
    """The study's EDC settings don't allow this pull; the message says why."""


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _csv(fields: list[str], rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def ensure_synthetic(edc_dir: Path, study: str, source: str = LEGACY_STUDY) -> bool:
    """Give `study` synthetic subjects in the mock EDC if it has none: a copy of `source`'s,
    under the new code (subject DEMO01-101-0001 becomes CARD02-101-0001; same sites, same
    synthetic values). True if it added them."""
    _, demo = _read(edc_dir / "demographics.csv")
    if study == source or any(r["subject_id"].startswith(f"{study}-") for r in demo):
        return False
    for table in MOCK_TABLES:
        path = edc_dir / f"{table}.csv"
        fields, rows = _read(path)
        copies = []
        for r in rows:
            if not r["subject_id"].startswith(f"{source}-"):
                continue
            c = {**r, "subject_id": study + r["subject_id"].removeprefix(source)}
            if "study_id" in c:
                c["study_id"] = study
            copies.append(c)
        write_atomic(path, _csv(fields, rows + copies).encode(), overwrite=True)
    return True


def column_map(pipe: IntakePipeline, edc: EdcIntegration) -> dict[str, str]:
    """EDC field -> import column, through the AE form variable it is mapped to."""
    from adjud.form_store import FormStore

    in_use = FormStore(pipe.paths, pipe.study).in_use("ae")
    sections = in_use[1]["form"]["sections"] if in_use else []
    sources = {f["id"]: (f.get("source") or "") for s in sections for f in s["fields"]}
    out = {}
    for edc_field, variable in edc.field_map.items():
        source = sources.get(variable, "")
        if source.startswith("ae."):
            out[edc_field] = source.removeprefix("ae.")
    return out


def check_connection(edc: EdcIntegration, env: dict[str, str] | None = None) -> None:
    """Refuse a pull the settings don't allow; for a connected system, name (never show)
    the environment variables that are not set."""
    env = dict(os.environ) if env is None else env
    if edc.system == "file_only":
        raise EdcRefused("This study has no EDC connection: AE records arrive by file upload.")
    if edc.system in CONNECTED:
        names = [n for n in (edc.url_env, edc.user_env, edc.secret_env) if n]
        unset = [n for n in names if not env.get(n)]
        if not names or unset:
            raise EdcRefused(f"{EDC_WORDS[edc.system]} is not connected: set "
                             f"{', '.join(unset) or 'its connection settings'} in the "
                             "environment (.env).")  # fmt: skip


def pull(pipe: IntakePipeline, actor: str, env: dict[str, str] | None = None) -> list[ImportResult]:
    paths = pipe.paths
    edc = pipe.config.current().edc
    check_connection(edc, env)
    if ensure_synthetic(pipe.edc.root, pipe.study):
        pipe.edc = MockEdc(pipe.edc.root)  # read again, with the new subjects
    study_cfg = yaml.safe_load((pipe.study_dir / "study.yaml").read_text())
    skip = tuple((study_cfg.get("edc_pull") or {}).get("exclude_ae_id_prefixes") or [])
    fields, all_rows = _read(pipe.edc.root / "ae.csv")
    rows = [r for r in all_rows if r["study_id"] == pipe.study and not r["ae_id"].startswith(skip)]
    rename = column_map(pipe, edc)
    if rename:
        fields = [rename.get(f, f) for f in fields]
        rows = [{rename.get(k, k): v for k, v in r.items()} for r in rows]
    inbox, processed = study_inbox(paths, pipe.study)
    stamp = pipe.clock().strftime("%Y%m%dT%H%M%S")
    name, n = f"edc_pull_{stamp}.csv", 1
    while True:  # another pull in the same second may still have its file in the inbox
        try:
            write_atomic(inbox / name, _csv(fields, rows).encode(), overwrite=False)
            break
        except FileExistsError:
            n += 1
            name = f"edc_pull_{stamp}-{n}.csv"
    # Imports the whole inbox, so files queued before the pull are imported too: report
    # every one, not only the pull's own file, so no case or rejection goes unmentioned.
    return pipe.process_inbox(inbox, processed, actor=actor)
