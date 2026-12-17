"""Runner loop (mvp-spec.md §5.1): the only background process.

Every tick it runs one step for each case in an automatic state; every
`inbox_poll_minutes` it imports the files waiting in inbox/; and it pulls from the EDC
when the study's configuration schedules it (every N minutes or once a day, P-69). Each
step is safe to re-run after a crash, because every write goes through the CaseStore rules.

One Runner per study (P-67), each on that study's cases, config and import queue only;
`StudyRunners` runs every study in the register in turn, and picks up a study created in
the app at its next tick.

    uv run python -m adjud.runner            # loop forever
    uv run python -m adjud.runner --once     # one pass (inbox + cases), then exit
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

import yaml

from adjud.delivery import SLACK
from adjud.documents import DeidBusy, DocumentProcessor
from adjud.edc_pull import SYSTEM_PULL, EdcRefused, pull
from adjud.events import Clock, utc_now
from adjud.flow2 import Flow2
from adjud.flow3 import Flow3
from adjud.flow4 import Flow4
from adjud.handoff import pending_handoffs, write_handoff
from adjud.intake import IntakePipeline
from adjud.notifier import Notifier
from adjud.paths import DataPaths
from adjud.studies import LEGACY_STUDY, StudyStore, study_inbox
from adjud.upload_folder import UploadFolders

log = logging.getLogger("adjud.runner")


@dataclass
class Runner:
    paths: DataPaths
    study: str = "DEMO01"
    clock: Clock = field(default=utc_now)

    def __post_init__(self) -> None:
        cfg = yaml.safe_load((self.paths.study_config(self.study) / "study.yaml").read_text())
        self.inbox_poll_seconds = 60 * int(cfg.get("inbox_poll_minutes", 5))
        self.tick_seconds = int(cfg.get("runner_tick_seconds", 10))
        self.pipeline = IntakePipeline(
            self.paths.root, self.paths.config, self.paths.edc_mock, self.study, self.clock
        )
        self.documents = DocumentProcessor(self.pipeline.store, self.paths.config, self.study)
        self.last_inbox: float | None = None
        self.last_pull: float | None = None  # the scheduled EDC pull's last run
        self.last_daily: str | None = None  # the day of the last daily pull (UTC)
        self.flow2 = Flow2(self.pipeline.store, self.paths.config, self.study)
        self.flow3 = Flow3(self.pipeline.store, self.paths.config, self.study)
        self.flow4 = Flow4(self.pipeline.store, self.paths.config, self.study)
        self.uploads = UploadFolders(self.pipeline.store, self.documents.outbox, self.clock)
        self.notifier = Notifier(self.paths, self.pipeline.store, self.study, self.clock)
        self.inbox, self.processed = study_inbox(self.paths, self.study)
        if SLACK in self.notifier.channels:
            log.info("Slack on: notifications queued from now on are sent as DMs too")

    def send_notices(self) -> None:
        """Deliver queued notifications through every Channel chosen by config (P-63).
        Nothing that goes wrong in one Channel reaches another, a case or the loop."""
        self.notifier.deliver_pending()

    def announce_waiting_files(self) -> bool:
        """Tell the data manager, once per file, that AE records wait in the import queue
        (P-57): a DM with an Import button in Slack and an e-mail. The files announced are
        kept in a hidden `inbox/.announced`, which the import ignores and a reset removes.
        True for the first notice since the inbox was reset (no marker yet)."""
        waiting = {f"{f.name}|{f.stat().st_size}|{f.stat().st_mtime_ns}"
                   for f in self.paths.waiting_files(self.inbox)}  # fmt: skip
        if not waiting:
            return False
        marker = self.inbox / ".announced"
        seen = set(json.loads(marker.read_text())) if marker.exists() else set()
        if waiting <= seen:
            return False
        self.documents.outbox.queue(None, "role:data_manager", "ae_file_waiting", page="import")
        first = not marker.exists()
        marker.write_text(json.dumps(sorted(seen | waiting)))
        log.info("data manager told: %d AE file(s) waiting", len(waiting))
        return first

    def import_inbox(self) -> int:
        results = self.pipeline.process_inbox(self.inbox, self.processed)
        for r in results:
            log.info(
                "imported %s: %s, %d records, %d new cases",
                r.file,
                r.status,
                r.records,
                r.new_cases,
            )
        return len(results)

    def scheduled_pull(self, now: float) -> bool:
        """Pull from the EDC when the study's configuration says (P-69): every N minutes,
        counted from the first tick, or once a day from HH:MM UTC. A pull on demand or by
        the webhook happens elsewhere. True if it pulled."""
        edc = self.pipeline.config.current().edc
        today = None
        if edc.frequency == "minutes":
            due = self.last_pull is None or now - self.last_pull >= 60 * edc.every_minutes
        elif edc.frequency == "daily":
            wall = self.clock()
            today = wall.date().isoformat()
            due = self.last_daily != today and wall.strftime("%H:%M") >= edc.daily_at
        else:
            return False
        if not due:
            return False
        self.last_pull, self.last_daily = now, today or self.last_daily
        try:
            results = pull(self.pipeline, SYSTEM_PULL)
        except EdcRefused as exc:
            log.warning("scheduled EDC pull for %s not done: %s", self.study, exc)
            return False
        log.info("scheduled EDC pull for %s: %d file(s) imported", self.study, len(results))
        return True

    def take_uploads(self) -> None:
        """Per-case upload folders (plan P-31): create them, import complete ZIPs."""
        try:
            self.uploads.tick()
        except Exception:
            log.exception("upload folders failed")

    def run_case_steps(self) -> int:
        """Automatic case steps: de-identify every case waiting in DEIDENTIFYING, and write
        the Flow 2 handoff for every newly SUBMITTED case. A failure in one case is logged
        and retried next tick; it never stops the others."""
        from adjud.workflow import State

        done = 0
        later = self.flow34_steps()  # chosen now: one step per case per tick
        for cs in self.pipeline.store.list_case_states(State.DEIDENTIFYING):
            try:
                summary = self.documents.process_case(cs.case_id)
                log.info("de-identified %s run %s: %s", cs.case_id, summary["run"],
                         summary["files"])  # fmt: skip
                done += 1
            except DeidBusy:  # "Remove identifiers now" on the page is running it
                log.info("%s is being de-identified elsewhere; skipped", cs.case_id)
            except Exception:
                log.exception("de-identification failed for %s", cs.case_id)
        for case_id in pending_handoffs(self.pipeline.store):
            try:
                write_handoff(
                    self.pipeline.store,
                    case_id,
                    self.paths.config,
                    self.documents.outbox,
                    self.study,
                )
                log.info("handoff written for %s", case_id)
                done += 1
            except Exception:
                log.exception("handoff failed for %s", case_id)
        done += self.run_flow2_steps()
        done += self.run_steps(later)
        return done

    def run_flow2_steps(self) -> int:
        """Flow 2's automatic steps, one per case per tick: start QC from the manifest,
        run the QC round, build the dossier and draft the narrative, hand off to Flow 3."""
        from adjud.workflow import State

        store, done = self.pipeline.store, 0
        steps = [(cid, self.flow2.start_qc, "QC start") for cid in self.flow2.pending_qc_starts()]
        steps += [(cs.case_id, self.flow2.run_qc, "QC")
                  for cs in store.list_case_states(State.QC_CHECKS)]  # fmt: skip
        steps += [(cs.case_id, self.flow2.run_narrative, "narrative")
                  for cs in store.list_case_states(State.NARRATIVE)]  # fmt: skip
        steps += [(cid, self.flow2.write_flow3_handoff, "Flow 3 handoff")
                  for cid in self.flow2.pending_flow3_handoffs()]  # fmt: skip
        for case_id, step, name in steps:
            try:
                step(case_id)
                log.info("%s done for %s", name, case_id)
                done += 1
            except Exception:
                log.exception("%s failed for %s", name, case_id)
        return done

    def flow34_steps(self) -> list[tuple[str, Any, str]]:
        """Flows 3 and 4's automatic steps (P-41 onwards): assign the reviews, compare the
        signed answers, send more-data queries, derive the outcome, export it and take the
        mock EDC's acknowledgement. Code only; people adjudicate."""
        from adjud.workflow import State

        store = self.pipeline.store
        steps = [(cid, self.flow3.start_round, "adjudication start")
                 for cid in self.flow3.pending_starts()]  # fmt: skip
        # P-69: the study's "adjudication required?" rules, then automatic assignment
        steps += [(cid, self.flow3.decide_required, "adjudication required?")
                  for cid in self.flow3.pending_decisions()]  # fmt: skip
        steps += [(cid, self.flow3.auto_assign, "automatic assignment")
                  for cid in self.flow3.pending_auto()]  # fmt: skip
        steps += [(cid, self.flow3.compare, "comparison")
                  for cid in self.flow3.pending_comparisons()]  # fmt: skip
        steps += [(cs.case_id, self.flow3.send_more_data, "more-data query")
                  for cs in store.list_case_states(State.MORE_DATA)]  # fmt: skip
        steps += [(cid, lambda c, s=step: self.flow4.run(c, s), f"outcome {step}")
                  for cid, step in self.flow4.pending()]  # fmt: skip
        return steps

    def run_steps(self, steps: list[tuple[str, Any, str]]) -> int:
        done = 0
        for case_id, fn, name in steps:
            try:
                fn(case_id)
                log.info("%s done for %s", name, case_id)
                done += 1
            except Exception:
                log.exception("%s failed for %s", name, case_id)
        return done

    def run_once(self) -> None:
        self.import_inbox()
        self.announce_waiting_files()
        self.take_uploads()
        self.run_case_steps()
        self.send_notices()

    def tick(self, now: float) -> None:
        """One loop iteration at monotonic time `now`. The inbox is checked every
        `inbox_poll_minutes`, counted from the first tick and again from the first notice
        after a reset: a file queued by a demo reset (also the app's Reset the demo, with the
        runner still going) stays for the data manager's "Import queued files" until one interval
        has passed."""
        # The notice first: a file queued by a reset just before the poll would otherwise
        # be imported before the data manager was told about it.
        if self.announce_waiting_files() or self.last_inbox is None:
            self.last_inbox = now
        elif now - self.last_inbox >= self.inbox_poll_seconds:
            self.import_inbox()
            self.last_inbox = now
        self.scheduled_pull(now)
        self.take_uploads()
        self.run_case_steps()
        self.send_notices()

    def run_forever(self) -> None:
        while True:
            try:
                self.tick(time.monotonic())
            except Exception:  # keep the loop alive; the failed step is retried next tick
                log.exception("runner step failed")
            time.sleep(self.tick_seconds)


