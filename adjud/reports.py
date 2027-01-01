"""Reports (plan P-75; docs/reports.md): spreadsheets a person downloads from the Reports
tab, each holding only what that person may see in the app.

Every report is read from the hash-chained logs, never from a cache: the case event logs,
the study register, the configuration and forms logs and the downloads log. Who may
download which report, and which rows they get, is decided here and nowhere else:

- a case report covers the person's own cases (`Workspace.cases`: a site its site's, an
  adjudicator the cases assigned to them) and only the stages their role may see (a site:
  Flows 1 and 2; an adjudicator: their own adjudication tasks);
- the set-up reports (Audit Log, User Roles) go to the Data Manager, the Database
  Programmer (the set-up part of the Audit Log, no case event) and the Admin (who picks any
  study; the Audit Log then holds the register and the people's changes).

Format rules (UAT): .xlsx, named `<Study>_<Report Name>_yyyy-MM-dd.xlsx`; the headers
exactly as specified, in order; labels, never codes; every date in one format,
`dd-Mon-yyyy` (with `HH:mm UTC` for a moment), and an empty date stays empty.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font

from adjud import roles
from adjud.chain import ChainedLog
from adjud.events import Clock, utc_now
from adjud.flow2 import QUERY_CODES
from adjud.form_store import FormStore
from adjud.paths import DataPaths
from adjud.qc import Checklist
from adjud.studies import FIELD_WORDS, StudyStore, entry_study, entry_words, identities
from adjud.study_config import ENTRY_WORDS as CONFIG_WORDS
from adjud.study_config import ConfigStore
from adjud.timeline import ACTOR_WORDS, event_words, visible_events
from adjud.wording import WEB_ROLE_NAMES
from adjud.workflow import State, state_words

Row = list[Any]
Record = dict[str, Any]
ADMIN = "admin"  # the Admin's reports, whatever the study (P-75)
CASE_TEAM = ("data_manager", "safety_specialist", "cec_coordinator")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# -- dates and words ---------------------------------------------------------------------------


def day(value: str | None) -> str:
    """'2026-03-14' or an ISO moment -> '14-Mar-2026'; nothing -> ''."""
    if not value:
        return ""
    d = date.fromisoformat(str(value)[:10])
    return f"{d.day:02d}-{MONTHS[d.month - 1]}-{d.year}"


def moment(value: str | None) -> str:
    """'2026-12-18T14:43:26Z' -> '18-Dec-2026 14:43 UTC'; nothing -> ''."""
    if not value:
        return ""
    t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return f"{day(t.date().isoformat())} {t:%H:%M} UTC"


def days_between(start: str | None, end: str | None) -> float | str:
    """Turnaround in days, one decimal; '' while either end is missing."""
    if not start or not end:
        return ""
    a, b = (datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (start, end))
    return round((b - a).total_seconds() / 86400, 1)


def humanise(code: str) -> str:
    """'documents.uploaded' -> 'Documents uploaded': a code never reaches a report."""
    text = re.sub(r"[._]+", " ", code).strip()
    return text[:1].upper() + text[1:]


def site_of(subject: str | None) -> str:
    parts = (subject or "").split("-")
    return parts[1] if len(parts) > 2 else ""


# -- what a case holds -------------------------------------------------------------------------


@dataclass
class Task:
    """One stage of one case for one person or team: when it was there to do, when done."""

    stage: str  # e.g. "Quality check", "Adjudication 1", "Re-adjudication 2"
    base: str  # the stage without its round: "Adjudication 1"
    flow: int  # 1-4: a site sees only Flows 1 and 2
    created: str
    assignee: str = ""  # user id, or "" for the team or an automatic step
    team: str = ""  # who does it when no one is named, in words
    completed: str = ""
    by: str = ""  # who completed it
    cancelled: bool = False

    @property
    def status(self) -> str:
        return "Complete" if self.completed else "Cancelled" if self.cancelled else "Assigned"


@dataclass
class Case:
    case_id: str
    state: State
    events: list[Record]
    snapshot: Record
    tasks: list[Task] = field(default_factory=list)

    @property
    def subject(self) -> str:
        return self.snapshot.get("subject_id") or ""

    @property
    def site(self) -> str:
        return str(self.snapshot.get("site_id") or site_of(self.subject))

    @property
    def event_name(self) -> str:
        return self.snapshot.get("ae_id") or ""

    @property
    def created(self) -> str:
        return self.events[0]["at"]

    def first(self, *types: str) -> Record | None:
        return next((e for e in self.events if e["type"] in types), None)

    def last(self, *types: str) -> Record | None:
        return next((e for e in reversed(self.events) if e["type"] in types), None)


def round_name(n: int, base: str) -> str:
    """Round 1 is the adjudication; every later round a re-adjudication (P-51)."""
    return base if n <= 1 else base.replace("Adjudication", "Re-adjudication")


def tasks_of(events: list[Record]) -> list[Task]:
    """The case's stages, read from its events in order (docs/reports.md, "Stages")."""
    out: list[Task] = []
    open_: dict[str, Task] = {}
    rnd = 1

    def start(base: str, flow: int, at: str, assignee: str = "", team: str = "",
              stage: str | None = None) -> Task:  # fmt: skip
        t = Task(stage or base, base, flow, at, assignee, team)
        out.append(t)
        open_[stage or base] = t
        return t

    def finish(key: str, e: Record) -> None:
        t = open_.pop(key, None)
        if t is not None:
            t.completed, t.by = e["at"], e["actor"]

    for e in events:
        t, d, at = e["type"], e.get("data") or {}, e["at"]
        if t == "edc.related_data_pulled" or (t == "query.opened"):
            start("Document submission", 1, at, team="Site")
            if t == "query.opened":
                finish("Quality check", e)
        elif t == "submission.signed":
            finish("Document submission", e)
        elif t == "handoff.flow2_ready":
            start("Quality check", 2, at, team="Safety Specialist")
        elif t in ("quality_check.signed", "qc.passed", "qc.signed_pass"):
            finish("Quality check", e)
        elif t == "handoff.flow3_ready" or t == "readjudication.started":
            if t == "readjudication.started":
                rnd = int(d.get("after_round", rnd)) + 1
            if "Adjudicator assignment" not in open_:
                start("Adjudicator assignment", 3, at, team="CEC Coordinator")
        elif t in ("adjudication.assigned", "adjudication.not_required"):
            finish("Adjudicator assignment", e)
            if t == "adjudication.assigned":
                rnd = int(d.get("round", rnd))
                for slot, who in sorted((d.get("adjudicators") or {}).items()):
                    name = round_name(rnd, f"Adjudication {slot}")
                    open_.pop(name, None)  # a new pass: the earlier one is over
                    start(f"Adjudication {slot}", 3, at, assignee=who, stage=name)
        elif t == "adjudication.reassigned":
            name = round_name(rnd, f"Adjudication {d.get('slot')}")
            if name in open_:
                open_[name].assignee = d.get("to", "")
        elif t in ("adjudication.signed", "adj3.signed"):
            finish(round_name(rnd, f"Adjudication {d.get('slot')}"), e)
        elif t == "comparison.disputed" and d.get("adjudicator3"):
            start("Adjudication 3", 3, at, assignee=d["adjudicator3"],
                  stage=round_name(rnd, "Adjudication 3"))  # fmt: skip
        elif t in ("comparison.to_committee", "adj3.unresolved", "committee.resumed"):
            start("Committee review", 4, at, team="Adjudication committee")
        elif t in ("consensus.signed", "more_data.requested"):
            finish("Committee review", e)
        if t in ("comparison.agreed", "adj3.resolved", "consensus.signed"):
            start("Outcome sign-off", 4, at, team="Committee Chair")
        elif t in ("outcome.signed",):
            finish("Outcome sign-off", e)
        elif t == "outcome.derived" and "Outcome sign-off" in open_:
            finish("Outcome sign-off", e)  # no Chair's signature in this study (P-69)
        elif t == "case.withdrawn":
            for task in open_.values():
                task.cancelled = True
            open_.clear()
    return out


