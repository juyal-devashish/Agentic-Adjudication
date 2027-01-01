"""Each study's configuration, set up in the app by its Database Programmer (P-69;
docs/study-configuration.md): which reported AEs qualify, the flow's steps, how adjudicators
are assigned, AI governance, and the EDC connection.

One configuration per study, versioned like the study's forms. The Database Programmer edits
a draft, section by section; publishing it makes version n + 1, which never changes. Every
save and every publish is an entry in the study's hash-chained configuration log, with who,
when and each setting's old and new value (AUD-03); the version and draft files are written
first and referenced by path and SHA-256, never overwritten.

A case pins the version in force when it was created (`case.created` data `config_version`)
and its flow follows that version to the end (CFG-01: cases in progress keep their version)
unless the Database Programmer migrates it, which is an event in the case's log and an entry
here. A study with nothing published runs as before P-69, from its configuration folder
(`eligibility_rules.yaml`, `study.yaml`); `defaults()` shows those settings as the first draft.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from adjud import rules
from adjud.chain import ChainedLog
from adjud.events import Clock, format_time, sha256_bytes, utc_now
from adjud.paths import DataPaths
from adjud.store import json_bytes, write_atomic

Record = dict[str, Any]
SECTIONS = ("qualification", "flow", "assignment", "ai", "edc")
SECTION_WORDS = {
    "qualification": "Qualification rules",
    "flow": "Flow steps",
    "assignment": "Assignment",
    "ai": "AI governance",
    "edc": "EDC integration",
}
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ConfigRefused(Exception):
    """A configuration change that cannot be made, with a sentence a person can act on."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- 1. Qualification ------------------------------------------------------------------------


class Qualification(_Model):
    """Which reported AEs become cases: a rule set in the declarative form `adjud/rules.py`
    evaluates (no expressions, no eval), over the AE record merged with the subject's
    demographics. `rules` is the top group; `lists` are named code lists."""

    match: Literal["all", "any"] = "all"
    rules: list[dict[str, Any]] = Field(default_factory=list)
    lists: dict[str, list[str]] = Field(default_factory=dict)

    def rule_set(self, study: str, version: int | None) -> Record:
        return {"rule_set": f"{study}-QUAL", "version": version or 0,
                "context": "AE record merged with the subject's demographics",
                self.match: self.rules, "lists": self.lists}  # fmt: skip

    @model_validator(mode="after")
    def _evaluable(self) -> Qualification:
        if self.rules:
            try:  # structure only: an empty record fails the rules, never the check
                rules.evaluate({self.match: self.rules, "lists": self.lists}, {})
            except rules.RuleError as exc:
                raise ValueError(str(exc)) from exc
        return self


# -- 2. Flow steps ---------------------------------------------------------------------------

StepKey = Literal["safety_assessment", "adjudication_required", "adjudication", "chair_signature"]
STEP_WORDS = {
    "safety_assessment": "Safety assessment (the Safety Specialist's Quality Check)",
    "adjudication_required": "Adjudication required?",
    "adjudication": "Adjudication",
    "chair_signature": "Chair's signature on the outcome",
}
STEP_ORDER: tuple[StepKey, ...] = tuple(STEP_WORDS)  # type: ignore[assignment]
ALWAYS_ON = {"safety_assessment": "The Safety Specialist signs every case (P-37).",
             "adjudication": "Every case that needs adjudication is adjudicated."}  # fmt: skip


class Step(_Model):
    key: StepKey
    on: bool = True
    form_id: str | None = None  # the safety assessment or adjudication form the step uses