@dataclass
class StudyRunners:
    """Every study's Runner, one after the other each tick (P-67). The register is read
    again every tick, so a study created in the app starts running without a restart; a
    data folder from before P-67 is first recorded as the Demo Study (no case changes)."""

    paths: DataPaths
    clock: Clock = field(default=utc_now)
    runners: dict[str, Runner] = field(default_factory=dict)

    def refresh(self) -> None:
        store = StudyStore(self.paths, self.clock)
        if store.migrate():
            log.info("study register created: %s is the Demo Study", LEGACY_STUDY)
        ids = list(store.studies()) if store.exists() else [LEGACY_STUDY]
        for gone in set(self.runners) - set(ids):  # e.g. a demo reset removed it
            del self.runners[gone]
            log.info("study %s is no longer in the register: not run", gone)
        for sid in ids:
            if sid not in self.runners and (self.paths.study_config(sid) / "study.yaml").exists():
                self.runners[sid] = Runner(self.paths, sid, self.clock)
                log.info("running study %s", sid)

    @property
    def tick_seconds(self) -> int:
        return min((r.tick_seconds for r in self.runners.values()), default=10)

    def each(self, step: str, *args: Any) -> None:
        self.refresh()
        for sid, runner in list(self.runners.items()):
            try:
                getattr(runner, step)(*args)
            except Exception:  # one study's failure never stops another's
                log.exception("runner step failed for study %s", sid)

    def run_once(self) -> None:
        self.each("run_once")

    def run_forever(self) -> None:
        while True:
            self.each("tick", time.monotonic())
            time.sleep(self.tick_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="one pass, then exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    paths = DataPaths.from_env()
    runner = StudyRunners(paths)
    log.info("runner started, data dir %s", paths.root)
    log.info("ANTHROPIC_API_KEY %s", "set" if os.environ.get("ANTHROPIC_API_KEY") else
             "not set: live AI falls back to off")  # fmt: skip
    if args.once:
        runner.run_once()
    else:
        runner.run_forever()


if __name__ == "__main__":
    main()