STAGES = ("Document submission", "Quality check", "Adjudicator assignment", "Adjudication 1",
          "Adjudication 2", "Adjudication 3", "Committee review", "Outcome sign-off")  # fmt: skip


# -- the report context ------------------------------------------------------------------------


@dataclass
class Context:
    """Who downloads, in which study, and what they may see there."""

    paths: DataPaths
    study: str
    person: Record  # in their role in the study; the Admin: role ""
    ws: Any  # the study's Workspace
    _cases: list[Case] | None = None

    @property
    def role(self) -> str:
        return ADMIN if roles.is_tool_admin(self.person) else self.person.get("role", "")

    @cached_property
    def names(self) -> dict[str, str]:  # once per report: who() names a person on every row
        return {u["id"]: u["name"] for u in identities(self.paths.config)}

    def who(self, actor: str) -> str:
        if not actor:
            return ""
        return self.names.get(actor) or ACTOR_WORDS.get(actor) or (
            "Automatic" if ":" in actor else actor)  # fmt: skip

    def site_name(self, site: str) -> str:
        return self.ws.people.site_name(site) if site else ""

    def cases(self) -> list[Case]:
        """The person's cases (none for a set-up role or the Admin), with their stages."""
        if self._cases is None:
            states = [] if self.role == ADMIN else self.ws.cases(self.person)
            store = self.ws.store
            out = []
            for cs in sorted(states, key=lambda c: c.case_id):
                events = store.events(cs.case_id)
                snap = None
                for e in events:
                    if e["type"] in ("case.created", "source.changed"):
                        snap = e["data"]["snapshot"]["path"]
                case = Case(cs.case_id, cs.state, events,
                            store.get_json(cs.case_id, snap) if snap else {})  # fmt: skip
                case.tasks = self._visible(tasks_of(events))
                out.append(case)
            self._cases = out
        return self._cases

    def _visible(self, tasks: list[Task]) -> list[Task]:
        if self.role == "site":
            return [t for t in tasks if t.flow <= 2]
        if self.role == "adjudicator":
            return [t for t in tasks if t.assignee == self.person["id"]]
        return tasks

    def status(self, case: Case) -> str:
        return state_words(case.state, self.role)

    def assignee(self, t: Task) -> str:
        return self.who(t.assignee) if t.assignee else (self.who(t.by) if t.by else t.team)


