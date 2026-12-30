"""Chain verification and state rebuild, shared by tools/verify_log.py and
tools/rebuild_state.py (mvp-spec.md §4.4, MNF-04/05)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from adjud.chain import ChainedLog, check_chain
from adjud.events import file_refs, sha256_bytes
from adjud.paths import DataPaths
from adjud.store import intake_log, write_atomic
from adjud.workflow import TransitionRefused, replay


@dataclass
class VerifyReport:
    log: Path
    records: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify_case_log(case_dir: Path) -> VerifyReport:
    """Chain, case id on every line, workflow replay, and every referenced file."""
    log = ChainedLog(case_dir / "events.jsonl")
    check = check_chain(log, expect={"case": case_dir.name})
    report = VerifyReport(log=log.path, records=check.records, problems=list(check.problems))
    if not check.ok:
        return report
    records = log.records()
    for i, rec in enumerate(records, start=1):
        for ref in file_refs(rec.get("data")):
            path = case_dir / ref["path"]
            if not path.exists():
                report.problems.append(f"line {i}: referenced file missing: {ref['path']}")
            elif sha256_bytes(path.read_bytes()) != ref["sha256"]:
                report.problems.append(f"line {i}: referenced file changed: {ref['path']}")
    try:
        replay(records)
    except TransitionRefused as exc:
        report.problems.append(f"workflow replay failed: {exc}")
    return report


def case_dirs(paths: DataPaths) -> list[Path]:
    if not paths.cases.exists():
        return []
    return sorted(p for p in paths.cases.iterdir() if (p / "events.jsonl").exists())


def verify_all(paths: DataPaths) -> list[VerifyReport]:
    reports = [verify_case_log(d) for d in case_dirs(paths)]
    # history: the Slack app's logs from before it was removed (P-73), still verified
    slack = ChainedLog(paths.root / "slack" / "actions.jsonl")
    talks = ChainedLog(paths.root / "slack" / "conversations.jsonl")
    ledger = ChainedLog(paths.ai / "usage.jsonl")
    register = ChainedLog(paths.root / "studies" / "studies.jsonl")  # studies (P-67)
    teams = ChainedLog(paths.root / "teams" / "conversations.jsonl")  # Teams Agent (P-71)
    teams_done = ChainedLog(paths.root / "teams" / "actions.jsonl")
    downloads = ChainedLog(paths.root / "reports" / "downloads.jsonl")  # reports (P-75)
    for chained in (intake_log(paths), ledger, slack, talks, register, teams, teams_done,
                    downloads):  # fmt: skip
        if chained.path.exists():
            check = check_chain(chained)
            report = VerifyReport(chained.path, check.records, list(check.problems))
            if chained is ledger and check.ok:
                report.problems.extend(_ledger_call_problems(paths, ledger))
            reports.append(report)
    reports.extend(
        verify_forms_log(log) for log in sorted((paths.root / "forms").glob("*/forms.jsonl"))
    )
    # each study's configuration (P-69): the same shape, files relative to its folder
    reports.extend(
        verify_forms_log(log) for log in sorted((paths.root / "studies").glob("*/config.jsonl"))
    )
    return reports


def verify_forms_log(path: Path) -> VerifyReport:
    """A study's AE forms log (P-62): the chain, and every draft and version file it
    references, relative to the study's forms folder."""
    log = ChainedLog(path)
    check = check_chain(log)
    report = VerifyReport(log=path, records=check.records, problems=list(check.problems))
    if not check.ok:
        return report
    for i, rec in enumerate(log.records(), start=1):
        for ref in file_refs(rec.get("data")):
            file = path.parent / ref["path"]
            if not file.exists():
                report.problems.append(f"line {i}: referenced file missing: {ref['path']}")
            elif sha256_bytes(file.read_bytes()) != ref["sha256"]:
                report.problems.append(f"line {i}: referenced file changed: {ref['path']}")
    return report


def _ledger_call_problems(paths: DataPaths, ledger: ChainedLog) -> list[str]:
    """Calls about no case (the Agent's turns, P-58) are referenced from the ledger by their
    path in the data folder and SHA-256; each must exist unchanged."""
    problems = []
    for i, rec in enumerate(ledger.records(), start=1):
        ref = rec.get("call")
        if not ref:
            continue
        path = paths.root / ref["path"]
        if not path.exists():
            problems.append(f"line {i}: referenced file missing: {ref['path']}")
        elif sha256_bytes(path.read_bytes()) != ref["sha256"]:
            problems.append(f"line {i}: referenced file changed: {ref['path']}")
    return problems


@dataclass
class RebuildResult:
    case_id: str
    changed: bool  # True if the existing case.json differed (or was missing)


def rebuild_all(paths: DataPaths, *, write: bool = True) -> list[RebuildResult]:
    """Replay every case log into case.json. With write=False, only compare."""
    results = []
    for folder in case_dirs(paths):
        expected = replay(ChainedLog(folder / "events.jsonl").records()).to_json().encode()
        cache = folder / "case.json"
        changed = not cache.exists() or cache.read_bytes() != expected
        if write and changed:
            write_atomic(cache, expected, overwrite=True)
        results.append(RebuildResult(case_id=folder.name, changed=changed))
    return results
