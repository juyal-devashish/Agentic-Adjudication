"""What the Agent and the app's Tasks know of one study, for one person (plan P-55, P-71).

Everything here is built from case IDs, workflow states, site names, people's names and
counts: never from the AE snapshot, documents, queries, narratives or answers. A Task
says what is waiting in words and where it is finished: in the app (signed steps and
anything that needs Clinical Content) or, for the data manager's import, in the chat
with the Agent too. The web app's Tasks (`adjud.api`) and the Agent in Teams
(`adjud.teams_app`) read the same `Workspace`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import yaml

from adjud import roles
from adjud.documents import documents_of
from adjud.edc_pull import pull
from adjud.events import Clock, utc_now
from adjud.flow3 import Flow3, assigned_cases, current_round
from adjud.flow4 import Flow4
from adjud.intake import ImportResult, IntakePipeline
from adjud.paths import DataPaths
from adjud.store import FileCaseStore
from adjud.studies import people, study_inbox
from adjud.wording import names_role
from adjud.workflow import State, state_words

log = logging.getLogger("adjud.agent")
ROLE_WORDS = {
    "data_manager": "Data manager",
    "site": "Site user",
    "safety_specialist": "Safety Specialist",
    "cec_coordinator": "CEC Coordinator",
    "adjudicator": "Adjudicator",
}
FLAG_WORDS = {
    "source_changed": "changed in the EDC",
    "no_longer_eligible": "no longer meets the rules",
    "possible_duplicate": "a possible duplicate",
}
# The Suggested Outcome (computed by code in flow2.py) as one word: never its reasons
# or any AI text (the Agent's tools show those to the Safety Specialist, ADR 0005).
SUGGESTED_WORDS = {"pass": "pass", "query": "query", "unclear": "none"}


def suggested_word(proposal: str | None) -> str:
    return SUGGESTED_WORDS.get(proposal or "", "none")


@dataclass(frozen=True)
class Task:
    """One step waiting for one person on one case (GLOSSARY: Task)."""

    case_id: str | None
    words: str  # e.g. "Review the redacted pages and sign": never Clinical Content
    page: str  # the app page where it is finished ("import" for the data manager's queue)
    in_chat: str | None = None  # the Agent's step that does it in the chat, e.g. "import_queued"


@dataclass(frozen=True)
class Status:
    case_id: str
    state: str  # in words
    since: str  # YYYY-MM-DD
    next_step: str
    site: str


@dataclass
class Directory:
    """The study's people (users.yaml, in their roles in the study) and its site names."""

    config_dir: Path
    root: Path  # the data folder
    study: str = "DEMO01"

    def __post_init__(self) -> None:
        # the study's members in their roles there (P-67)
        self.users: list[dict[str, Any]] = list(
            people(DataPaths(self.root), self.config_dir, self.study).values()
        )
        cfg = yaml.safe_load((self.config_dir / self.study / "study.yaml").read_text()) or {}
        self.site_names: dict[str, str] = {str(k): v for k, v in cfg.get("site_names", {}).items()}

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return {u["id"]: u for u in self.users}

    def site_name(self, site: str | None) -> str:
        return self.site_names.get(str(site), f"site {site}")

    def describe(self, person: dict[str, Any]) -> str:
        """'Site user 101 (Larkfield General Hospital)', 'Adjudicator A (committee Chair)':
        the role words only when the name does not already say them."""
        role = ROLE_WORDS.get(person["role"], person["role"])
        parts = [] if names_role(person["name"], role) else [role]
        if person["role"] == "site":
            parts.append(self.site_name(person["site"]))
        if person.get("chair"):
            parts.append("committee Chair")
        return f"{person['name']} ({', '.join(parts)})" if parts else person["name"]

    def find(self, words: str) -> list[dict[str, Any]]:
        """People whose id or name contains every word, e.g. 'safety' or 'site 102'; a
        person's whole name wins ('adjudicator a', not every adjudicator)."""
        parts = [w for w in re.split(r"\s+", words.lower().strip()) if w]
        exact = [u for u in self.users if u["name"].casefold() == " ".join(parts)]
        if exact:
            return exact
        out = []
        for u in self.users:
            hay = f"{u['id']} {u['name']} {ROLE_WORDS.get(u['role'], '')} {u.get('site', '')}"
            if parts and all(p in hay.lower() for p in parts):
                out.append(u)
        return out