# -- the reports -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Report:
    id: str
    name: str  # in the file name and the sheet, as the UAT names it
    about: str
    roles: frozenset[str]
    headers: Callable[[Context], list[str]]
    rows: Callable[[Context], list[Row]]


def fixed(*headers: str) -> Callable[[Context], list[str]]:
    return lambda _ctx: list(headers)


MASTER = ("Site Number", "Site Name", "Subject Number", "Subject Status", "Visit/Event Name",
          "Visit/Event Date", "Visit/Event Status", "Is this the last event?", "Review Status",
          "AE Term", "QC Pass Date", "QC Fail Date", "Requirement Name", "Requirement Type",
          "Upload User", "Upload Date", "Override Reason", "Override Comment", "Override User",
          "Override Timestamp", "Comments", "Comment User", "Comment Date")  # fmt: skip


def documents(ctx: Context, case: Case) -> list[dict[str, Any]]:
    """The case's documents as they stand: name, type (the site's label, else the detected
    one), kind, who uploaded it and when."""
    held: dict[str, dict[str, Any]] = {}
    for e in case.events:
        d = e.get("data") or {}
        if e["type"] == "documents.uploaded":
            for f in d.get("files") or []:
                held[f["name"]] = {"name": f["name"], "type": f.get("label") or "",
                                   "kind": "", "by": e["actor"], "at": e["at"]}  # fmt: skip
        elif e["type"] == "deid.file_processed" and d.get("name") in held:
            doc = held[d["name"]]
            doc["kind"] = d.get("kind") or doc["kind"]
            doc["type"] = doc["type"] or d.get("detected_type") or ""
        elif e["type"] == "document.labelled" and d.get("name") in held:
            held[d["name"]]["type"] = d.get("label") or ""
        elif e["type"] == "document.deleted":
            held.pop(d.get("name"), None)
    return list(held.values())


def qc_review_status(case: Case) -> str:
    last = case.last("handoff.flow2_ready", "query.opened", "quality_check.signed", "qc.passed",
                     "qc.signed_pass")  # fmt: skip
    if last is None:
        return "Not started"
    return {"handoff.flow2_ready": "In review", "query.opened": "Query sent to the site"}.get(
        last["type"], "Passed"
    )


def master_rows(ctx: Context) -> list[Row]:
    checklist = Checklist.for_study(ctx.paths.config, ctx.study)
    out: list[Row] = []
    for c in ctx.cases():
        passed = c.last("quality_check.signed", "qc.passed", "qc.signed_pass")
        failed = c.last("query.opened")
        head = [c.site, ctx.site_name(c.site), c.subject, "", c.event_name,
                day(c.snapshot.get("onset_date")), ctx.status(c), "", qc_review_status(c),
                c.snapshot.get("ae_term", ""), day(passed and passed["at"]),
                day(failed and failed["at"])]  # fmt: skip
        docs = documents(ctx, c)
        required = checklist.required_for(c.snapshot) if c.snapshot else []
        rows = []
        for req in required:
            doc = next((x for x in docs if x["type"] == req), None)
            rows.append([checklist.label(req), "Required",
                         ctx.who(doc["by"]) if doc else "", day(doc and doc["at"])])  # fmt: skip
        for doc in docs:
            if doc["type"] not in required:
                label = checklist.label(doc["type"]) if doc["type"] else doc["name"]
                rows.append([label, "Additional", ctx.who(doc["by"]), day(doc["at"])])
        for r in rows or [["", "", "", ""]]:
            out.append([*head, *r, "", "", "", "", "", "", ""])
    return out


