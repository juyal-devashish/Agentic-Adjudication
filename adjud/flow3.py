"""Flow 3: adjudication (spec §6.5, §6.6; plan P-41 to P-49).

People adjudicate; the Data Manager assigns a case's first round (P-65); code compares and
routes. No AI takes part (P-49). The questions come only from the study's published
adjudication form, built in the form builder (P-66); a copy is fixed in the case for the
round (ADJ-01), with the case's AE form as the Data Manager last submitted it.

Automatic steps, run by the runner:
    start_round     READY_FOR_ADJUDICATION → ADJ_REVIEW after more data or for a
                    re-adjudication: the same people again. After more data the committee
                    asked for, the case returns to the committee instead (Q-06). The first
                    round is assigned by hand (P-65).
    compare         both reviews signed → every compared field agrees: OUTCOME; otherwise
                    Adjudicator 3 gets the disputed fields only (ADJ3_REVIEW, blinded)
    resolve_adj3    Adjudicator 3 matches 1 or 2 on every disputed field: OUTCOME;
                    otherwise the committee gets what is left (CEC_MEETING)
    send_more_data  MORE_DATA → a query to the site (QUERY_OPEN); its answer goes through
                    Flow 1 and the Quality Check again (D-06)

Human actions:
    add_adjudicators    the Data Manager (and the Safety Specialist where the study allows)
                        chooses the adjudicators for a case's first round (P-65); nothing
                        reaches them yet, so a choice can be removed again
    remove_adjudicator  takes a chosen adjudicator off again, before the reviews start
    start_reviews       READY_FOR_ADJUDICATION → ADJ_REVIEW once the required number is
                        chosen: the reviews open and the adjudicators are notified
    sign_review         an assigned adjudicator signs their answers (Adjudicator 1, 2 or 3)
    save_draft          an unsigned draft, seen only by its author (ASN-07)
    reassign            the CEC Coordinator moves an open review to someone else, with a reason
    request_more_data   an adjudicator (in review) or the Coordinator (for the committee),
                        signed: no query reaches the site without a person's signature
    record_meeting      the Coordinator records the committee meeting
    sign_consensus      the Chair signs the committee's decisions

A *round* is one adjudication from assignment to outcome; re-adjudication starts the
next one. A *pass* is one set of reviews within a round; more data starts the next pass,
and the earlier signed reviews stay in the record, superseded.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from adjud import rules
from adjud.ae_form import AeFormDef, related_problems
from adjud.case_ae_form import submissions as ae_form_submissions
from adjud.events import EventDraft, sha256_bytes
from adjud.form_store import FormStore
from adjud.forms import Form, FormRefused
from adjud.notify import Outbox
from adjud.signatures import SignatureRefused, sign
from adjud.store import FileCaseStore, json_bytes
from adjud.studies import people
from adjud.study_config import ConfigStore, StudyConfig, pinned_version
from adjud.workflow import State, replay

SYSTEM_CEC = "system:cec"
SYSTEM_ASSIGN = "system:assignment"  # automatic assignment by the study's strategy (P-69)
REQUIRED_CHECKED = "adjudication.required_checked"
REQUIRED_OVERRIDDEN = "adjudication.required_overridden"  # the Safety Specialist sends it on
NOT_REQUIRED = "adjudication.not_required"
NOT_REQUIRED_MEANING = "No adjudication needed: the case closes reviewed, not adjudicated"
BY_HAND = "assign_by_hand"  # an automatic strategy found too few adjudicators
REVIEW_MEANING = "Adjudication assessment"
ADJ3_MEANING = "Adjudication assessment of the disputed fields"
CONSENSUS_MEANING = "Committee consensus"
MEETING_CHANGED = "the meeting record changed since you opened it; review the new record"
MORE_DATA_MEANING = "More data requested for adjudication — a query is sent to the site"
SLOTS = ("1", "2")
REQUIRED = len(SLOTS)  # adjudicators chosen by hand for a first round (P-65)
CHOSEN = "adjudication.adjudicator_added"
UNCHOSEN = "adjudication.adjudicator_removed"


# The page a notice opens, where it is not the person's usual one
PAGES = {"consensus_to_sign": "committee", "committee_needed": "committee",
         "adjudicators_to_assign": "assignments", "outcome_to_sign": "outcome",
         "no_adjudication_to_confirm": "required"}  # fmt: skip


class Flow3Refused(Exception):
    pass


def _site_of(store: FileCaseStore, case_id: str) -> str:
    subject = store.state(case_id).subject or "--"
    return subject.split("-")[1]


@dataclass
class Round:
    """Where a case's adjudication stands, read from its events."""

    number: int
    passes: int
    form: dict[str, Any]  # {path, sha256, id, version}
    manifest: dict[str, Any]
    holders: dict[str, str]  # slot ("1", "2", "3") -> user id, after reassignments
    signed: dict[str, dict[str, Any]]  # slot -> its signing event, this pass
    disputed: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    agreed: dict[str, Any] = field(default_factory=dict)  # settled values this pass
    meeting: dict[str, Any] | None = None  # the latest meeting.recorded event
    ae_form: dict[str, Any] | None = None  # the AE form this pass's reviewers read (P-66)


def current_round(store: FileCaseStore, case_id: str) -> Round | None:
    """The latest round and pass of a case, or None before the first assignment."""
    return round_of(store.events(case_id))


def round_of(events: list[dict[str, Any]]) -> Round | None:
    """current_round from a list of events, such as the prior events under the lock."""
    starts = [i for i, e in enumerate(events) if e["type"] == "adjudication.assigned"]
    if not starts:
        return None
    first = events[starts[-1]]["data"]
    number = first["round"]
    passes = sum(events[i]["data"]["round"] == number for i in starts)
    rnd = Round(number=number, passes=passes, form=first["form"], manifest=first["manifest"],
                holders=dict(first["adjudicators"]), signed={},
                ae_form=first.get("ae_form"))  # fmt: skip
    for e in events[starts[-1] + 1 :]:
        d = e["data"]
        if e["type"] == "adjudication.reassigned":
            rnd.holders[d["slot"]] = d["to"]
        elif e["type"] in ("adjudication.signed", "adj3.signed"):
            rnd.signed[d["slot"]] = e
        elif e["type"] == "comparison.disputed":
            rnd.disputed, rnd.agreed = d["disputed"], d["agreed"]
            if d.get("adjudicator3"):
                rnd.holders["3"] = d["adjudicator3"]
        elif e["type"] == "comparison.to_committee":
            rnd.disputed = rnd.unresolved = d["disputed"]
            rnd.agreed = d["agreed"]
        elif e["type"] == "adj3.unresolved":
            rnd.unresolved = d["unresolved"]
            rnd.agreed = d["agreed"]
        elif e["type"] == "meeting.recorded":
            rnd.meeting = e
    return rnd


