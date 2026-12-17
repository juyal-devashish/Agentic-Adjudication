"""The Data Manager's dashboard (Nirav Darji, 16 Dec 2026; RPT-01, RPT-03): how many cases
there are, which stage each is at, what is stuck, and each adjudicator's open work.

Every number is read from the case logs (`events.jsonl`, replayed through the workflow
table), never stored or typed in. The stages and the headline counts are defined once, here:

Stages (each case is in exactly one; every workflow state belongs to one):
    Waiting for documents              EVENT_CREATED, AWAITING_DOCUMENTS
    De-identification and site review  DEIDENTIFYING, AWAITING_SITE_CONFIRMATION, SUBMITTED
    Query with the site                QUERY_OPEN
    Safety assessment                  QC_CHECKS, QC_REVIEW, NARRATIVE, NARRATIVE_REVIEW
    Waiting for adjudicators           READY_FOR_ADJUDICATION
    Adjudication                       ADJ_REVIEW, ADJ3_REVIEW, CEC_MEETING, MORE_DATA
    Outcome and export                 OUTCOME, EXPORT
    Closed                             CLOSED
    Withdrawn                          WITHDRAWN

Headline counts (they overlap; each says what it counts):
    total                       every case
    open                        not closed and not withdrawn
    awaiting_safety_assessment  the Safety Specialist's Quality Check is being prepared or
                                waits for their signature (the "Safety assessment" stage)
    adjudication_required       the safety assessment is signed and adjudication has not
                                reached an outcome ("Waiting for adjudicators" + "Adjudication")
    awaiting_adjudicator        waiting for the Data Manager to choose the adjudicators
    pending_signature           waiting for an adjudicator's, the committee's or the Chair's
                                signature
    signed                      the Chair has signed the outcome (in this round)
    reviewed_not_adjudicated    closed after the safety assessment without any adjudication.
                                Every case goes to adjudication in today's flow, so this is 0
                                until a study's flow lets the Safety Specialist close a case

Blinding (RPT-03): the dashboard shows case IDs, stages, dates and counts only; for the
adjudicators, how many open reviews each holds, never what anyone answered.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from adjud.flow3 import CHOSEN, round_of
from adjud.flow3 import chosen_of as _chosen_of
from adjud.store import FileCaseStore
from adjud.workflow import State, next_state, state_words

STAGES: tuple[tuple[str, frozenset[State]], ...] = (
    ("Waiting for documents", frozenset({State.EVENT_CREATED, State.AWAITING_DOCUMENTS})),
    ("De-identification and site review",
     frozenset({State.DEIDENTIFYING, State.AWAITING_SITE_CONFIRMATION, State.SUBMITTED})),
    ("Query with the site", frozenset({State.QUERY_OPEN})),
    ("Safety assessment",
     frozenset({State.QC_CHECKS, State.QC_REVIEW, State.NARRATIVE, State.NARRATIVE_REVIEW})),
    ("Waiting for adjudicators", frozenset({State.READY_FOR_ADJUDICATION})),
    ("Adjudication",
     frozenset({State.ADJ_REVIEW, State.ADJ3_REVIEW, State.CEC_MEETING, State.MORE_DATA})),
    ("Outcome and export", frozenset({State.OUTCOME, State.EXPORT})),
    ("Closed", frozenset({State.CLOSED})),
    ("Withdrawn", frozenset({State.WITHDRAWN})),
)  # fmt: skip
STAGE_OF = {s: name for name, states in STAGES for s in states}
ENDED = frozenset({State.CLOSED, State.WITHDRAWN})
SAFETY = dict(STAGES)["Safety assessment"]
ADJUDICATING = dict(STAGES)["Waiting for adjudicators"] | dict(STAGES)["Adjudication"]
SAFETY_SIGNED = ("quality_check.signed", "narrative.signed", "narrative.approved")

KPIS = (
    ("total", "Total cases", "Every case in the studies shown."),
    ("open", "Open", "Not closed and not withdrawn."),
    ("awaiting_safety_assessment", "Awaiting safety assessment",
     "The Safety Specialist's Quality Check is being prepared or waits for their signature."),
    ("adjudication_required", "Adjudication required",
     "Safety assessment signed; adjudication has not reached an outcome yet."),
    ("awaiting_adjudicator", "Awaiting adjudicator",
     "Waiting for you to choose the adjudicators."),
    ("pending_signature", "Pending signature",
     "Waiting for an adjudicator's, the committee's or the Chair's signature."),
    ("signed", "Signed", "The committee Chair has signed the outcome."),
    ("reviewed_not_adjudicated", "Reviewed, not adjudicated",
     "Closed after the safety assessment without adjudication (not possible in today's flow)."),
)  # fmt: skip
SERIES_DAYS = 90  # the line chart's longest span


@dataclass
class CaseFacts:
    """What the dashboard needs from one case, read from its events."""

    case_id: str
    study: str
    state: State
    stage: str
    stage_since: datetime
    created: datetime
    closed: list[datetime] = field(default_factory=list)  # each EDC acknowledgement
    ended: list[tuple[datetime, bool]] = field(default_factory=list)  # closed/withdrawn or not
    safety_signed: bool = False
    adjudicated: bool = False
    outcome_signed: bool = False
    open_reviews: list[str] = field(default_factory=list)  # adjudicators holding one
    chosen: list[str] = field(default_factory=list)  # chosen, reviews not started


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def case_facts(store: FileCaseStore, case_id: str) -> CaseFacts:
    events = store.events(case_id)
    state: State | None = None
    stage, since = "", _at(events[0]["at"])
    closed: list[datetime] = []
    ended: list[tuple[datetime, bool]] = []
    safety = adjudicated = signed = False
    for ev in events:
        state = next_state(state, ev["type"])
        if (state in ENDED) != (ended[-1][1] if ended else False):  # a re-adjudication reopens
            ended.append((_at(ev["at"]), state in ENDED))
        if STAGE_OF[state] != stage:
            stage, since = STAGE_OF[state], _at(ev["at"])
        t = ev["type"]
        if t == "export.acknowledged":
            closed.append(_at(ev["at"]))
        elif t in SAFETY_SIGNED:
            safety = True
        elif t == "adjudication.assigned":
            adjudicated, signed = True, False  # a new round: its outcome is not signed yet
        elif t == "outcome.signed":
            signed = True
    assert state is not None
    facts = CaseFacts(case_id=case_id, study=events[0]["data"].get("study") or "",
                      state=state, stage=stage, stage_since=since, created=_at(events[0]["at"]),
                      closed=closed, ended=ended, safety_signed=safety, adjudicated=adjudicated,
                      outcome_signed=signed and state in (State.OUTCOME, State.EXPORT,
                                                          State.CLOSED))  # fmt: skip
    rnd = round_of(events)
    if state == State.ADJ_REVIEW and rnd:
        facts.open_reviews = [u for slot, u in rnd.holders.items()
                              if slot in ("1", "2") and slot not in rnd.signed]  # fmt: skip
    elif state == State.ADJ3_REVIEW and rnd and "3" not in rnd.signed and "3" in rnd.holders:
        facts.open_reviews = [rnd.holders["3"]]
    elif state == State.READY_FOR_ADJUDICATION and any(e["type"] == CHOSEN for e in events):
        facts.chosen = _chosen_of(events)
    return facts


def _pending_signature(f: CaseFacts) -> bool:
    if f.state in (State.ADJ_REVIEW, State.ADJ3_REVIEW, State.CEC_MEETING):
        return True
    return f.state == State.OUTCOME and not f.outcome_signed


def kpis(facts: list[CaseFacts]) -> dict[str, int]:
    return {
        "total": len(facts),
        "open": sum(f.state not in ENDED for f in facts),
        "awaiting_safety_assessment": sum(f.state in SAFETY for f in facts),
        "adjudication_required": sum(f.state in ADJUDICATING for f in facts),
        "awaiting_adjudicator": sum(f.state == State.READY_FOR_ADJUDICATION for f in facts),
        "pending_signature": sum(_pending_signature(f) for f in facts),
        "signed": sum(f.outcome_signed for f in facts),
        "reviewed_not_adjudicated": sum(
            f.state == State.CLOSED and f.safety_signed and not f.adjudicated for f in facts
        ),
    }


def stages(facts: list[CaseFacts]) -> list[dict[str, Any]]:
    by = Counter(f.stage for f in facts)
    return [{"stage": name, "cases": by[name]} for name, _ in STAGES]


def _ended_on(f: CaseFacts, day: date) -> bool:
    """Whether the case was closed or withdrawn at the end of this day."""
    last = False
    for at, ended in f.ended:
        if at.date() > day:
            break
        last = ended
    return last


def series(facts: list[CaseFacts], today: date) -> list[dict[str, Any]]:
    """One point a day, from the first case's day (at most SERIES_DAYS back) to today:
    cases created and EDC acknowledgements that day, and at the end of the day how many
    cases exist and how many are closed or withdrawn. The totals count cases from before
    the window and follow each case's state, so a re-adjudication reopens a case and the
    last point matches the Total and Open counts."""
    if not facts:
        return []
    first = max(min(f.created.date() for f in facts), today - timedelta(days=SERIES_DAYS - 1))
    created = Counter(f.created.date() for f in facts)
    closed = Counter(d.date() for f in facts for d in f.closed)
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    return [{"date": d.isoformat(), "created": created[d], "closed": closed[d],
             "cases": sum(f.created.date() <= d for f in facts),
             "ended": sum(_ended_on(f, d) for f in facts)} for d in days]  # fmt: skip


def stuck(facts: list[CaseFacts], now: datetime, days: int) -> list[dict[str, Any]]:
    """Open cases that have been in their stage longer than `days` days, the longest first,
    grouped by stage in the stages' order."""
    out = []
    order = {name: i for i, (name, _) in enumerate(STAGES)}
    for f in facts:
        age = now - f.stage_since
        if f.state not in ENDED and age > timedelta(days=days):
            out.append({"case_id": f.case_id, "study": f.study, "stage": f.stage,
                        "state": state_words(f.state), "since": f.stage_since.isoformat(),
                        "days": age.days})  # fmt: skip
    return sorted(out, key=lambda r: (order[r["stage"]], r["since"]))