def assignment_rows(ctx: Context) -> list[Row]:
    members = ctx.ws.people.by_id
    out = []
    for c in ctx.cases():
        for t in c.tasks:
            status = "" if not t.assignee else ("Active" if t.assignee in members else "Removed")
            out.append([c.site, c.subject, c.event_name, t.stage, day(t.completed), t.status,
                        ctx.assignee(t), status])  # fmt: skip
    return out


def workflow_headers(_ctx: Context) -> list[str]:
    head = ["Site Number", "Subject Number", "Internal Subject ID", "Visit/Event Name",
            "Visit/Event ID", "Visit/Event Status", "Open Query", "Event Create Date",
            "Submission Date"]  # fmt: skip
    for s in STAGES:
        head += [f"{s} Assignee", f"{s} Task Create Date", f"{s} Task Complete Date",
                 f"{s} Turnaround Time"]  # fmt: skip
    return [*head, "Complete Turnaround Time"]


def workflow_rows(ctx: Context) -> list[Row]:
    out = []
    for c in ctx.cases():
        submitted = c.first("submission.signed")
        closed = c.last("export.acknowledged", "adjudication.not_required")
        row = [c.site, c.subject, c.subject, c.event_name, c.case_id, ctx.status(c),
               "Yes" if c.state == State.QUERY_OPEN else "No", day(c.created),
               day(submitted and submitted["at"])]  # fmt: skip
        for s in STAGES:
            t = next((t for t in reversed(c.tasks) if t.base == s), None)
            row += ([ctx.assignee(t), day(t.created), day(t.completed),
                     days_between(t.created, t.completed)] if t else ["", "", "", ""])  # fmt: skip
        closed_at = closed["at"] if closed and c.state == State.CLOSED else None
        out.append([*row, days_between(c.created, closed_at)])
    return out


def summary_rows(ctx: Context) -> list[Row]:
    return [[c.site, c.subject, c.event_name, day(c.snapshot.get("onset_date")), t.stage,
             day(t.created), day(t.completed), t.status]
            for c in ctx.cases() for t in c.tasks]  # fmt: skip


KIND_WORDS = {"pdf": "PDF document", "image": "Image", "scan": "Scanned document",
              "spreadsheet": "Spreadsheet", "xlsx": "Spreadsheet", "csv": "Spreadsheet",
              "dicom": "DICOM image", "docx": "Word document", "zip": "ZIP archive"}  # fmt: skip


def submission_rows(ctx: Context) -> list[Row]:
    checklist = Checklist.for_study(ctx.paths.config, ctx.study)
    return [[c.site, c.subject, c.event_name, day(c.snapshot.get("onset_date")),
             checklist.label(d["type"]) if d["type"] else d["name"],
             KIND_WORDS.get(d["kind"], humanise(d["kind"]) if d["kind"] else "Document"),
             day(d["at"]), "", "", ""]
            for c in ctx.cases() for d in documents(ctx, c)]  # fmt: skip


# -- adjudication outcomes -------------------------------------------------------------------


OUTCOME_HEAD = ["Site ID", "Subject Number", "Event Name", "Event ID", "Event Status",
                "Task/Review Name", "Date of Adjudication", "AE Number", "Adverse Event Term",
                "Adjudicated Adverse Event Term"]  # fmt: skip


def form_fields(ctx: Context) -> list[Record]:
    """The adjudication form's questions in its order: the study's form in use, then any
    question only an earlier version asked (a case keeps the version it was assigned)."""
    out: list[Record] = []
    found = FormStore(ctx.paths, ctx.study).in_use("adjudication")
    if found:
        for s in found[1]["form"].get("sections") or []:
            out += list(s.get("fields") or [])
    seen = {f["id"] for f in out}
    for c in ctx.cases():
        for e in c.events:
            if e["type"] == "adjudication.assigned":
                path = (e["data"].get("form") or {}).get("path")
                if not path:
                    continue
                for f in ctx.ws.store.get_json(c.case_id, path).get("fields") or []:
                    if f["id"] not in seen:
                        seen.add(f["id"])
                        out.append(f)
    return out


def outcome_headers(ctx: Context) -> list[str]:
    return [*OUTCOME_HEAD, *(f["label"] for f in form_fields(ctx))]