class ActionsLog(Protocol):
    """Where the Agent records what it did as a person outside a case's own events (an
    import or a pull): who wrote, acting as whom, what, on which cases, and the result.
    The Agent in Teams keeps its own (`adjud.teams_app.logs.TeamsActionsLog`)."""

    def record(
        self,
        user: str,
        acting_as: str | None,
        action: str,
        *,
        cases: list[str] | None = None,
        result: str = "done",
        reason: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None: ...


@dataclass
class Workspace:
    """Tasks, cases and status for one person, read from the case records."""

    paths: DataPaths
    study: str = "DEMO01"
    base_url: str = "http://localhost:8000"
    clock: Clock = field(default=utc_now)

    def __post_init__(self) -> None:
        self.pipe = IntakePipeline(
            self.paths.root, self.paths.config, self.paths.edc_mock, self.study, self.clock
        )
        self.store: FileCaseStore = self.pipe.store
        self.people = Directory(self.paths.config, self.paths.root, self.study)
        self.flow3 = Flow3(self.store, self.paths.config, self.study)
        self.flow4 = Flow4(self.store, self.paths.config, self.study)

    # -- who sees what (as the app's Context.sees) ------------------------------------------

    def cases(self, person: dict[str, Any]) -> list[Any]:
        states = self.store.list_case_states()
        if person["role"] == "adjudicator":
            mine = assigned_cases(self.store, person["id"], bool(person.get("chair")))
            return [cs for cs in states if cs.case_id in mine]
        if person["role"] == "site":
            return [cs for cs in states if _site_of(cs.subject) == str(person.get("site"))]
        if not roles.sees_cases(person["role"]):  # study set-up: no clinical content (P-62)
            return []
        return states

    def find_case(self, person: dict[str, Any], text: str) -> str | None:
        """'DEMO01-0001' or '0001', among this person's cases only."""
        ids = [cs.case_id for cs in self.cases(person)]
        t = text.strip().upper()
        if t in ids:
            return t
        if m := re.fullmatch(r"\d{1,4}", t):
            return next((c for c in ids if c.endswith(f"-{m.group(0).zfill(4)}")), None)
        return None

    # -- links into the app ------------------------------------------------------------------

    def link(self, person: dict[str, Any], page: str, case_id: str | None = None) -> str:
        """The app page for this person, as e-mail links open it (the web app reads role,
        user and case from the query string)."""
        query = {"role": person["role"], "user": person["id"]}
        if case_id:
            query["case"] = case_id
        return f"{self.base_url}/{page}?{urlencode(query)}"

    def waiting_files(self) -> list[Path]:
        """AE files in this study's import queue, as process_inbox sees them (no hidden
        files, no other study's folder)."""
        return self.paths.waiting_files(self.inbox)

    @property
    def inbox(self) -> Path:
        return study_inbox(self.paths, self.study)[0]

    @property
    def processed(self) -> Path:
        return study_inbox(self.paths, self.study)[1]

    # -- Tasks --------------------------------------------------------------------------------

    def tasks(self, person: dict[str, Any]) -> list[Task]:
        out: list[Task] = []
        role = person["role"]
        if role == "data_manager":
            waiting = self.waiting_files()
            if waiting:
                n = len(waiting)
                out.append(Task(None, f"{n} AE file{'s' if n > 1 else ''} waiting to be "
                                "imported", "import", "import_queued"))  # fmt: skip
        for cs in self.cases(person):
            task = self._task(person, cs)
            if task:
                out.append(task)
        return out

    def _task(self, person: dict[str, Any], cs: Any) -> Task | None:
        role, cid, state = person["role"], cs.case_id, cs.state
        if role == "data_manager" and cs.flags:
            words = " and ".join(FLAG_WORDS.get(f, f.replace("_", " ")) for f in cs.flags)
            return Task(cid, f"Check the case: {words}", "import")
        if role == "site":
            site_steps = {
                State.AWAITING_DOCUMENTS: "Upload the documents",
                State.AWAITING_SITE_CONFIRMATION: "Review the redacted pages and sign",
                State.QUERY_OPEN: "Answer the query: send the files it asks for",
            }
            if (
                state == State.AWAITING_SITE_CONFIRMATION
                and not documents_of(self.store, cid).files
            ):
                return Task(cid, "Upload the documents", "documents")  # every file removed
            return Task(cid, site_steps[state], "documents") if state in site_steps else None
        if role in self.flow3.assigners(cid) and state == State.READY_FOR_ADJUDICATION:
            if self.flow3.waits_for_assignment(cid) and self.flow3.by_hand(cid):  # P-65, P-69
                return Task(cid, "Assign the adjudicators", "assignments")
        if role == "safety_specialist":
            if state == State.QC_REVIEW:
                word = self.suggested(cid)
                return Task(cid, f"Review the Quality Check and sign · suggested: {word}", "qc")
            if state == State.NARRATIVE_REVIEW:
                return Task(cid, "Check and sign the narrative", "qc")
            if self.flow3.waits_for_required_confirmation(cid):  # P-70: a person decides it
                return Task(cid, "Confirm the case needs no adjudication", "required")
            return None
        if role == "cec_coordinator" and state == State.CEC_MEETING:
            rnd = current_round(self.store, cid)
            meeting = rnd.meeting if rnd else None
            if meeting is None or not meeting["data"]["quorum_met"]:
                return Task(cid, "Record the committee meeting", "committee")
            return None  # recorded: the Chair signs next
        if role == "adjudicator":
            rnd = current_round(self.store, cid)
            slot = self.flow3.slot_of(cid, person["id"])
            if rnd and slot and slot not in rnd.signed:
                if slot == "3":
                    return Task(cid, "Review the disputed questions as Adjudicator 3", "adjudicate")
                return Task(cid, f"Your independent review (round {rnd.number})", "adjudicate")
            meeting = rnd.meeting if rnd else None
            if (state == State.CEC_MEETING and person.get("chair") and meeting is not None
                    and meeting["data"]["quorum_met"]):  # fmt: skip
                return Task(cid, "Sign the committee's consensus", "committee")
            if (state == State.OUTCOME and person["id"] == self.flow3.chair()
                    and self.flow4.waits_for_sign_off(cid)):  # P-65  # fmt: skip
                return Task(cid, "Sign off the outcome", "outcome")
        return None

    def suggested(self, case_id: str) -> str:
        """The latest Quality Check round's Suggested Outcome as one word, read from the
        proposal on its `qc.checks_completed` event only (no results file, no reasons)."""
        proposal = None
        for e in self.store.events(case_id):
            if e["type"] == "qc.checks_completed":
                proposal = e["data"].get("proposal")
        return suggested_word(proposal)

    def records_not_a_case(self, person: dict[str, Any]) -> int:
        """For the data manager: how many AE records are, at their latest evaluation, not
        eligible and not a case. A count only; the records and reasons stay in the app."""
        if person["role"] != "data_manager":
            return 0
        latest: dict[str, dict[str, Any]] = {}
        for e in self.store.intake_log().records():
            if e["key"].split("|", 1)[0] == self.study:  # this study's records only
                latest[e["key"]] = e
        return sum(1 for e in latest.values()
                   if not e.get("case_id") and e.get("eligible") is False)  # fmt: skip

    # -- status --------------------------------------------------------------------------------

    def status(self, person: dict[str, Any], case_id: str) -> Status:
        cs = self.store.state(case_id)
        task = self._task(person, cs)
        next_step = task.words if task else "Nothing is waiting for you on this case."
        return Status(
            case_id=case_id,
            state=state_words(cs.state, person["role"]),
            since=cs.state_since[:10],
            next_step=next_step,
            site=self.people.site_name(_site_of(cs.subject)),
        )

    # -- the data manager's import (the same call as the app's button) -----------------------

    def import_queued(self, person: dict[str, Any]) -> tuple[str, list[str]]:
        """Import the queued AE files as this person. Returns a summary in counts and case
        IDs only, and the cases created: no subject or AE IDs."""
        if person["role"] != "data_manager":
            raise PermissionError("Importing AE records is the data manager's step.")
        if not self.waiting_files():
            return "There is no AE file waiting in the import queue.", []
        results = self.pipe.process_inbox(self.inbox, self.processed, actor=person["id"])
        return summarise_import(results)

    def pull_from_edc(self, person: dict[str, Any]) -> tuple[str, list[str]]:
        """The app's 'Pull AE records now' as this person (adjud/edc_pull.pull): the mock
        EDC's records and any queued file are imported. Counts and case IDs only."""
        if person["role"] != "data_manager":
            raise PermissionError("Pulling AE records from the EDC is the data manager's step.")
        summary, created = summarise_import(pull(self.pipe, person["id"]))
        return "Pulled the AE records from the EDC. " + summary, created


@dataclass(frozen=True)
class ImportReply:
    text: str  # counts and case IDs only
    created: list[str]
    result: str  # done | refused | failed, as recorded


def import_as(ws: Workspace, actions: ActionsLog, user: str, person: dict[str, Any],
              action: str = "import", via: str = "") -> ImportReply:  # fmt: skip
    """The data manager's import of the queued files ("import") or EDC pull ("pull"), the
    same calls as the app's buttons, recorded in the actions log as this person. `via`
    names who asked ("agent" for the Agent, P-58)."""
    run = ws.pull_from_edc if action == "pull" else ws.import_queued
    name = f"{via}:{action}" if via else action
    acting = person["id"]
    try:
        summary, created = run(person)
    except PermissionError as exc:
        actions.record(user, acting, name, result="refused", reason="not the data manager")
        return ImportReply(str(exc), [], "refused")
    except Exception as exc:  # e.g. the runner took the same file: say so, log it
        log.exception("%s for the Agent failed", action)
        actions.record(user, acting, name, result="failed", reason=type(exc).__name__)
        return ImportReply(f"The {action} did not finish. Try again, or use AE import in "
                           "the app.", [], "failed")  # fmt: skip
    actions.record(user, acting, name, cases=created)
    return ImportReply(summary + (" The sites are notified now." if created else ""), created,
                       "done")  # fmt: skip


def summarise_import(results: list[ImportResult]) -> tuple[str, list[str]]:
    """An import in counts and case IDs only, and the cases created: no subject or AE
    IDs."""
    outcomes = [o for r in results for o in r.outcomes]
    created = [o["case_id"] for o in outcomes if o.get("outcome") == "created"]
    others = len(outcomes) - len(created)
    rejected = sum(1 for r in results if r.status != "ACCEPTED")
    parts = [f"Imported {len(results)} file{'s' if len(results) != 1 else ''}: "
             f"{len(outcomes)} record{'s' if len(outcomes) != 1 else ''}"]  # fmt: skip
    parts.append(f"{len(created)} new case{'s' if len(created) != 1 else ''}"
                 + (f" ({', '.join(created)})" if created else ""))  # fmt: skip
    if others:
        parts.append(f"{others} not a new case (the reasons are on AE import in the app)")
    if rejected:
        parts.append(f"{rejected} file{'s' if rejected > 1 else ''} rejected")
    return "; ".join(parts) + ".", created


def _site_of(subject: str | None) -> str | None:
    parts = (subject or "").split("-")
    return parts[1] if len(parts) > 1 else None