class Flow(_Model):
    """The steps after intake and de-identification, in order. The order is the engine's;
    a step that can be switched off says so (`ALWAYS_ON` cannot)."""

    # today's flow: every case is adjudicated, so "adjudication required?" starts off
    steps: list[Step] = Field(
        default_factory=lambda: [Step(key=k, on=k != "adjudication_required") for k in STEP_ORDER]
    )
    # "Adjudication required?": the case goes to adjudication when these rules pass;
    # otherwise it closes after the safety assessment, reviewed but not adjudicated.
    required_match: Literal["all", "any"] = "any"
    required_rules: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape(self) -> Flow:
        keys = [s.key for s in self.steps]
        if keys != list(STEP_ORDER):
            raise ValueError("the steps are, in this order: " + ", ".join(STEP_ORDER))
        for s in self.steps:
            if s.key in ALWAYS_ON and not s.on:
                raise ValueError(f"{STEP_WORDS[s.key]} cannot be switched off. {ALWAYS_ON[s.key]}")
        return self  # the rules are checked with the study's code lists (StudyConfig)

    def step(self, key: StepKey) -> Step:
        return next(s for s in self.steps if s.key == key)


# -- 3. Assignment ---------------------------------------------------------------------------

Strategy = Literal["manual", "round_robin", "least_loaded", "by_rule", "by_site"]
STRATEGY_WORDS = {
    "manual": "By hand",
    "round_robin": "Automatic: in turn (round-robin)",
    "least_loaded": "Automatic: fewest open reviews",
    "by_rule": "Automatic: by rule",
    "by_site": "Automatic: by site or country pool",
}
ADJUDICATORS_PER_CASE = (2,)  # the engine compares two independent reviews (open question)