def workload(facts: list[CaseFacts], adjudicators: dict[str, str]) -> list[dict[str, Any]]:
    """Open reviews per adjudicator (signed ones drop off), and the cases they are chosen
    for whose reviews have not started. Counts only. Every adjudicator of the studies shown
    is listed, with 0 where they hold nothing."""
    reviews = Counter(u for f in facts for u in f.open_reviews)
    chosen = Counter(u for f in facts for u in f.chosen)
    people = dict(adjudicators)
    for u in (*reviews, *chosen):
        people.setdefault(u, u)
    rows = [{"user": u, "name": n, "open_reviews": reviews[u], "chosen": chosen[u]}
            for u, n in people.items()]  # fmt: skip
    return sorted(rows, key=lambda r: (-r["open_reviews"], -r["chosen"], r["name"]))


def build(stores: list[FileCaseStore], adjudicators: dict[str, str], now: datetime,
          stuck_days: int) -> dict[str, Any]:  # fmt: skip
    """The whole dashboard for the cases of these studies' stores."""
    facts = [case_facts(s, cs.case_id) for s in stores for cs in s.list_case_states()]
    facts.sort(key=lambda f: f.case_id)
    counts = kpis(facts)
    return {
        "kpis": [
            {"key": k, "label": label, "hint": hint, "value": counts[k]} for k, label, hint in KPIS
        ],  # fmt: skip
        "stages": stages(facts),
        "series": series(facts, now.date()),
        "stuck": stuck(facts, now, stuck_days),
        "workload": workload(facts, adjudicators),
    }
