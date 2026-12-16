"""CaseStore interface and the file-based implementation (mvp-spec.md §4.4, §4.5).

Rules enforced here:
- one writer per case (file lock around every append);
- an event is appended only if the workflow allows it from the current state;
- files are written first (temp file + atomic link, never overwriting), then the event
  that references them by path and SHA-256;
- case.json is a cache that can always be rebuilt from events.jsonl.

The read-side API (`events`, `list_cases`, `get_json`, `read_log`, `verify_log`, the
intake index) matches the Flow 1 test kit, so its tests run against this package.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from filelock import FileLock, Timeout

from adjud.chain import ChainedLog, Record, check_chain
from adjud.events import Clock, EventDraft, file_refs, sha256_bytes, utc_now
from adjud.paths import DataPaths
from adjud.workflow import CaseState, State, TransitionRefused, next_state, replay

CASE_ID_RE = re.compile(r"^[A-Z0-9]+-\d{4,}$")


class CaseStore(Protocol):
    def create_case(self, case_id: str, first_event: EventDraft) -> Record: ...
    def append_event(self, case_id: str, event: EventDraft) -> Record: ...
    def exclusive(self, case_id: str, name: str) -> Any: ...
    def events(self, case_id: str) -> list[Record]: ...
    def state(self, case_id: str) -> CaseState: ...
    def list_cases(self) -> list[str]: ...
    def put_file(self, case_id: str, rel_path: str, content: bytes) -> str: ...
    def get_file(self, case_id: str, rel_path: str) -> bytes: ...


class CaseExists(Exception):
    pass


class CaseNotFound(Exception):
    pass


class CaseBusy(Exception):
    """Another process holds the case's lock for a long step (see `exclusive`)."""


# --- module-level helpers (kit interface) ----------------------------------------------


def read_log(path: Path) -> list[Record]:
    """All complete records of a chained log (case events or intake evaluations)."""
    return ChainedLog(Path(path)).records()


def verify_log(path: Path) -> tuple[bool, str]:
    """(True, "ok") if the chain verifies, else (False, first problem with its line)."""
    path = Path(path)
    expect = {"case": path.parent.name} if path.name == "events.jsonl" else None
    result = check_chain(ChainedLog(path), expect=expect)
    return (True, "ok") if result.ok else (False, result.problems[0])