def answer_words(f: Record, value: Any) -> str:
    """An answer as its label: an option's label, a date in the report's format."""
    if value is None or value == "":
        return ""
    if isinstance(value, list):
        return "; ".join(answer_words(f, v) for v in value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    options = {str(k): v for k, v in (f.get("options") or [])}
    if options:
        return options.get(str(value), humanise(str(value)))
    if f.get("type") == "date":
        return day(str(value))
    return str(value)


def adjudicated_term(fields: list[Record], answers: Record) -> str:
    """The adjudicated event: the form's event classification, else its first choice."""
    f = next((f for f in fields if f["id"] == "event_classification"), None) or next(
        (f for f in fields if f.get("options")), None
    )
    return answer_words(f, answers.get(f["id"])) if f else ""


def _rounds(c: Case) -> list[int]:
    return sorted({int(e["data"]["round"]) for e in c.events
                   if e["type"] == "adjudication.assigned"})  # fmt: skip


def _which(c: Case, readjudication: bool) -> int | None:
    rounds = _rounds(c)
    if not readjudication:
        return 1 if 1 in rounds else None
    later = [r for r in rounds if r > 1]
    return later[-1] if later else None


def _head(ctx: Context, c: Case, task: str, at: str, fields: list[Record],
          answers: Record) -> Row:  # fmt: skip
    return [
        c.site,
        c.subject,
        c.event_name,
        c.case_id,
        ctx.status(c),
        task,
        day(at),
        c.event_name,
        c.snapshot.get("ae_term", ""),
        adjudicated_term(fields, answers),
    ]


def latest_rows(readjudication: bool) -> Callable[[Context], list[Row]]:
    """One row per adjudicator's signed answers in the round (its latest pass)."""

    def rows(ctx: Context) -> list[Row]:
        fields = form_fields(ctx)
        out = []
        for c in ctx.cases():
            n = _which(c, readjudication)
            if n is None:
                continue
            signed: dict[str, Record] = {}
            for e in c.events:
                if e["type"] in ("adjudication.signed", "adj3.signed") and int(
                    e["data"].get("round", 0)) == n:  # fmt: skip
                    signed[str(e["data"]["slot"])] = e  # a later pass replaces an earlier one
            for slot, e in sorted(signed.items()):
                ref = e["data"].get("answers") or e["data"].get("result") or {}
                answers = ctx.ws.store.get_json(c.case_id, ref["path"]) if ref else {}
                out.append([*_head(ctx, c, round_name(n, f"Adjudication {slot}"), e["at"],
                                   fields, answers),
                            *(answer_words(f, answers.get(f["id"])) for f in fields)])  # fmt: skip
        return out

    return rows


def overall_rows(readjudication: bool) -> Callable[[Context], list[Row]]:
    """One row per event with an outcome for the round: the values the outcome holds."""

    def rows(ctx: Context) -> list[Row]:
        fields = form_fields(ctx)
        out = []
        for c in ctx.cases():
            n = _which(c, readjudication)
            derived = next((e for e in reversed(c.events) if e["type"] == "outcome.derived"
                            and int(e["data"].get("round", 0)) == n), None)  # fmt: skip
            if n is None or derived is None:
                continue
            outcome = ctx.ws.store.get_json(c.case_id, derived["data"]["outcome"]["path"])
            values = {k: v.get("value") for k, v in (outcome.get("values") or {}).items()}
            task = "Overall re-adjudication outcome" if n > 1 else "Overall adjudication outcome"
            out.append([*_head(ctx, c, task, derived["at"], fields, values),
                        *(answer_words(f, values.get(f["id"])) for f in fields)])  # fmt: skip
        return out

    return rows


# -- audit log, user roles, queries ------------------------------------------------------------


AUDIT = ("Timestamp (UTC)", "User", "Action Type", "Description", "Site", "Subject", "Event",
         "Task", "Target User", "Old Value", "New Value", "Reason", "Signature")  # fmt: skip
ACTION_TYPES = {
    "case": "Case", "edc": "EDC", "source": "Source data", "documents": "Documents",
    "document": "Documents", "upload": "Documents", "deid": "De-identification",
    "redactions": "De-identification", "submission": "Submission", "handoff": "Handoff",
    "qc": "Quality check", "quality_check": "Quality check", "query": "Query",
    "dossier": "Dossier", "narrative": "Narrative", "ai": "AI", "adjudication": "Adjudication",
    "adj3": "Adjudication", "comparison": "Adjudication", "meeting": "Committee",
    "consensus": "Committee", "committee": "Committee", "more_data": "Query",
    "outcome": "Outcome", "export": "Export", "readjudication": "Re-adjudication",
    "notification": "Notification", "ae_form": "AE form", "flow": "Study configuration",
    "study": "Study", "member": "User management", "person": "User management",
    "config": "Study configuration", "form": "Forms", "report": "Report download",
}  # fmt: skip
FORM_WORDS = {"form.created": "Form created", "form.draft_saved": "Form draft saved",
              "form.published": "Form version published"}  # fmt: skip


def _signature(rec: Record) -> str:
    sig = rec.get("signature")
    return f"{sig.get('signer', '')}: {sig.get('meaning', '')}" if isinstance(sig, dict) else ""


def _action(type_: str) -> str:
    return ACTION_TYPES.get(type_.split(".")[0], humanise(type_.split(".")[0]))


def _case_lines(ctx: Context) -> list[tuple[str, Row]]:
    out = []
    for c in ctx.cases():
        for e in visible_events(c.events, ctx.person):
            d = e.get("data") or {}
            words = event_words(e)
            task, target, old, new = "", "", "", ""
            if "slot" in d:
                task = f"Adjudication {d['slot']}"
            if e["type"] == "adjudication.reassigned":
                target, old, new = ctx.who(d.get("to", "")), ctx.who(d.get("from", "")), ctx.who(
                    d.get("to", ""))  # fmt: skip
            out.append((e["at"], [moment(e["at"]), ctx.who(e["actor"]), _action(e["type"]),
                                  words if words != e["type"] else humanise(e["type"]),
                                  c.site, c.subject, c.event_name, task, target, old, new,
                                  e.get("reason") or "", _signature(e)]))  # fmt: skip
    return out


def _study_people(ctx: Context, entries: list[Record]) -> set[str]:
    """Everyone who is, or was, a member of the study."""
    out = set(ctx.ws.people.by_id)
    for rec in entries:
        if rec["type"].startswith("member.") and entry_study(rec) == ctx.study:
            d = rec["data"]
            out.add((d.get("member") or d.get("was") or {}).get("user") or d.get("user", ""))
    return out


def _person_of(rec: Record) -> str:
    p = rec["data"].get("person")
    return p.get("id", "") if isinstance(p, dict) else str(p or "")


def _register_lines(ctx: Context) -> list[tuple[str, Row]]:
    names = ctx.names
    out = []
    entries = StudyStore(ctx.paths).entries()
    ours = _study_people(ctx, entries)
    for rec in entries:
        study = entry_study(rec)
        if study != ctx.study and not (study is None and (
                ctx.role == ADMIN
                or rec["type"].startswith("person.") and _person_of(rec) in ours)):  # fmt: skip
            continue  # another study's; a person's change: the Admin's, or the study's own
        d = rec["data"]
        target, old, new = "", "", ""
        if rec["type"].startswith("member."):
            m = d.get("member") or d.get("was") or {}
            target = names.get(m.get("user") or d.get("user", ""), "")
            old = WEB_ROLE_NAMES.get((d.get("was") or {}).get("role", ""), "")
            new = WEB_ROLE_NAMES.get((d.get("member") or {}).get("role", ""), "")
        elif rec["type"] == "person.updated":
            target = names.get(d["person"], d["person"])
            old, new = ("; ".join(f"{FIELD_WORDS.get(k, k)}: {_level(k, v[i])}"
                                  for k, v in d["changes"].items()) for i in (0, 1))  # fmt: skip
        elif rec["type"] == "person.added":
            target = d["person"]["name"]
            new = roles.ACCESS_WORDS.get(d["person"].get("access", ""), "")
        what = entry_words(rec, names)["what"]
        row = [
            moment(rec["at"]),
            ctx.who(rec["actor"]) or "System",
            _action(rec["type"]),
            what,
            "",
            "",
            "",
            "",
            target,
            old,
            new,
            rec.get("reason") or "",
            "",
        ]
        out.append((rec["at"], row))
    return out


def _level(k: str, v: Any) -> str:
    return roles.ACCESS_WORDS.get(v, str(v)) if k == "access" else str(v)


def _setup_lines(ctx: Context) -> list[tuple[str, Row]]:
    out = []
    for rec in ConfigStore(ctx.paths, ctx.study).entries():
        d = rec.get("data") or {}
        what = CONFIG_WORDS.get(rec["type"], humanise(rec["type"]))
        if d.get("version"):
            what += f": version {d['version']}"
        out.append((rec["at"], [moment(rec["at"]), ctx.who(rec["actor"]), _action(rec["type"]),
                                what, "", "", d.get("case") or "", "", "", "", "",
                                rec.get("reason") or "", ""]))  # fmt: skip
    for rec in FormStore(ctx.paths, ctx.study).entries():
        d = rec.get("data") or {}
        what = f"{FORM_WORDS.get(rec['type'], humanise(rec['type']))}: {d.get('form_id', '')}"
        if d.get("version"):
            what += f", version {d['version']}"
        out.append((rec["at"], [moment(rec["at"]), ctx.who(rec["actor"]), "Forms", what, "",
                                "", "", "", "", "", "", rec.get("reason") or "", ""]))  # fmt: skip
    return out


def downloads_log(paths: DataPaths, clock: Clock = utc_now) -> ChainedLog:
    """Every report downloaded: who, which, from which study (AUD-03)."""
    return ChainedLog(paths.root / "reports" / "downloads.jsonl", clock=clock)


def _download_lines(ctx: Context) -> list[tuple[str, Row]]:
    log = downloads_log(ctx.paths)
    if not log.path.exists():
        return []
    return [(r["at"], [moment(r["at"]), ctx.who(r["actor"]), "Report download",
                       f"{r['data']['file']} downloaded", "", "", "", "", "", "", "", "", ""])
            for r in log.records() if r["data"].get("study") == ctx.study]  # fmt: skip


def audit_rows(ctx: Context) -> list[Row]:
    """The Data Manager: everything in the study. The Database Programmer: its set-up (the
    register, configuration, forms) and downloads, no case event. The Admin: the register,
    every person's change and the downloads."""
    lines = _register_lines(ctx) + _download_lines(ctx)
    if ctx.role in ("data_manager", "database_programmer"):
        lines += _setup_lines(ctx)
    if ctx.role == "data_manager":
        lines += _case_lines(ctx)
    return [row for _, row in sorted(lines, key=lambda x: x[0])]


def roles_rows(ctx: Context) -> list[Row]:
    added: dict[str, str] = {}
    for rec in StudyStore(ctx.paths).entries(ctx.study):
        if rec["type"] == "member.added":
            added[rec["data"]["member"]["user"]] = rec["at"]
    people = {u["id"]: u for u in identities(ctx.paths.config)}
    out = []
    for uid, m in StudyStore(ctx.paths).members(ctx.study).items():
        words = WEB_ROLE_NAMES.get(m.role, m.role) + (" (committee Chair)" if m.chair else "")
        level = roles.ACCESS_WORDS[roles.access_of(people.get(uid))]
        out.append([people.get(uid, {}).get("name", uid), m.site or "", f"{words}; {level}",
                    day(added.get(uid))])  # fmt: skip
    return out


def queries_of(ctx: Context) -> list[tuple[Case, int, Record, Record | None]]:
    """Every query to a site (from the Quality Check or an adjudication's request for more
    data) with its number in the case and the submission that answered it, if any."""
    out = []
    for c in ctx.cases():
        n = 0
        for i, e in enumerate(c.events):
            if e["type"] == "query.opened":
                n += 1
                answer = next((x for x in c.events[i + 1 :] if x["type"] == "submission.signed"),
                              None)  # fmt: skip
                out.append((c, n, e, answer))
    return out


def _source(e: Record) -> str:
    return "Adjudication" if "more_data" in (e["data"].get("codes") or []) else "Quality check"


def _query_status(c: Case, answer: Record | None) -> str:
    if answer is not None:
        return "Answered"
    return "Closed" if c.state == State.WITHDRAWN else "Open"


def queries_rows(ctx: Context) -> list[Row]:
    return [[c.site, c.subject, c.event_name, f"{c.case_id}-Q{n}", _query_status(c, a),
             _source(e), ctx.who(e["actor"]), day(e["at"]), day(a and a["at"])]
            for c, n, e, a in queries_of(ctx)]  # fmt: skip


def query_detail_rows(ctx: Context) -> list[Row]:
    return [[c.site, c.subject, c.event_name, f"{c.case_id}-Q{n}", QUERY_CODES.get(code,
             humanise(code)), e["data"].get("text", ""), ctx.who(e["actor"]), day(e["at"])]
            for c, n, e, _ in queries_of(ctx) for code in e["data"].get("codes") or []]  # fmt: skip


# -- the catalogue -----------------------------------------------------------------------------


def _for(*names: str) -> frozenset[str]:
    return frozenset(names)


CASE_READERS = _for(*CASE_TEAM, "site")
SETUP_READERS = _for("data_manager", "database_programmer", ADMIN)

REPORTS: tuple[Report, ...] = (
    Report("master_tracker", "Master Tracker", "Each event with each required document: "
           "who uploaded it and when, and the Quality Check dates.", CASE_READERS,
           fixed(*MASTER), master_rows),
    Report("task_assignment", "Task Assignment", "Every stage of every event: who it is "
           "assigned to and whether it is done.", _for(*CASE_TEAM, "adjudicator"),
           fixed("Site Number", "Subject Number", "Visit/Event Name", "Review Name",
                 "Review Complete Date", "Task Status", "Assignee", "Assignee Status"),
           assignment_rows),
    Report("visit_event_workflow", "Visit Event Workflow", "One row per event: each stage's "
           "assignee, dates and turnaround in days.", _for(*CASE_TEAM), workflow_headers,
           workflow_rows),
    Report("workflow_summary", "Workflow Summary", "Every stage of every event with the date "
           "it became available, the date it was done and its status.", CASE_READERS,
           fixed("Site", "Subject", "Visit/Event Name", "Visit/Event Date", "Review Name",
                 "Review Available Date", "Review Complete Date", "Review Status"),
           summary_rows),
    Report("submission_details", "Submission Details", "Every document the sites uploaded, "
           "by event.", CASE_READERS,
           fixed("Site", "Subject", "Visit/Event Name", "Visit/Event Date", "Requirement Name",
                 "Upload Type", "Upload Date", "Override Reason", "Override Comment",
                 "Override Timestamp"), submission_rows),
    Report("latest_adjudication_outcome", "Latest Adjudication Outcome", "Each adjudicator's "
           "signed answers in the first round, in the form's order.", _for(*CASE_TEAM),
           outcome_headers, latest_rows(False)),
    Report("overall_adjudication_outcome", "Overall Adjudication Outcome", "The outcome of "
           "each event's first round, in the form's order.", _for(*CASE_TEAM),
           outcome_headers, overall_rows(False)),
    Report("latest_readjudication_outcome", "Latest Re-adjudication Outcome", "Each "
           "adjudicator's signed answers in the latest re-adjudication.", _for(*CASE_TEAM),
           outcome_headers, latest_rows(True)),
    Report("overall_readjudication_outcome", "Overall Re-adjudication Outcome", "The outcome "
           "of each event's latest re-adjudication.", _for(*CASE_TEAM), outcome_headers,
           overall_rows(True)),
    Report("audit_log", "Audit Log", "Who did what and when, read from the hash-chained "
           "logs.", SETUP_READERS, fixed(*AUDIT), audit_rows),
    Report("user_roles", "User Roles", "The study's members with their role and access "
           "level.", SETUP_READERS, fixed("User Name", "Site", "Permission/Role",
                                          "Creation Date"), roles_rows),
    Report("queries", "Queries", "Every query sent to a site and whether it was answered.",
           CASE_READERS, fixed("Site Number", "Subject Number", "Visit/Event Name", "Query ID",
                               "Query Status", "Query Source", "Raised By", "Raised Date",
                               "Response Date"), queries_rows),
    Report("query_details", "Query Details", "Each reason of each query with its text.",
           CASE_READERS, fixed("Site Number", "Subject Number", "Visit/Event Name", "Query ID",
                               "Reason", "Query Text", "Raised By", "Raised Date"),
           query_detail_rows),
)  # fmt: skip
BY_ID = {r.id: r for r in REPORTS}

# Asked for and not built, with what is missing (docs/reports.md)
NOT_BUILT = {
    "User Timing": "The tool does not record when a person opens or leaves a task, nor "
                   "inactivity, so start, end and net durations cannot be reported.",
}  # fmt: skip


class ReportRefused(Exception):
    """A report this person may not download, with a sentence they can act on."""


def available(ctx: Context) -> list[Report]:
    return [r for r in REPORTS if ctx.role in r.roles]


def build(ctx: Context, report_id: str) -> tuple[Report, list[str], list[Row]]:
    report = BY_ID.get(report_id)
    if report is None:
        raise ReportRefused(f"There is no report {report_id!r}.")
    if ctx.role not in report.roles:
        raise ReportRefused(f"The {report.name} report is not available to your role.")
    return report, report.headers(ctx), report.rows(ctx)


def file_name(study: str, report: Report, today: date) -> str:
    return f"{study}_{report.name}_{today:%Y-%m-%d}.xlsx"


def workbook(report: Report, headers: list[str], rows: list[Row]) -> bytes:
    """The sheet: the headers in bold, frozen above the rows; every value as text except a
    turnaround, a number of days."""
    wb = Workbook()
    ws = wb.active
    ws.title = report.name[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(["" if v is None else v for v in row])
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str) and cell.data_type == "f":
                cell.data_type = "s"  # typed text that starts with "=" stays text, never a formula
            elif isinstance(cell.value, float):
                cell.number_format = "0.0"  # a turnaround: days with one decimal, 0 as 0.0
    ws.freeze_panes = "A2"
    for i, h in enumerate(headers, start=1):
        width = max([len(h), *(len(str(r[i - 1])) for r in rows[:200])]) + 2
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width, 60)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