def chosen_of(events: list[dict[str, Any]]) -> list[str]:
    """The adjudicators chosen by hand for the first round, in the order chosen (P-65)."""
    out: list[str] = []
    for e in events:
        who = e["data"].get("adjudicator")
        if e["type"] == CHOSEN and who not in out:
            out.append(who)
        elif e["type"] == UNCHOSEN and who in out:
            out.remove(who)
    return out


def _slot(rnd: Round | None, state: State, user_id: str) -> str | None:
    if rnd is None:
        return None
    if state == State.ADJ_REVIEW:
        return next((s for s in SLOTS if rnd.holders.get(s) == user_id), None)
    if state == State.ADJ3_REVIEW and rnd.holders.get("3") == user_id:
        return "3"
    return None


def _open_slots(state: State) -> tuple[str, ...]:
    return SLOTS if state == State.ADJ_REVIEW else ("3",) if state == State.ADJ3_REVIEW else ()


def _package_current(events: list[dict[str, Any]]) -> bool:
    """The Flow 3 package was written after the latest Quality Check signature."""
    types = [e["type"] for e in events]
    signed = ("quality_check.signed", "narrative.signed", "narrative.approved")
    approvals = [i for i, t in enumerate(types) if t in signed]
    return bool(approvals) and "handoff.flow3_ready" in types[approvals[-1] :]


COMMITTEE_EVENTS = ("adj3.unresolved", "comparison.to_committee", "committee.resumed")
# The Chair signs off every outcome (P-65), so a case reaches them when its outcome is ready
OUTCOME_EVENTS = ("comparison.agreed", "adj3.resolved")


def first_visible_seq(
    store: FileCaseStore, case_id: str, user_id: str, chair: bool = False
) -> int | None:
    """The seq of the case's first event that gives this adjudicator the case (see
    `assigned_cases`), or None while they have none."""
    for e in store.events(case_id):
        d = e["data"]
        if (
            (chair and e["type"] in COMMITTEE_EVENTS + OUTCOME_EVENTS)
            or (e["type"] == "adjudication.assigned" and user_id in d["adjudicators"].values())
            or (e["type"] == "adjudication.reassigned" and d["to"] == user_id)
            or (e["type"] == "comparison.disputed" and d.get("adjudicator3") == user_id)
        ):
            return e["seq"]
    return None


def assigned_cases(store: FileCaseStore, user_id: str, chair: bool = False) -> set[str]:
    """Cases this adjudicator holds or held a review on, in any round (ACC-02); for the
    committee's Chair, also every case that went to the committee or whose outcome is
    ready for their sign-off (P-65)."""
    return {c for c in store.list_cases()
            if first_visible_seq(store, c, user_id, chair) is not None}  # fmt: skip