def write_atomic(dest: Path, content: bytes, *, overwrite: bool) -> None:
    """Write via a temp file in the same folder. Without `overwrite`, an existing
    destination is never replaced (os.link fails if it exists)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        if overwrite:
            os.replace(tmp, dest)
        else:
            os.link(tmp, dest)  # raises FileExistsError
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def intake_log(paths: DataPaths, clock: Clock = utc_now) -> ChainedLog:
    """The hash-chained log of every evaluated AE record, eligible or not."""
    return ChainedLog(paths.intake / "evaluations.jsonl", clock=clock)


# --- the store ---------------------------------------------------------------------------


@dataclass
class FileCaseStore:
    """The cases of a data folder. With `study`, only that study's cases (P-67): the others
    are not listed and do not exist for it, so code built on a study's store cannot read or
    change another study's case."""

    paths: DataPaths
    clock: Clock = field(default=utc_now)
    study: str | None = None

    @property
    def root(self) -> Path:
        return self.paths.root

    # --- helpers -------------------------------------------------------------------

    def case_dir(self, case_id: str) -> Path:
        if not CASE_ID_RE.match(case_id):
            raise ValueError(f"invalid case id {case_id!r}")
        if self.study is not None and case_id.rsplit("-", 1)[0] != self.study:
            raise CaseNotFound(case_id)
        return self.paths.cases / case_id

    def _log(self, case_id: str) -> ChainedLog:
        return ChainedLog(self.case_dir(case_id) / "events.jsonl", clock=self.clock)

    def _safe_path(self, case_id: str, rel_path: str) -> Path:
        rel = PurePosixPath(rel_path)
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise ValueError(f"unsafe case file path {rel_path!r}")
        return self.case_dir(case_id).joinpath(*rel.parts)

    def _write_cache(self, case_id: str, events: list[Record]) -> None:
        write_atomic(
            self.case_dir(case_id) / "case.json", replay(events).to_json().encode(), overwrite=True
        )

    # --- writes ----------------------------------------------------------------------

    def new_case_id(self, study: str) -> str:
        """Allocate the next free case id for a study (DEMO01-0001, ...) and create its
        folder, under a store-wide lock so two importers never get the same id."""
        self.paths.cases.mkdir(parents=True, exist_ok=True)
        with FileLock(self.paths.cases / ".id.lock"):
            taken = [
                int(p.name.rsplit("-", 1)[1])
                for p in self.paths.cases.glob(f"{study}-*")
                if p.is_dir() and CASE_ID_RE.match(p.name)
            ]
            case_id = f"{study}-{max(taken, default=0) + 1:04d}"
            self.case_dir(case_id).mkdir()
            return case_id

    def create_case(self, case_id: str, first_event: EventDraft) -> Record:
        """Write case.created as the first event. The folder may already exist (from
        new_case_id) but must not hold a log yet."""
        if first_event.type != "case.created":
            raise ValueError("the first event of a case must be case.created")
        folder = self.case_dir(case_id)
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "events.jsonl").exists():
            raise CaseExists(case_id)
        return self._append(case_id, first_event)

    def append_event(
        self,
        case_id: str,
        event: EventDraft,
        *,
        expect: Callable[[list[Record]], None] | None = None,
    ) -> Record:
        """Append one event. `expect(prior events)` runs under the case lock before the
        write and may raise to refuse it: a check that nothing changed since it was read."""
        if event.type == "case.created":
            raise ValueError("use create_case for case.created")
        if not (self.case_dir(case_id) / "events.jsonl").exists():
            raise CaseNotFound(case_id)
        return self._append(case_id, event, expect)

    @contextmanager
    def exclusive(self, case_id: str, name: str) -> Iterator[None]:
        """Hold a named lock on one case for a long step, such as a de-identification run,
        so a second caller (another tab, the runner) is refused at once with CaseBusy
        instead of running the step twice. The OS releases it if the process dies."""
        lock = FileLock(self.case_dir(case_id) / f".{name}.lock", timeout=0)
        try:
            lock.acquire()
        except Timeout:
            raise CaseBusy(case_id) from None
        try:
            yield
        finally:
            lock.release()

    def _append(
        self,
        case_id: str,
        draft: EventDraft,
        expect: Callable[[list[Record]], None] | None = None,
    ) -> Record:
        def validate(prior: list[Record]) -> None:
            if expect is not None:
                expect(prior)
            if draft.type == "case.created" and prior:
                raise CaseExists(case_id)
            current = replay(prior).state if prior else None
            next_state(current, draft.type)  # raises TransitionRefused
            for ref in file_refs(draft.data):
                path = self._safe_path(case_id, ref["path"])
                if not path.exists() or sha256_bytes(path.read_bytes()) != ref["sha256"]:
                    raise ValueError(f"referenced file missing or changed: {ref['path']}")

        return self._log(case_id).append(
            draft.fields(case_id),
            validate=validate,
            after=lambda evs: self._write_cache(case_id, evs),
        )

    def put_file(self, case_id: str, rel_path: str, content: bytes) -> str:
        """Write a new case file and return its sha256. Never overwrites."""
        write_atomic(self._safe_path(case_id, rel_path), content, overwrite=False)
        return sha256_bytes(content)

    def put_json(self, case_id: str, rel_path: str, obj: Any) -> str:
        return self.put_file(case_id, rel_path, json_bytes(obj))

    def put_json_once(self, case_id: str, rel_path: str, obj: Any) -> str:
        """Like put_json, but a re-run after a crash (file written, event not yet) reuses
        an identical file. A different file of that name is still refused."""
        return self.put_file_once(case_id, rel_path, json_bytes(obj))

    def put_file_once(self, case_id: str, rel_path: str, content: bytes) -> str:
        """Like put_file, but reuses an identical file left by an earlier attempt."""
        path = self._safe_path(case_id, rel_path)
        if path.exists() and path.read_bytes() == content:
            return sha256_bytes(content)
        try:
            return self.put_file(case_id, rel_path, content)
        except FileExistsError:  # written at the same moment by a concurrent attempt
            if path.read_bytes() != content:
                raise
            return sha256_bytes(content)

    # --- reads -----------------------------------------------------------------------

    def events(self, case_id: str) -> list[Record]:
        return self._log(case_id).records()

    def state(self, case_id: str) -> CaseState:
        """Use case.json if it matches the end of the log; otherwise replay."""
        events = self.events(case_id)
        if not events:
            raise CaseNotFound(case_id)
        cache = self.case_dir(case_id) / "case.json"
        if cache.exists():
            try:
                cached = CaseState.model_validate_json(cache.read_bytes())
                if cached.seq == events[-1]["seq"] and cached.last_hash == events[-1]["hash"]:
                    return cached
            except ValueError:
                pass
        return replay(events)

    def list_cases(self) -> list[str]:
        """Ids of every case that has an event log, sorted."""
        if not self.paths.cases.exists():
            return []
        mine = f"{self.study}-" if self.study is not None else ""
        return sorted(p.name for p in self.paths.cases.iterdir()
                      if p.name.startswith(mine) and (p / "events.jsonl").exists())  # fmt: skip

    def list_case_states(self, state: State | None = None) -> list[CaseState]:
        states = [self.state(cid) for cid in self.list_cases()]
        return [cs for cs in states if (state is None or cs.state == state)
                and (self.study is None or cs.study == self.study)]  # fmt: skip

    def get_file(self, case_id: str, rel_path: str) -> bytes:
        return self._safe_path(case_id, rel_path).read_bytes()

    def get_json(self, case_id: str, rel_path: str) -> Any:
        return json.loads(self.get_file(case_id, rel_path))

    # --- intake log --------------------------------------------------------------------

    @property
    def evaluations_path(self) -> Path:
        return self.paths.intake / "evaluations.jsonl"

    def intake_log(self) -> ChainedLog:
        return intake_log(self.paths, self.clock)

    # --- intake index (a cache, rebuildable from the evaluation log) --------------------

    @property
    def index_path(self) -> Path:
        return self.paths.intake / "index.json"

    def load_index(self) -> dict[str, dict[str, Any]]:
        """Latest known state per AE key: case_id, last_modified, record hash, eligible."""
        if not self.index_path.exists():
            return {}
        return json.loads(self.index_path.read_bytes())

    def save_index(self, index: dict[str, dict[str, Any]]) -> None:
        write_atomic(self.index_path, json_bytes(index), overwrite=True)

    def rebuild_index(self) -> dict[str, dict[str, Any]]:
        """Recreate the index purely from the evaluation log. Stale and unchanged
        records never move the index, so they are skipped."""
        index: dict[str, dict[str, Any]] = {}
        for e in read_log(self.evaluations_path):
            if e["outcome"] in ("stale", "unchanged"):
                continue
            entry = index.get(e["key"], {"case_id": None})
            entry.update(
                {
                    "last_modified": e["last_modified"],
                    "hash": e["record_hash"],
                    "eligible": e["eligible"],
                }
            )
            if e.get("case_id") and not entry.get("case_id"):
                entry["case_id"] = e["case_id"]
            index[e["key"]] = entry
        return index

    def find_case_by_key(self, key: str) -> str | None:
        """Case whose case.created event carries this AE key. Slow path, used only when
        the index has no entry, so a crash between case creation and the evaluation
        log never leads to a second case for the same AE."""
        for case_id in self.list_cases():
            events = self.events(case_id)
            if events and events[0]["type"] == "case.created":
                if events[0]["data"].get("key") == key:
                    return case_id
        return None


__all__ = [
    "CaseExists",
    "CaseNotFound",
    "CaseStore",
    "FileCaseStore",
    "TransitionRefused",
    "intake_log",
    "read_log",
    "verify_log",
    "write_atomic",
]