class Pool(_Model):
    name: str
    sites: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    adjudicators: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _named(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("every pool needs a name")
        return v


class PoolRule(_Model):
    """By rule: when the AE record's `field` equals `value`, the case goes to `pool`."""

    field: str
    equals: str
    pool: str


class Assignment(_Model):
    strategy: Strategy = "manual"
    # who assigns by hand; the CEC Coordinator too (P-70, Nirav's Q6 / ASN-02)
    manual_roles: list[Literal["data_manager", "safety_specialist", "cec_coordinator"]] = Field(
        default_factory=lambda: ["data_manager"]
    )
    adjudicators_per_case: int = 2
    site_countries: dict[str, str] = Field(default_factory=dict)  # site -> country
    pools: list[Pool] = Field(default_factory=list)
    pool_rules: list[PoolRule] = Field(default_factory=list)
    default_pool: str | None = None  # by rule: when no rule matches

    @model_validator(mode="after")
    def _consistent(self) -> Assignment:
        if self.adjudicators_per_case not in ADJUDICATORS_PER_CASE:
            raise ValueError("each case has 2 adjudicators: the engine compares two reviews")
        if self.strategy == "manual" and not self.manual_roles:
            raise ValueError("choose who assigns by hand")
        names = [p.name for p in self.pools]
        if len(names) != len(set(names)):
            raise ValueError("two pools have the same name")
        for r in self.pool_rules:
            if r.pool not in names:
                raise ValueError(f"a rule sends cases to pool {r.pool!r}, which does not exist")
        if self.default_pool and self.default_pool not in names:
            raise ValueError(f"the default pool {self.default_pool!r} does not exist")
        return self


# -- 4. AI governance ------------------------------------------------------------------------


class AiGovernance(_Model):
    """AI is a paid add-on. Off: no AI call of any kind for the study, whatever the
    environment says; every AI step has its manual path. A limit of 0 is off as well; no
    limit (None) means only the study's budget in study.yaml applies. Limits count calls and
    tokens per calendar month (UTC), for the study and for each person."""

    enabled: bool = False
    study_calls_per_month: int | None = None
    study_tokens_per_month: int | None = None
    user_calls_per_month: int | None = None
    user_tokens_per_month: int | None = None

    @field_validator("study_calls_per_month", "study_tokens_per_month",
                     "user_calls_per_month", "user_tokens_per_month")  # fmt: skip
    @classmethod
    def _not_negative(cls, v: int | None) -> int | None:
        if v is not None and v < 0:
            raise ValueError("a limit is 0 or more (0 means off)")
        return v


# -- 5. EDC integration ----------------------------------------------------------------------

EdcSystem = Literal["synthetic", "medidata_rave", "other_api", "file_only"]
EDC_WORDS = {
    "synthetic": "Synthetic EDC (demo data)",
    "medidata_rave": "Medidata Rave",
    "other_api": "Another EDC with an API",
    "file_only": "No connection: file upload",
}
Frequency = Literal["manual", "webhook", "minutes", "daily"]
FREQUENCY_WORDS = {"manual": "Only when someone pulls", "webhook": "Live, when the EDC calls us",
                   "minutes": "Every few minutes", "daily": "Once a day"}  # fmt: skip
CONNECTED = ("medidata_rave", "other_api")  # need connection settings


class EdcIntegration(_Model):
    """Where AE records come from. Connection settings are the NAMES of environment
    variables, never their values: the secrets stay in the environment (.env)."""

    system: EdcSystem = "synthetic"
    url_env: str | None = None
    user_env: str | None = None
    secret_env: str | None = None
    field_map: dict[str, str] = Field(default_factory=dict)  # EDC field -> AE form variable
    frequency: Frequency = "manual"
    every_minutes: int = 5
    daily_at: str = "06:00"  # UTC

    @field_validator("url_env", "user_env", "secret_env")
    @classmethod
    def _env_name(cls, v: str | None) -> str | None:
        v = (v or "").strip() or None
        if v is not None and not ENV_NAME.match(v):
            raise ValueError(f"{v!r} is not an environment variable name (CAPITALS_AND_DIGITS)")
        return v

    @model_validator(mode="after")
    def _schedule(self) -> EdcIntegration:
        if self.frequency == "minutes" and not 1 <= self.every_minutes <= 1440:
            raise ValueError("pull every 1 to 1440 minutes")
        if self.frequency == "daily" and not TIME.match(self.daily_at):
            raise ValueError("the daily pull time is HH:MM (UTC)")
        if self.system == "file_only" and self.frequency != "manual":
            raise ValueError("without a connection, records arrive only by file upload")
        return self


class StudyConfig(_Model):
    qualification: Qualification = Field(default_factory=Qualification)
    flow: Flow = Field(default_factory=Flow)
    assignment: Assignment = Field(default_factory=Assignment)
    ai: AiGovernance = Field(default_factory=AiGovernance)
    edc: EdcIntegration = Field(default_factory=EdcIntegration)

    @model_validator(mode="after")
    def _required_rules(self) -> StudyConfig:
        """The "adjudication required?" rules, with the code lists flow3 evaluates them with."""
        f = self.flow
        if f.required_rules:
            try:  # structure only, as for the qualification
                rules.evaluate({f.required_match: f.required_rules,
                                "lists": self.qualification.lists}, {})  # fmt: skip
            except rules.RuleError as exc:
                raise ValueError(str(exc)) from exc
        return self


def defaults(config_dir: Path, study: str) -> StudyConfig:
    """The settings a study runs on before anything is published: its configuration
    folder, as a first draft (the Demo Study's eligibility rules, its AI mode, who assigns)."""
    folder = Path(config_dir) / study
    cfg = StudyConfig()
    rules_file = folder / "eligibility_rules.yaml"
    if rules_file.exists():
        r = yaml.safe_load(rules_file.read_text()) or {}
        match = "any" if "any" in r else "all"
        cfg.qualification = Qualification(match=match, rules=r.get(match) or [],
                                          lists=r.get("lists") or {})  # fmt: skip
    study_yaml = folder / "study.yaml"
    s = (yaml.safe_load(study_yaml.read_text()) or {}) if study_yaml.exists() else {}
    # AI as the server runs it before anything is published: ADJUD_AI_MODE over study.yaml
    mode = os.environ.get("ADJUD_AI_MODE") or (s.get("ai") or {}).get("mode", "off")
    cfg.ai.enabled = mode != "off"
    if (s.get("adjudication") or {}).get("safety_specialist_assigns"):
        cfg.assignment.manual_roles = ["data_manager", "safety_specialist"]
    cfg.edc.every_minutes = int(s.get("inbox_poll_minutes", 5))
    return cfg


def parse_time(text: str) -> datetime:
    """An ISO date and time; one without a zone is UTC."""
    dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    """{"a": {"b": 1}} -> {"a.b": 1}; lists stay whole (a rule list is one setting)."""
    if isinstance(obj, dict) and obj:
        out: dict[str, Any] = {}
        for k, v in obj.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    return {prefix: obj}


def changes(old: Record, new: Record) -> list[Record]:
    """Each setting that differs: {"setting", "old", "new"} (AUD-03)."""
    a, b = _flatten(old), _flatten(new)
    return [{"setting": k, "old": a.get(k), "new": b.get(k)}
            for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]  # fmt: skip


def first_error(exc: ValidationError) -> str:
    e = exc.errors()[0]
    where = " → ".join(str(x) for x in e["loc"])
    msg = str(e["msg"]).removeprefix("Value error, ")
    text = f"{where}: {msg}" if where else msg
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


@dataclass
class Published:
    version: int
    path: str
    sha256: str
    at: str  # when it was approved
    by: str  # who submitted it
    reason: str
    config: StudyConfig
    approved_by: str | None = None  # None: published before approvals (P-70)
    effective_from: str = ""  # ISO UTC; new cases take it from then on (CFG-02)
    deferred: bool = False  # approved with a later effective date


@dataclass
class Submission:
    """A draft submitted for a second person's approval (CFG-02)."""

    number: int
    path: str
    sha256: str
    at: str
    by: str
    reason: str
    config: StudyConfig
    changes: list[Record]


# The configuration log's entries in words: its audit trail and the Audit Log report
ENTRY_WORDS = {"config.draft_saved": "Draft saved",
               "config.submitted": "Version submitted for approval",
               "config.published": "Version approved", "config.rejected": "Version rejected",
               "config.withdrawn": "Submission withdrawn",
               "config.case_migrated": "Case moved to another version"}  # fmt: skip


@dataclass
class ConfigStore:
    """One study's configuration log, drafts and versions under `data/studies/<STUDY>/`."""

    paths: DataPaths
    study: str
    clock: Clock = utc_now

    @property
    def root(self) -> Path:
        return self.paths.root / "studies" / self.study

    @property
    def log(self) -> ChainedLog:
        return ChainedLog(self.root / "config.jsonl", clock=self.clock)

    def entries(self) -> list[Record]:
        return self.log.records() if self.log.path.exists() else []

    def _read(self, ref: Record) -> StudyConfig:
        data = (self.root / ref["path"]).read_bytes()
        if sha256_bytes(data) != ref["sha256"]:
            raise ConfigRefused(f"{ref['path']} does not match its recorded hash")
        return StudyConfig.model_validate_json(data)

    def versions(self) -> list[Published]:
        out = []
        for e in self.entries():
            if e["type"] == "config.published":
                d = e["data"]
                out.append(Published(d["version"], d["file"]["path"], d["file"]["sha256"],
                                     e["at"], d.get("submitted_by") or e["actor"],
                                     e.get("reason") or "", self._read(d["file"]),
                                     d.get("approved_by"),
                                     d.get("effective_from") or e["at"],
                                     "effective_from" in d))  # fmt: skip
        return out

    def published(self, version: int | None = None) -> Published | None:
        """The version in force (the latest one whose effective date has come), or a given
        version, in force or not; None before the first."""
        vs = self.versions()
        if version is not None:
            return next((v for v in vs if v.version == version), None)
        now = self.clock()
        due = [v for v in vs if not v.deferred or parse_time(v.effective_from) <= now]
        return due[-1] if due else None

    def latest(self) -> Published | None:
        """The newest approved version, even one whose effective date is still to come."""
        vs = self.versions()
        return vs[-1] if vs else None

    def pending(self) -> Submission | None:
        """The submission waiting for approval, if any (one at a time)."""
        waiting: Submission | None = None
        for e in self.entries():
            if e["type"] == "config.submitted":
                d = e["data"]
                waiting = Submission(d["number"], d["file"]["path"], d["file"]["sha256"],
                                     e["at"], e["actor"], e.get("reason") or "",
                                     self._read(d["file"]), d["changes"])  # fmt: skip
            elif e["type"] in ("config.published", "config.rejected", "config.withdrawn"):
                waiting = None
        return waiting

    def current(self) -> StudyConfig:
        """The configuration the engine uses for new cases: the latest published version,
        else the configuration folder's settings."""
        p = self.published()
        return p.config if p else defaults(self.paths.config, self.study)

    def for_case(self, version: int | None) -> StudyConfig:
        """The configuration a case runs on: the version it pinned; a case from before any
        version (or a study with none) runs on the folder's settings, as it always did."""
        p = self.published(version) if version else None
        return p.config if p else defaults(self.paths.config, self.study)

    def _base(self) -> StudyConfig:
        """What a draft is compared with: the newest approved version, else the folder."""
        p = self.latest()
        return p.config if p else defaults(self.paths.config, self.study)

    def draft(self) -> tuple[StudyConfig, bool]:
        """The working copy and whether it differs from the newest approved version."""
        last = next((e for e in reversed(self.entries())
                     if e["type"] in ("config.draft_saved", "config.published")), None)  # fmt: skip
        if last is None:
            return self.current(), False
        ref = last["data"]["file"]
        draft = self._read(ref)
        return draft, draft != self._base()

    def _write(self, rel: str, cfg: StudyConfig) -> Record:
        content = json_bytes(cfg.model_dump(mode="json"))
        write_atomic(self.root / rel, content, overwrite=False)
        return {"path": rel, "sha256": sha256_bytes(content)}

    def save_section(self, actor: str, section: str, body: Record) -> StudyConfig:
        """Replace one section of the draft; refused, with the reason, if it is invalid."""
        if section not in SECTIONS:
            raise ConfigRefused(f"There is no section {section!r}.")
        draft, _ = self.draft()
        raw = draft.model_dump(mode="json")
        try:
            new = StudyConfig.model_validate({**raw, section: body})
        except ValidationError as exc:
            raise ConfigRefused(first_error(exc)) from exc
        diff = changes(raw, new.model_dump(mode="json"))
        if not diff:
            raise ConfigRefused("Nothing has changed.")
        n = sum(e["type"] == "config.draft_saved" for e in self.entries()) + 1
        ref = self._write(f"config/draft_{n:04d}.json", new)
        self.log.append({"type": "config.draft_saved", "actor": actor,
                         "data": {"study": self.study, "section": section, "file": ref,
                                  "changes": diff}})  # fmt: skip
        return new

    def submit(self, actor: str, reason: str, problems: list[str]) -> Submission:
        """The draft goes to a second person for approval (CFG-02). `problems` are the
        go-live check's blocking findings (adjud/study_setup.py): any of them refuses it."""
        if not reason.strip():
            raise ConfigRefused("Give a reason for this version.")
        if problems:
            raise ConfigRefused("Fix these first: " + " ".join(problems))
        if self.pending() is not None:
            raise ConfigRefused("A version is already waiting for approval: approve, reject or "
                                "withdraw it first.")  # fmt: skip
        draft, changed = self.draft()
        if self.latest() is not None and not changed:
            raise ConfigRefused("The draft is the newest version: nothing to submit.")
        number = sum(e["type"] == "config.submitted" for e in self.entries()) + 1
        ref = self._write(f"config/submitted_{number:04d}.json", draft)
        diff = changes(self._base().model_dump(mode="json"), draft.model_dump(mode="json"))
        self.log.append({"type": "config.submitted", "actor": actor, "reason": reason.strip(),
                         "data": {"study": self.study, "number": number, "file": ref,
                                  "changes": diff}})  # fmt: skip
        waiting = self.pending()
        assert waiting is not None
        return waiting

    def approve(self, actor: str, problems: list[str],
                effective_from: str | None = None) -> Published:  # fmt: skip
        """A second person approves the submission: it becomes version n + 1, in force from
        `effective_from` (ISO UTC; now when not given, never in the past)."""
        waiting = self.pending()
        if waiting is None:
            raise ConfigRefused("No version is waiting for approval.")
        if actor == waiting.by:
            raise ConfigRefused("A second person approves a version: not the one who "
                                "submitted it (CFG-02).")  # fmt: skip
        if problems:
            raise ConfigRefused("Fix these first: " + " ".join(problems))
        now = self.clock()
        when = None
        if effective_from:
            try:
                when = parse_time(effective_from)
            except ValueError as exc:
                raise ConfigRefused("The effective date is a date and time (UTC).") from exc
            if when < now:
                raise ConfigRefused("The effective date cannot be in the past.")
            if when <= now:
                when = None
        before = self.latest()
        version = (before.version if before else 0) + 1
        ref = self._write(f"config/v{version}.json", waiting.config)
        self.log.append({"type": "config.published", "actor": actor, "reason": waiting.reason,
                         "data": {"study": self.study, "version": version, "file": ref,
                                  "changes": waiting.changes, "submitted_by": waiting.by,
                                  "submitted_at": waiting.at, "submission": waiting.number,
                                  "approved_by": actor,
                                  **({} if when is None else
                                     {"effective_from": format_time(when)})}})  # fmt: skip
        published = self.published(version)
        assert published is not None
        return published

    def reject(self, actor: str, reason: str) -> None:
        """A second person sends the submission back, with a reason; the draft stays."""
        waiting = self.pending()
        if waiting is None:
            raise ConfigRefused("No version is waiting for approval.")
        if actor == waiting.by:
            raise ConfigRefused("Withdraw your own submission instead of rejecting it.")
        if not reason.strip():
            raise ConfigRefused("Say why the version is rejected.")
        self.log.append(
            {
                "type": "config.rejected",
                "actor": actor,
                "reason": reason.strip(),
                "data": {"study": self.study, "submission": waiting.number},
            }
        )

    def withdraw(self, actor: str) -> None:
        """The person who submitted it takes the submission back."""
        waiting = self.pending()
        if waiting is None:
            raise ConfigRefused("No version is waiting for approval.")
        if actor != waiting.by:
            raise ConfigRefused("Only the person who submitted it withdraws it.")
        self.log.append(
            {
                "type": "config.withdrawn",
                "actor": actor,
                "data": {"study": self.study, "submission": waiting.number},
            }
        )

    def publish(self, actor: str, reason: str, problems: list[str], *, approver: str,
                effective_from: str | None = None) -> Published:  # fmt: skip
        """Submit and approve in one go, by two people: for set-up scripts and tests."""
        self.submit(actor, reason, problems)
        return self.approve(approver, problems, effective_from)

    def record_migration(self, actor: str, case_id: str, old: int | None, new: int,
                         reason: str) -> None:  # fmt: skip
        self.log.append({"type": "config.case_migrated", "actor": actor, "reason": reason,
                         "data": {"study": self.study, "case": case_id, "from": old,
                                  "to": new}})  # fmt: skip


def pinned_version(events: list[Record]) -> int | None:
    """The configuration version a case runs on: its last migration, else what it pinned
    when it was created (None: before any version, the folder's settings)."""
    version = (events[0]["data"] or {}).get("config_version") if events else None
    for e in events:
        if e["type"] == "flow.migrated":
            version = e["data"]["to"]
    return version