@dataclass
class Flow3:
    store: FileCaseStore
    config_dir: Path
    study: str = "DEMO01"
    outbox: Outbox = field(init=False)
    cfg: dict[str, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.outbox = Outbox(self.store.paths, self.study, clock=self.store.clock)
        study = yaml.safe_load((self.config_dir / self.study / "study.yaml").read_text())
        self.cfg = study.get("adjudication") or {}
        self.configs = ConfigStore(self.store.paths, self.study, self.store.clock)

    def case_config(self, case_id: str | None = None) -> StudyConfig:
        """The configuration a case runs on: the version it pinned (P-69); without a case,
        the one new cases get."""
        if case_id is None:
            return self.configs.current()
        return self.configs.for_case(pinned_version(self.store.events(case_id)))

    # -- helpers -------------------------------------------------------------------------

    def form(self, case_id: str | None = None) -> Form:
        """The round's own copy of the form (fixed for the round, ADJ-01), or the study's
        published adjudication form before the first assignment."""
        rnd = current_round(self.store, case_id) if case_id else None
        if rnd is not None:
            return Form(**self.store.get_json(case_id, rnd.form["path"]))
        return self.study_form(case_id)

    def study_form(self, case_id: str | None = None) -> Form:
        """The study's adjudication form: the one the case's configuration names for the
        adjudication step (P-69), at its latest published version; else the adjudication
        form published most recently in the form builder (P-66). The only source of the
        adjudicators' questions."""
        forms = FormStore(self.store.paths, self.study, clock=self.store.clock)
        named = self.case_config(case_id).flow.step("adjudication").form_id
        current = forms.in_use("adjudication")
        if named:
            f = forms.forms().get(named)
            if f is None or f.kind != "adjudication" or f.latest is None:
                raise Flow3Refused(f"the adjudication step uses form {named}, which is not a "
                                   "published adjudication form of this study")  # fmt: skip
            current = forms.version(named, f.latest.version)
        if current is None:
            raise Flow3Refused(
                f"study {self.study} has no published adjudication form yet: the Database "
                "Programmer builds and publishes it under Study forms"
            )
        meta, body = current
        form = AeFormDef(**body["form"])
        related = self.cfg.get("related")
        missing = related_problems(form.fields, related) if related else []
        if missing:
            raise Flow3Refused(f"the adjudication form {meta.form_id} version {meta.version} "
                               f"cannot be used: {missing[0]}")  # fmt: skip
        return Form.of(form, meta.version)

    def ae_form_ref(self, case_id: str) -> dict[str, Any] | None:
        """The case's AE form as the Data Manager last submitted it: the bound version's
        copy and the values, by path and SHA-256. None if it was never submitted."""
        subs = ae_form_submissions(self.store, case_id)
        if not subs:
            return None
        d = subs[-1]["data"]
        return {"form_id": d["form_id"], "version": d["version"], "form": d["form"],
                "values": d["values"], "submitted_at": subs[-1]["at"]}  # fmt: skip

    def users(self) -> dict[str, dict[str, Any]]:
        """The study's people in their roles in it (P-67)."""
        return people(self.store.paths, self.config_dir, self.study)

    def pool(self, case_id: str) -> list[str]:
        """Adjudicators who may review this case: never one affiliated with its site
        (ASN-03, ACC-06), in users.yaml order."""
        site = _site_of(self.store, case_id)
        return [u["id"] for u in self.users().values() if u["role"] == "adjudicator"
                and site not in [str(s) for s in u.get("affiliated_sites") or []]]  # fmt: skip

    def chair(self) -> str | None:
        return next((u["id"] for u in self.users().values()
                     if u["role"] == "adjudicator" and u.get("chair")), None)  # fmt: skip

    def _event(self, case_id: str, type_: str, actor: str, data: dict[str, Any],
               expect: Callable[[list[dict[str, Any]]], None] | None = None,
               **kw: Any) -> None:  # fmt: skip
        """Append one event; `expect(prior events)` re-checks under the case lock."""
        self.store.append_event(case_id, EventDraft(type=type_, actor=actor, data=data, **kw),
                                expect=expect)  # fmt: skip

    def _notify(self, case_id: str, to: str, template: str, actor: str) -> None:
        role = None
        if to.startswith("user:"):
            role = self.users()[to.removeprefix("user:")]["role"]
        # The Chair signs and the Coordinator records the meeting on the Committee page
        page = PAGES.get(template)
        note = self.outbox.queue(case_id, to, template, role, page)
        self._event(case_id, "notification.queued", actor,
                    {"to": to, "template": template, "id": note["id"]})  # fmt: skip

    def _user(self, user_id: str, role: str) -> dict[str, Any]:
        user = self.users().get(user_id)
        if user is None or user["role"] != role:
            raise SignatureRefused(f"only a {role.replace('_', ' ')} can do this")
        return user

    def _state(self, case_id: str) -> State:
        return self.store.state(case_id).state

    # -- automatic steps -----------------------------------------------------------------

    def _ready(self) -> list[str]:
        """READY_FOR_ADJUDICATION cases whose Flow 3 package is current: written after the
        latest Quality Check signature (a re-adjudication reuses it)."""
        out = []
        for cs in self.store.list_case_states(State.READY_FOR_ADJUDICATION):
            if _package_current(self.store.events(cs.case_id)):
                out.append(cs.case_id)
        return out

    def pending_starts(self) -> list[str]:
        """Ready cases the runner starts: more data or a re-adjudication, with the same
        people. A case's first round waits for its adjudicators to be assigned by hand."""
        return [c for c in self._ready() if current_round(self.store, c) is not None]

    def awaiting_assignment(self) -> list[str]:
        """Ready cases whose first round waits for its adjudicators (P-65), once the
        study's "adjudication required?" rules, if on, have said it needs them (P-69)."""
        return [c for c in self._ready()
                if current_round(self.store, c) is None and self._required_decided(c)]  # fmt: skip

    def _handoff(self, case_id: str) -> dict[str, str]:
        e = next(e for e in reversed(self.store.events(case_id))
                 if e["type"] == "handoff.flow3_ready")  # fmt: skip
        return e["data"]["manifest"]

    def _round_robin(self, case_id: str) -> list[str]:
        """The pool rotated by the number of first assignments made so far, study-wide:
        deterministic, and the work is spread evenly. Since P-65 it only picks Adjudicator
        3; Adjudicators 1 and 2 are assigned by hand."""
        pool = self.pool(case_id)
        if len(pool) < 2:
            raise Flow3Refused(f"{case_id}: fewer than two adjudicators may review it")
        made = sum(
            1
            for cid in self.store.list_cases()
            for e in self.store.events(cid)
            if e["type"] == "adjudication.assigned" and e["data"]["round"] == 1
            and e["data"]["pass"] == 1
        )  # fmt: skip
        k = made % len(pool)
        return pool[k:] + pool[:k]

    def start_round(self, case_id: str) -> str:
        """Open the reviews again with the same people, or return the case to the committee
        (Q-06). Returns the event type written. A first round is assigned by hand."""
        events = self.store.events(case_id)
        rnd = current_round(self.store, case_id)
        restarted = [e for e in events if e["type"] == "readjudication.started"]
        number = len(restarted) + 1
        last_start = max((i for i, e in enumerate(events)
                          if e["type"] in ("adjudication.assigned", "committee.resumed")),
                         default=-1)  # fmt: skip
        asked = [e for e in events[last_start + 1 :] if e["type"] == "more_data.requested"]
        manifest = self._handoff(case_id)
        same_round = rnd is not None and rnd.number == number
        if same_round and asked and asked[-1]["data"]["from"] == "committee":
            self._event(case_id, "committee.resumed", SYSTEM_CEC,
                        {"round": number, "manifest": manifest})  # fmt: skip
            self._notify(case_id, "role:cec_coordinator", "committee_needed", SYSTEM_CEC)
            return "committee.resumed"
        if rnd is None:
            raise Flow3Refused(f"{case_id}: a first round's adjudicators are assigned by hand")
        # more data (same round) or re-adjudication (next round): the same people
        holders = {s: rnd.holders[s] for s in SLOTS}
        self._open(case_id, SYSTEM_CEC, number, rnd, manifest, holders)
        return "adjudication.assigned"

    def _open(self, case_id: str, actor: str, number: int, rnd: Round | None,
              manifest: dict[str, str], holders: dict[str, str],
              expect: Callable[[list[dict[str, Any]]], None] | None = None) -> None:  # fmt: skip
        """Write `adjudication.assigned` (the round's form fixed, ADJ-01) and notify the
        adjudicators."""
        if rnd is not None and rnd.number == number:
            form_ref, passes = rnd.form, rnd.passes + 1
        else:
            form = self.study_form(case_id)
            rel = f"adjudication/round{number}/form_{form.form_id}_v{form.version}.json"
            sha = self.store.put_json_once(case_id, rel, form.model_dump(mode="json"))
            form_ref = {"path": rel, "sha256": sha, "id": form.form_id, "version": form.version}
            passes = 1
        data = {"round": number, "pass": passes, "form": form_ref, "manifest": manifest,
                "adjudicators": holders}  # fmt: skip
        ae_form = self.ae_form_ref(case_id)  # what every reviewer of this pass reads
        if ae_form is not None:
            data["ae_form"] = ae_form
        self._event(case_id, "adjudication.assigned", actor, data, expect)

        for slot in SLOTS:
            self._notify(case_id, f"user:{holders[slot]}", "adjudication_assigned", actor)

    # -- assignment by hand (P-65) --------------------------------------------------------------

    def assigners(self, case_id: str | None = None) -> tuple[str, ...]:
        """Who may choose a first round's adjudicators by hand: the roles the study's
        assignment names (P-69). Under an automatic strategy the Data Manager can still
        step in, which the case asks for when too few adjudicators qualify."""
        version = (pinned_version(self.store.events(case_id)) if case_id
                   else (p.version if (p := self.configs.published()) else None))  # fmt: skip
        if version is None:  # the folder's settings, as before P-69: study.yaml's switch
            ss = ("safety_specialist",) if self.cfg.get("safety_specialist_assigns") else ()
            return ("data_manager", *ss)
        a = self.case_config(case_id).assignment
        return tuple(a.manual_roles) if a.strategy == "manual" else ("data_manager",)

    def by_hand(self, case_id: str) -> bool:
        """Whether a person must assign this case: the strategy is manual, or automatic
        assignment could not find enough adjudicators."""
        if self.case_config(case_id).assignment.strategy == "manual":
            return True
        return any(e["type"] == "case.flagged" and e["data"].get("flag") == BY_HAND
                   for e in self.store.events(case_id))  # fmt: skip

    def _assigner(self, user_id: str, case_id: str | None = None) -> dict[str, Any]:
        user = self.users().get(user_id)
        if user is None or user["role"] not in self.assigners(case_id):
            who = " or the ".join(r.replace("_", " ") for r in self.assigners(case_id))
            raise SignatureRefused(f"only the {who} can assign adjudicators")
        return user

    def waits_for_assignment(self, case_id: str) -> bool:
        """The case is ready, needs adjudication, and its first round's adjudicators are not
        assigned yet."""
        return (self._state(case_id) == State.READY_FOR_ADJUDICATION
                and current_round(self.store, case_id) is None
                and self._required_decided(case_id))  # fmt: skip

    # -- "Adjudication required?" (P-69) --------------------------------------------------------

    def _required_step(self, case_id: str) -> bool:
        return self.case_config(case_id).flow.step("adjudication_required").on

    def _required_decided(self, case_id: str) -> bool:
        """The case goes to adjudication: the step is off, the rules say it is needed, or
        the Safety Specialist sent it on although they said it is not."""
        if not self._required_step(case_id):
            return True
        checked = self.required_check(case_id)
        return checked is not None and (
            checked["data"]["required"]
            or any(e["type"] == REQUIRED_OVERRIDDEN for e in self.store.events(case_id))
        )

    def required_check(self, case_id: str) -> dict[str, Any] | None:
        """The rules' check of whether the case needs adjudication, once made."""
        return next((e for e in self.store.events(case_id) if e["type"] == REQUIRED_CHECKED),
                    None)  # fmt: skip

    def waits_for_required_confirmation(self, case_id: str) -> bool:
        """The rules say the case needs no adjudication and the Safety Specialist has not
        yet confirmed it (it closes) or sent it to adjudication anyway (P-37: closing a case
        without adjudication is a medical judgement, so a person decides it, not code)."""
        if self._state(case_id) != State.READY_FOR_ADJUDICATION or not self._required_step(case_id):
            return False
        checked = self.required_check(case_id)
        return (checked is not None and not checked["data"]["required"]
                and not self._required_decided(case_id))  # fmt: skip

    def pending_decisions(self) -> list[str]:
        """Ready cases, before their first round, whose rules have not been checked."""
        ready = [c for c in self._ready() if current_round(self.store, c) is None]
        return [c for c in ready if not self._required_decided(c)]

    def decide_required(self, case_id: str) -> bool:
        """Check the study's "adjudication required?" rules on the case's AE record. Code
        checks the rules the Database Programmer set (no AI); a case they say needs no
        adjudication waits for the Safety Specialist to confirm it or send it on."""
        events = self.store.events(case_id)
        cfg = self.case_config(case_id)
        ctx = self._case_record(case_id)
        rule_set = {cfg.flow.required_match: cfg.flow.required_rules,
                    "lists": cfg.qualification.lists}  # fmt: skip
        result = rules.evaluate(rule_set, ctx) if cfg.flow.required_rules else None
        required = result is None or result["eligible"]

        def undecided(prior: list[dict[str, Any]]) -> None:
            if any(e["type"] == REQUIRED_CHECKED for e in prior) or round_of(prior):
                raise Flow3Refused("the case's need for adjudication is already decided")

        data = {"required": required, "config_version": pinned_version(events),
                "failed_rules": (result or {}).get("failed_rules", []),
                "results": (result or {}).get("results")}  # fmt: skip
        self._event(case_id, REQUIRED_CHECKED, SYSTEM_ASSIGN, data, undecided)
        if not required:
            self._notify(case_id, "role:safety_specialist", "no_adjudication_to_confirm",
                         SYSTEM_ASSIGN)  # fmt: skip
        return required

    def _confirmable(self, prior: list[dict[str, Any]]) -> None:
        if replay(prior).state != State.READY_FOR_ADJUDICATION or round_of(prior):
            raise Flow3Refused("the case is no longer waiting for this decision")
        if any(e["type"] in (REQUIRED_OVERRIDDEN, NOT_REQUIRED) for e in prior):
            raise Flow3Refused("the case's need for adjudication is already decided")

    def confirm_not_required(self, case_id: str, user_id: str, password: str,
                             reason: str) -> None:  # fmt: skip
        """The Safety Specialist signs that the case needs no adjudication: it closes,
        reviewed but not adjudicated."""
        user = self._user(user_id, "safety_specialist")
        if not self.waits_for_required_confirmation(case_id):
            raise Flow3Refused("the case is not waiting for this decision")
        if not reason.strip():
            raise Flow3Refused("say why the case needs no adjudication")
        checked = self.required_check(case_id)
        assert checked is not None
        signature = sign(user, password, NOT_REQUIRED_MEANING, [])  # nothing written yet
        self._event(case_id, NOT_REQUIRED, user_id,
                    {"reason": reason.strip(), "check_seq": checked["seq"],
                     "failed_rules": checked["data"].get("failed_rules", [])},
                    self._confirmable, signature=signature, reason=reason.strip())  # fmt: skip

    def send_to_adjudication(self, case_id: str, user_id: str, reason: str) -> None:
        """The Safety Specialist sends the case to adjudication although the rules say it is
        not needed; it is then assigned as any other case."""
        self._user(user_id, "safety_specialist")
        if not self.waits_for_required_confirmation(case_id):
            raise Flow3Refused("the case is not waiting for this decision")
        if not reason.strip():
            raise Flow3Refused("say why the case should be adjudicated")
        self._event(case_id, REQUIRED_OVERRIDDEN, user_id, {"reason": reason.strip()},
                    self._confirmable, reason=reason.strip())  # fmt: skip
        if self.by_hand(case_id):
            for r in self.assigners(case_id):
                self._notify(case_id, f"role:{r}", "adjudicators_to_assign", user_id)

    def _case_record(self, case_id: str) -> dict[str, Any]:
        """The case's latest AE record with the subject's demographics, as intake saw it."""
        snaps = [e["data"]["snapshot"] for e in self.store.events(case_id)
                 if e["type"] in ("case.created", "source.changed")]  # fmt: skip
        record = self.store.get_json(case_id, snaps[-1]["path"])
        related = self.store.get_json(case_id, "source/related_data.json")
        return {**(related.get("demographics") or {}), **record}

    def migrate(self, case_id: str, user_id: str, to: int, reason: str) -> None:
        """Move a case in progress to another configuration version (P-69, CFG-01): only
        the study's Database Programmer (P-74), with a reason; an event in
        the case's log and an entry in the configuration log."""
        from adjud import roles

        user = self.users().get(user_id)
        if user is None or not roles.may(user["role"], roles.MANAGE_STUDY):
            raise SignatureRefused("only the study's Database Programmer can migrate a case")
        if not reason.strip():
            raise Flow3Refused("give a reason for moving the case to another version")
        if self.configs.published(to) is None:
            raise Flow3Refused(f"there is no configuration version {to}")
        old = pinned_version(self.store.events(case_id))
        if old == to:
            raise Flow3Refused(f"the case already runs on version {to}")

        def unchanged(prior: list[dict[str, Any]]) -> None:
            if pinned_version(prior) != old:
                raise Flow3Refused("the case was migrated meanwhile")

        event = EventDraft(type="flow.migrated", actor=user_id, data={"from": old, "to": to},
                           reason=reason.strip())  # fmt: skip
        self.store.append_event(case_id, event, expect=unchanged)
        self.configs.record_migration(user_id, case_id, old, to, reason.strip())

    # -- automatic assignment (P-69) ------------------------------------------------------------

    def pending_auto(self) -> list[str]:
        """Cases waiting for their adjudicators under an automatic strategy."""
        return [c for c in self.awaiting_assignment() if not self.by_hand(c)]

    def _open_reviews(self) -> Counter[str]:
        """Open reviews per adjudicator across the study (counts only)."""
        load: Counter[str] = Counter()
        for cs in self.store.list_case_states():
            if cs.state not in (State.ADJ_REVIEW, State.ADJ3_REVIEW):
                continue
            rnd = current_round(self.store, cs.case_id)
            slots = ("1", "2") if cs.state == State.ADJ_REVIEW else ("3",)
            for slot in slots:
                if rnd and slot in rnd.holders and slot not in rnd.signed:
                    load[rnd.holders[slot]] += 1
        return load

    def candidates(self, case_id: str) -> tuple[list[str], str]:
        """The adjudicators the study's strategy offers for this case, best first, and
        where they came from. Never one from the case's site (ASN-03)."""
        a = self.case_config(case_id).assignment
        eligible = self.pool(case_id)
        site = _site_of(self.store, case_id)
        where = "all of the study's adjudicators"
        if a.strategy == "by_site":
            country = a.site_countries.get(site)
            pools = [p for p in a.pools if site in p.sites or (country and country in p.countries)]
            names = [u for p in pools for u in p.adjudicators]
            eligible = [u for u in dict.fromkeys(names) if u in eligible]
            where = (
                ("pool " + ", ".join(p.name for p in pools))
                if pools
                else (f"no pool for site {site}" + (f" or country {country}" if country else ""))
            )
        elif a.strategy == "by_rule":
            record = self._case_record(case_id)
            hit = next((r for r in a.pool_rules if str(record.get(r.field, "")) == r.equals), None)
            name = hit.pool if hit else a.default_pool
            pool = next((p for p in a.pools if p.name == name), None)
            eligible = [u for u in (pool.adjudicators if pool else []) if u in eligible]
            if hit:
                where = f"pool {name} ({hit.field} is {hit.equals})"
            else:
                where = f"pool {name} (no rule matched)" if name else "no pool: no rule matched"
        if a.strategy == "round_robin":
            made = sum(1 for cid in self.store.list_cases() for e in self.store.events(cid)
                       if e["type"] == "adjudication.assigned" and e["data"]["round"] == 1
                       and e["data"]["pass"] == 1)  # fmt: skip
            k = made % len(eligible) if eligible else 0
            return eligible[k:] + eligible[:k], where
        load = self._open_reviews()  # least loaded first, then in the pool's order
        return sorted(eligible, key=lambda u: (load[u], eligible.index(u))), where

    def auto_assign(self, case_id: str) -> list[str]:
        """Choose and start a first round by the study's automatic strategy, as events by
        the system (who, by which strategy, from which pool). Too few adjudicators: the case
        is flagged once and the Data Manager is asked to assign it by hand."""
        a = self.case_config(case_id).assignment
        events = self.store.events(case_id)
        self._check_assignable(events)
        if not _package_current(events):
            raise Flow3Refused("the Flow 3 package is still being written; try again shortly")
        ranked, where = self.candidates(case_id)
        if len(ranked) < a.adjudicators_per_case:
            why = f"{len(ranked)} eligible adjudicator(s) in {where}"
            flag = {"flag": BY_HAND, "strategy": a.strategy, "pool": where, "reason": why}
            self._event(case_id, "case.flagged", SYSTEM_ASSIGN, flag)
            self._notify(case_id, "role:data_manager", "adjudicators_to_assign", SYSTEM_ASSIGN)
            return []
        chosen = ranked[: a.adjudicators_per_case]
        self.study_form(case_id)  # no published adjudication form: refuse before writing
        for who in chosen:
            self._event(case_id, CHOSEN, SYSTEM_ASSIGN,
                        {"adjudicator": who, "strategy": a.strategy, "pool": where},
                        lambda prior: self._check_assignable(prior))  # fmt: skip

        def same(prior: list[dict[str, Any]]) -> None:
            self._check_assignable(prior)
            if chosen_of(prior) != chosen:
                raise Flow3Refused("the choice changed meanwhile")

        number = sum(e["type"] == "readjudication.started" for e in events) + 1
        self._open(case_id, SYSTEM_ASSIGN, number, None, self._handoff(case_id),
                   dict(zip(SLOTS, chosen, strict=True)), same)  # fmt: skip
        return chosen

    def package_ready(self, case_id: str) -> bool:
        return _package_current(self.store.events(case_id))

    def chosen(self, case_id: str) -> list[str]:
        return chosen_of(self.store.events(case_id))

    def _check_assignable(self, prior: list[dict[str, Any]]) -> None:
        if replay(prior).state != State.READY_FOR_ADJUDICATION or round_of(prior) is not None:
            raise Flow3Refused("the case is not waiting for its adjudicators")

    def _eligible(self, case_id: str, user_id: str) -> None:
        """An adjudicator, independent of the case's site (ASN-03, ACC-06)."""
        user = self.users().get(user_id)
        if user is None or user["role"] != "adjudicator":
            raise Flow3Refused(f"{user_id} is not one of the study's adjudicators")
        if user_id not in self.pool(case_id):
            raise Flow3Refused(f"{user['name']} works at the case's site and may not review it")

    def add_adjudicators(self, case_id: str, user_id: str, adjudicators: list[str]) -> None:
        """Choose adjudicators for the first round, one audited event each. Nobody is told
        and nobody sees the case until `start_reviews`."""
        self._assigner(user_id, case_id)
        self._check_assignable(self.store.events(case_id))
        if not adjudicators:
            raise Flow3Refused("choose at least one adjudicator")
        for who in adjudicators:
            self._eligible(case_id, who)
        before = self.chosen(case_id)
        if len(set(adjudicators)) != len(adjudicators) or set(adjudicators) & set(before):
            raise Flow3Refused("each adjudicator can be chosen once (ASN-04)")
        if len(before) + len(adjudicators) > REQUIRED:
            raise Flow3Refused(f"a case has {REQUIRED} adjudicators; {len(before)} already chosen")
        for who in adjudicators:
            want = chosen_of(self.store.events(case_id))

            def unchanged(prior: list[dict[str, Any]], want: list[str] = want) -> None:
                self._check_assignable(prior)
                if chosen_of(prior) != want:
                    raise Flow3Refused("the choice changed meanwhile; check it and try again")

            self._event(case_id, CHOSEN, user_id, {"adjudicator": who}, unchanged)

    def remove_adjudicator(self, case_id: str, user_id: str, adjudicator: str) -> None:
        """Take a chosen adjudicator off before the reviews start (audited)."""
        self._assigner(user_id, case_id)

        def still_chosen(prior: list[dict[str, Any]]) -> None:
            self._check_assignable(prior)
            if adjudicator not in chosen_of(prior):
                raise Flow3Refused("that adjudicator is not chosen for this case")

        still_chosen(self.store.events(case_id))
        self._event(case_id, UNCHOSEN, user_id, {"adjudicator": adjudicator}, still_chosen)

    def start_reviews(self, case_id: str, user_id: str) -> None:
        """Open the first round's reviews with the adjudicators chosen and notify them."""
        self._assigner(user_id, case_id)
        events = self.store.events(case_id)
        self._check_assignable(events)
        if not _package_current(events):
            raise Flow3Refused("the Flow 3 package is still being written; try again shortly")
        chosen = chosen_of(events)
        if len(chosen) != REQUIRED:
            raise Flow3Refused(f"choose {REQUIRED} adjudicators first; {len(chosen)} chosen")
        for who in chosen:  # users.yaml may have changed since they were chosen
            self._eligible(case_id, who)
        self.study_form(case_id)  # no published adjudication form: refuse before writing

        def same(prior: list[dict[str, Any]]) -> None:
            self._check_assignable(prior)
            if chosen_of(prior) != chosen:
                raise Flow3Refused("the choice changed meanwhile; check it and try again")

        number = sum(e["type"] == "readjudication.started" for e in events) + 1
        self._open(case_id, user_id, number, None, self._handoff(case_id),
                   dict(zip(SLOTS, chosen, strict=True)), same)  # fmt: skip

    def pending_comparisons(self) -> list[str]:
        out = []
        for cs in self.store.list_case_states(State.ADJ_REVIEW):
            rnd = current_round(self.store, cs.case_id)
            if rnd and all(s in rnd.signed for s in SLOTS):
                out.append(cs.case_id)
        for cs in self.store.list_case_states(State.ADJ3_REVIEW):
            rnd = current_round(self.store, cs.case_id)
            if rnd and "3" in rnd.signed:
                out.append(cs.case_id)
        return out

    def _answers(self, case_id: str, signed: dict[str, Any]) -> dict[str, Any]:
        return self.store.get_json(case_id, signed["data"]["answers"]["path"])

    def compare(self, case_id: str) -> str:
        """Code compares, field by field (ADJ-06 to ADJ-09). Returns the event type."""
        if self._state(case_id) == State.ADJ3_REVIEW:
            return self.resolve_adj3(case_id)
        rnd = current_round(self.store, case_id)
        form = self.form(case_id)
        a1, a2 = (self._answers(case_id, rnd.signed[s]) for s in SLOTS)
        rows = [{"field": f, "1": a1.get(f), "2": a2.get(f),
                 "agree": form.field(f).agree(a1.get(f), a2.get(f))}
                for f in form.compared_ids]  # fmt: skip
        base = f"adjudication/round{rnd.number}/pass{rnd.passes}"
        sha = self.store.put_json_once(case_id, f"{base}/comparison.json", rows)
        ref = {"path": f"{base}/comparison.json", "sha256": sha}
        disputed = form.with_dependents([r["field"] for r in rows if not r["agree"]])
        agreed = {r["field"]: r["1"] for r in rows if r["field"] not in disputed}
        if not disputed:
            self._event(case_id, "comparison.agreed", SYSTEM_CEC, {"comparison": ref})
            self._outcome_ready(case_id, SYSTEM_CEC)
            return "comparison.agreed"
        third = next((u for u in self._round_robin(case_id)
                      if u not in (rnd.holders["1"], rnd.holders["2"])), None)  # fmt: skip
        data = {"comparison": ref, "disputed": disputed, "agreed": agreed, "adjudicator3": third}
        if third is None:  # nobody left to be Adjudicator 3: the committee decides
            self._event(case_id, "comparison.to_committee", SYSTEM_CEC, data)
            self._notify(case_id, "role:cec_coordinator", "committee_needed", SYSTEM_CEC)
            return "comparison.to_committee"
        self._event(case_id, "comparison.disputed", SYSTEM_CEC, data)
        self._notify(case_id, f"user:{third}", "adj3_assigned", SYSTEM_CEC)
        return "comparison.disputed"

    def resolve_adj3(self, case_id: str) -> str:
        rnd = current_round(self.store, case_id)
        form = self.form(case_id)
        a1, a2 = (self._answers(case_id, rnd.signed[s]) for s in SLOTS)
        a3 = self._answers(case_id, rnd.signed["3"])
        rows = []
        for f in rnd.disputed:
            fld = form.field(f)
            match = "1" if fld.agree(a3.get(f), a1.get(f)) else (
                "2" if fld.agree(a3.get(f), a2.get(f)) else None)  # fmt: skip
            rows.append({"field": f, "3": a3.get(f), "matches": match})
        base = f"adjudication/round{rnd.number}/pass{rnd.passes}"
        sha = self.store.put_json_once(case_id, f"{base}/adjudicator3_result.json", rows)
        ref = {"path": f"{base}/adjudicator3_result.json", "sha256": sha}
        unresolved = [f for f in form.with_dependents([r["field"] for r in rows
                                                       if not r["matches"]])
                      if f in rnd.disputed]  # fmt: skip
        agreed = {**rnd.agreed,
                  **{r["field"]: r["3"] for r in rows if r["field"] not in unresolved}}  # fmt: skip
        if not unresolved:
            self._event(case_id, "adj3.resolved", SYSTEM_CEC, {"result": ref, "agreed": agreed})
            self._outcome_ready(case_id, SYSTEM_CEC)
            return "adj3.resolved"
        self._event(case_id, "adj3.unresolved", SYSTEM_CEC,
                    {"result": ref, "agreed": agreed, "unresolved": unresolved})  # fmt: skip
        self._notify(case_id, "role:cec_coordinator", "committee_needed", SYSTEM_CEC)
        return "adj3.unresolved"

    def send_more_data(self, case_id: str) -> None:
        """MORE_DATA → a query to the site, carrying the signed request it comes from but
        not who signed it (ACC-04)."""
        asked = next(e for e in reversed(self.store.events(case_id))
                     if e["type"] == "more_data.requested")  # fmt: skip
        self._event(case_id, "query.opened", SYSTEM_CEC,
                    {"codes": ["more_data"], "text": asked["data"]["text"],
                     "request": asked["data"]["request"]})  # fmt: skip
        subject = self.store.state(case_id).subject or "--"
        self._notify(case_id, f"site:{subject.split('-')[1]}", "query_opened", SYSTEM_CEC)

    # -- adjudicators ----------------------------------------------------------------------

    def slot_of(self, case_id: str, user_id: str) -> str | None:
        """The review this person holds in the current pass, if it is open."""
        return _slot(current_round(self.store, case_id), self._state(case_id), user_id)

    def fields_for(self, case_id: str, slot: str) -> list[str]:
        """Adjudicators 1 and 2 answer the whole form; Adjudicator 3 the disputed fields."""
        if slot == "3":
            return current_round(self.store, case_id).disputed
        return [f.id for f in self.form(case_id).fields]

    def save_draft(self, case_id: str, user_id: str, answers: dict[str, Any]) -> None:
        slot = self.slot_of(case_id, user_id)
        if slot is None or slot in current_round(self.store, case_id).signed:
            raise Flow3Refused("you have no open review on this case")
        rnd = current_round(self.store, case_id)
        base = f"adjudication/round{rnd.number}/pass{rnd.passes}/drafts"
        n = sum(1 for e in self.store.events(case_id) if e["type"] == "adjudication.draft_saved"
                and e["actor"] == user_id) + 1  # fmt: skip
        rel = f"{base}/{user_id}_v{n}.json"
        sha = self.store.put_json(case_id, rel, answers)
        self._event(case_id, "adjudication.draft_saved", user_id,
                    {"round": rnd.number, "pass": rnd.passes, "slot": slot,
                     "draft": {"path": rel, "sha256": sha}})  # fmt: skip

    def draft(self, case_id: str, user_id: str) -> dict[str, Any]:
        """This person's latest draft for the review they hold in the current pass (never
        anyone else's, nor one saved for another review, ASN-07)."""
        rnd = current_round(self.store, case_id)
        slot = self.slot_of(case_id, user_id)
        if rnd is None or slot is None:
            return {}
        e = next((e for e in reversed(self.store.events(case_id))
                  if e["type"] == "adjudication.draft_saved" and e["actor"] == user_id
                  and e["data"]["round"] == rnd.number and e["data"]["pass"] == rnd.passes
                  and e["data"]["slot"] == slot),
                 None)  # fmt: skip
        return self.store.get_json(case_id, e["data"]["draft"]["path"]) if e else {}

    def sign_review(self, case_id: str, user_id: str, password: str,
                    answers: dict[str, Any]) -> None:  # fmt: skip
        """An assigned adjudicator signs their answers. Signed answers never change."""
        slot = self.slot_of(case_id, user_id)
        rnd = current_round(self.store, case_id)
        if slot is None:
            raise Flow3Refused("you have no open review on this case")
        if slot in rnd.signed:
            raise Flow3Refused("you have already signed this review")
        form = self.form(case_id)
        try:
            clean = form.validate(answers, self.fields_for(case_id, slot),
                                  rnd.agreed if slot == "3" else None)  # fmt: skip
        except FormRefused as exc:
            raise Flow3Refused(str(exc)) from exc
        user = self._user(user_id, "adjudicator")
        base = f"adjudication/round{rnd.number}/pass{rnd.passes}"
        rel = f"{base}/review{slot}_{user_id}.json"
        sha = sha256_bytes(json_bytes(clean))  # signed first: a wrong password writes nothing
        records = [{"name": "answers", "path": rel, "sha256": sha},
                   {"name": "form", **{k: rnd.form[k] for k in ("path", "sha256")}},
                   {"name": "flow3 manifest", **rnd.manifest}]  # fmt: skip
        meaning = ADJ3_MEANING if slot == "3" else REVIEW_MEANING
        signature = sign(user, password, meaning, records)

        def still_open(prior: list[dict[str, Any]]) -> None:  # another tab, a reassignment
            now = round_of(prior)
            if (now is None or (now.number, now.passes) != (rnd.number, rnd.passes)
                    or _slot(now, replay(prior).state, user_id) != slot):  # fmt: skip
                raise Flow3Refused("you have no open review on this case")
            if slot in now.signed:
                raise Flow3Refused("you have already signed this review")

        try:
            self.store.put_json_once(case_id, rel, clean)
        except FileExistsError:  # another tab signed different answers first
            still_open(self.store.events(case_id))
            raise
        self._event(case_id, "adj3.signed" if slot == "3" else "adjudication.signed", user_id,
                    {"round": rnd.number, "pass": rnd.passes, "slot": slot,
                     "answers": {"path": rel, "sha256": sha},
                     "form": {k: rnd.form[k] for k in ("id", "version")}},
                    signature=signature, expect=still_open)  # fmt: skip

    def request_more_data(self, case_id: str, user_id: str, password: str, text: str) -> None:
        """An assigned adjudicator during review, or the Coordinator for the committee
        (ADJ-05, ADJ-13), signed: like every query, it reaches the site only on a person's
        signature (ADR 0001). The open reviews pause; the site gets a query."""
        text = text.strip()
        if not text:
            raise Flow3Refused("say what is needed")
        state = self._state(case_id)
        if state == State.ADJ_REVIEW:
            if self.slot_of(case_id, user_id) is None:
                raise Flow3Refused("only an assigned adjudicator can ask for more data")
            source, user = "review", self._user(user_id, "adjudicator")
        elif state == State.CEC_MEETING:
            source, user = "committee", self._user(user_id, "cec_coordinator")
        else:
            raise Flow3Refused("more data can be asked for during review or by the committee")
        rnd = current_round(self.store, case_id)
        request = {"from": source, "text": text, "round": rnd.number, "pass": rnd.passes}
        n = sum(e["type"] == "more_data.requested" for e in self.store.events(case_id)) + 1
        rel = f"adjudication/round{rnd.number}/more_data_v{n}.json"
        sha = sha256_bytes(json_bytes(request))  # signed first: a wrong password writes nothing
        signature = sign(user, password, MORE_DATA_MEANING,
                         [{"name": "request", "path": rel, "sha256": sha}])  # fmt: skip
        self.store.put_json_once(case_id, rel, request)
        self._event(case_id, "more_data.requested", user_id,
                    {**request, "request": {"path": rel, "sha256": sha}},
                    signature=signature)  # fmt: skip
        self._notify(case_id, "role:cec_coordinator", "more_data_requested", user_id)

    # -- CEC Coordinator and Chair ------------------------------------------------------------

    def reassign(self, case_id: str, coordinator_id: str, slot: str, to: str,
                 reason: str, expected_from: str | None = None) -> None:  # fmt: skip
        """Move an open review to another eligible adjudicator (ASN-02, ASN-07).
        `expected_from` is the holder the Coordinator saw: a page left open must not move
        another person's review."""
        self._user(coordinator_id, "cec_coordinator")
        if not reason.strip():
            raise Flow3Refused("give a reason for the reassignment")
        rnd = current_round(self.store, case_id)
        state = self._state(case_id)

        def check(now: Round | None, state: State) -> None:
            if now is None or slot not in _open_slots(state) or slot in now.signed:
                raise Flow3Refused("that review is not open")
            if expected_from is not None and now.holders.get(slot) != expected_from:
                raise Flow3Refused("that review has changed; choose again")
            if to in now.holders.values():
                raise Flow3Refused("that person already holds a review on this case")

        check(rnd, state)
        if to not in self.pool(case_id):
            raise Flow3Refused("that person may not review this case")

        def unchanged(prior: list[dict[str, Any]]) -> None:  # a signature, another reassignment
            now = round_of(prior)
            check(now, replay(prior).state)
            if ((now.number, now.passes) != (rnd.number, rnd.passes)
                    or now.holders[slot] != rnd.holders[slot]):  # fmt: skip
                raise Flow3Refused("that review is not open")

        self._event(case_id, "adjudication.reassigned", coordinator_id,
                    {"round": rnd.number, "pass": rnd.passes, "slot": slot,
                     "from": rnd.holders[slot], "to": to}, unchanged,
                    reason=reason.strip())  # fmt: skip
        self._notify(
            case_id,
            f"user:{to}",
            "adj3_assigned" if slot == "3" else "adjudication_assigned",
            coordinator_id,
        )

    def committee_fields(self, case_id: str) -> list[str]:
        return current_round(self.store, case_id).unresolved

    def record_meeting(self, case_id: str, coordinator_id: str, *, held_on: str,
                       attendees: list[str], summary: str,
                       decisions: dict[str, Any]) -> bool:  # fmt: skip
        """The meeting is held outside the tool and recorded here (ADJ-10, Q-14). True when
        it had a quorum, so the Chair is asked to sign."""
        self._user(coordinator_id, "cec_coordinator")
        if self._state(case_id) != State.CEC_MEETING:
            raise Flow3Refused("the case is not waiting for the committee")
        try:
            held = date.fromisoformat(held_on)
        except ValueError as exc:
            raise Flow3Refused("give the meeting date") from exc
        if held > self.store.clock().astimezone().date():
            raise Flow3Refused("the meeting date cannot be in the future")
        members = {u for u, v in self.users().items() if v["role"] == "adjudicator"}
        attendees = [a for a in attendees if a in members]
        if not summary.strip():
            raise Flow3Refused("write a short summary of the discussion")
        rnd = current_round(self.store, case_id)
        try:
            clean = self.form(case_id).validate(decisions, rnd.unresolved, rnd.agreed)
        except FormRefused as exc:
            raise Flow3Refused(str(exc)) from exc
        quorum = int(self.cfg.get("quorum", 3))
        meeting = {"held_on": held.isoformat(), "attendees": attendees, "quorum": quorum,
                   "quorum_met": len(attendees) >= quorum and self.chair() in attendees,
                   "summary": summary.strip(), "decisions": clean}  # fmt: skip
        n = sum(e["type"] == "meeting.recorded" for e in self.store.events(case_id)) + 1
        rel = f"adjudication/round{rnd.number}/meeting_v{n}.json"
        sha = self.store.put_json(case_id, rel, meeting)
        self._event(case_id, "meeting.recorded", coordinator_id,
                    {"round": rnd.number, "meeting": {"path": rel, "sha256": sha},
                     "quorum_met": meeting["quorum_met"]})  # fmt: skip
        if meeting["quorum_met"]:
            self._notify(case_id, f"user:{self.chair()}", "consensus_to_sign", coordinator_id)
        return meeting["quorum_met"]

    def sign_consensus(self, case_id: str, user_id: str, password: str, *,
                       shown: dict[str, Any] | None) -> None:  # fmt: skip
        """The Chair signs the committee's decisions as recorded (ADJ-12): `shown` is the
        meeting record (path and sha256) on his screen, refused if a newer one exists."""
        if user_id != self.chair():
            raise SignatureRefused("only the committee Chair can sign the consensus")
        rnd = current_round(self.store, case_id)
        if self._state(case_id) != State.CEC_MEETING or rnd.meeting is None:
            raise Flow3Refused("no meeting has been recorded yet")
        last = rnd.meeting
        resumed = [e for e in self.store.events(case_id) if e["type"] == "committee.resumed"]
        if resumed and resumed[-1]["seq"] > last["seq"]:
            raise Flow3Refused("record the meeting on the updated dossier first")
        if not last["data"]["quorum_met"]:
            raise Flow3Refused("the recorded meeting had no quorum")
        ref = last["data"]["meeting"]
        if ref != shown:
            raise Flow3Refused(MEETING_CHANGED)
        user = self.users()[user_id]
        signature = sign(user, password, CONSENSUS_MEANING, [{"name": "meeting", **ref}])

        def same_meeting(prior: list[dict[str, Any]]) -> None:
            if replay(prior).state != State.CEC_MEETING:  # signed in another tab meanwhile
                raise Flow3Refused("the case is no longer waiting for the committee")
            recorded = [e for e in prior if e["type"] == "meeting.recorded"]
            if recorded[-1]["data"]["meeting"] != ref:
                raise Flow3Refused(MEETING_CHANGED)

        data = {"round": rnd.number, "meeting": ref}
        draft = EventDraft(type="consensus.signed", actor=user_id, data=data, signature=signature)
        self.store.append_event(case_id, draft, expect=same_meeting)  # checked under the lock
        self._outcome_ready(case_id, user_id)

    def chair_signs(self, case_id: str) -> bool:
        """Whether the case's flow has the Chair's signature on the outcome (P-65, P-69)."""
        return self.case_config(case_id).flow.step("chair_signature").on

    def _outcome_ready(self, case_id: str, actor: str) -> None:
        """The outcome waits for the committee Chair's sign-off (P-65): tell them."""
        if self.chair() and self.chair_signs(case_id):
            self._notify(case_id, f"user:{self.chair()}", "outcome_to_sign", actor)
