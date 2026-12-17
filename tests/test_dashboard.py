"""The Data Manager's dashboard (adjud/dashboard.py): its counts match synthetic cases seeded
in known states on known days, only a Data Manager opens it, and the study filter and the
"stuck longer than" setting work. Offline: TestClient, a fixed clock, no AI, no Slack."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from adjud.api.app import create_app
from adjud.dashboard import STAGE_OF, STAGES
from adjud.events import EventDraft
from adjud.paths import DataPaths
from adjud.store import FileCaseStore
from adjud.studies import LEGACY_STUDY, StudyStore
from adjud.workflow import State
from tests.test_ui import ROOT
from tools.reset_demo import KIT

NOW = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
OTHER = "CARD02"
OKAFOR, LINDQVIST = "adj.okafor", "adj.lindqvist"

TO_QC_REVIEW = ["edc.related_data_pulled", "documents.uploaded", "deid.completed",
                "submission.signed", "qc.started", "qc.review_needed"]  # fmt: skip
TO_READY = [*TO_QC_REVIEW, "quality_check.signed"]
CHOOSE = [("adjudication.adjudicator_added", {"adjudicator": OKAFOR}),
          ("adjudication.adjudicator_added", {"adjudicator": LINDQVIST})]  # fmt: skip
ASSIGN = ("adjudication.assigned", {"round": 1, "form": {}, "manifest": {},
                                    "adjudicators": {"1": OKAFOR, "2": LINDQVIST}})  # fmt: skip
TO_REVIEWS = [*TO_READY, *CHOOSE, ASSIGN, ("adjudication.signed", {"slot": "1"})]
TO_OUTCOME = [*TO_REVIEWS, ("adjudication.signed", {"slot": "2"}), "comparison.agreed"]
TO_CLOSE = ["outcome.signed", "outcome.derived", "export.sent", "export.acknowledged"]


class SetClock:
    """A clock set by the test; each reading moves it on a minute."""

    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        self.now += timedelta(minutes=1)
        return self.now


def day(n: int) -> datetime:
    return datetime(2026, 12, n, 9, 0, tzinfo=UTC)


def folder(tmp_path) -> DataPaths:
    """A data folder with its own copy of the config and the kit's synthetic mock EDC, and
    the Demo Study registered; no cases."""
    data = tmp_path / "data"
    shutil.copytree(ROOT / "data" / "config", data / "config")
    shutil.copytree(KIT / "edc_mock", data / "edc_mock")
    paths = DataPaths(data)
    assert StudyStore(paths).migrate()
    return paths


def seed(store: FileCaseStore, clock: SetClock, case_id: str, when: datetime,
         steps: list[Any]) -> None:  # fmt: skip
    clock.now = when
    if not (store.case_dir(case_id) / "events.jsonl").exists():
        study = case_id.rsplit("-", 1)[0]
        store.create_case(case_id, EventDraft(type="case.created", actor="system:intake", data={
            "study": study, "subject": f"{study}-101-0001", "ae_id": case_id[-4:]}))  # fmt: skip
    for step in steps:
        type_, data = (step, {}) if isinstance(step, str) else step
        store.append_event(case_id, EventDraft(type=type_, actor="system:test", data=data))


@pytest.fixture
def seeded(tmp_path) -> DataPaths:
    """Two studies. The Demo Study: one case in each of several stages, on known days.
    CARD02, where the Data Manager is Data Manager too: one case. CARD03, where she is
    the Safety Specialist: one case, which her dashboard never counts."""
    paths = folder(tmp_path)
    studies = StudyStore(paths)
    for sid, role in ((OTHER, "data_manager"), ("CARD03", "safety_specialist")):
        details = {"name": f"Study {sid}", "protocol_number": sid, "sponsor": "Synthetic Sponsor"}
        studies.create("admin.lena", sid, details, LEGACY_STUDY)
        studies.add_member("admin.lena", sid, {"user": "dm.dana", "role": role})
    clock = SetClock()
    store = FileCaseStore(paths, clock=clock)
    seed(store, clock, "DEMO01-0001", day(1), ["edc.related_data_pulled"])  # documents
    seed(store, clock, "DEMO01-0002", day(2), TO_QC_REVIEW)  # safety assessment
    seed(store, clock, "DEMO01-0003", day(3), TO_READY)  # no adjudicator chosen
    seed(store, clock, "DEMO01-0004", day(3), [*TO_READY, CHOOSE[0]])  # one chosen
    seed(store, clock, "DEMO01-0005", day(4), TO_REVIEWS)  # Adjudicator 1 signed
    seed(store, clock, "DEMO01-0006", day(5), TO_OUTCOME)  # waiting for the Chair
    seed(store, clock, "DEMO01-0007", day(1), TO_OUTCOME)
    seed(store, clock, "DEMO01-0007", day(6), TO_CLOSE)  # closed on day 6
    seed(store, clock, "DEMO01-0008", day(2), ["case.withdrawn"])
    seed(store, clock, f"{OTHER}-0001", day(6), ["edc.related_data_pulled"])
    seed(store, clock, "CARD03-0001", day(6), ["edc.related_data_pulled"])
    return paths


def client(paths: DataPaths, user: str) -> TestClient:
    app = create_app(paths, env={}, web_dist=None)
    app.state.clock = lambda: NOW
    c = TestClient(app)
    r = c.post("/api/session", json={"user_id": user, "password": "demo"})
    assert r.status_code == 200, r.text
    return c


def board(paths: DataPaths, **params: Any) -> dict[str, Any]:
    r = client(paths, "dm.dana").get("/api/dashboard", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def kpis(body: dict[str, Any]) -> dict[str, int]:
    return {k["key"]: k["value"] for k in body["kpis"]}


def test_every_state_is_in_exactly_one_stage():
    assert set(STAGE_OF) == set(State)
    assert sum(len(states) for _, states in STAGES) == len(State)


def test_the_counts_match_the_seeded_cases(seeded):
    body = board(seeded)
    assert kpis(body) == {
        "total": 9,  # 8 Demo Study cases and 1 of CARD02; none of CARD03
        "open": 7,  # all but the closed and the withdrawn
        "awaiting_safety_assessment": 1,
        "adjudication_required": 3,  # two waiting for adjudicators, one in review
        "awaiting_adjudicator": 2,
        "pending_signature": 2,  # Adjudicator 2's review, the Chair's sign-off
        "signed": 1,  # the closed case; the outcome waiting for the Chair is not signed
        "reviewed_not_adjudicated": 0,
    }
    stages = {s["stage"]: s["cases"] for s in body["stages"]}
    assert stages == {
        "Waiting for documents": 2, "De-identification and site review": 0,
        "Query with the site": 0, "Safety assessment": 1, "Waiting for adjudicators": 2,
        "Adjudication": 1, "Outcome and export": 1, "Closed": 1, "Withdrawn": 1,
    }  # fmt: skip
    assert sum(stages.values()) == kpis(body)["total"]


def test_cases_created_and_closed_per_day(seeded):
    series = board(seeded)["series"]
    assert [p["date"] for p in series] == [f"2026-12-{d:02d}" for d in range(1, 11)]
    assert [p["created"] for p in series] == [2, 2, 2, 1, 1, 1, 0, 0, 0, 0]
    assert [p["closed"] for p in series] == [0, 0, 0, 0, 0, 1, 0, 0, 0, 0]


def test_stuck_cases_by_stage_with_the_chosen_number_of_days(seeded):
    week = board(seeded, stuck_days=7)["stuck"]
    assert [(c["case_id"], c["stage"], c["days"]) for c in week] == [
        ("DEMO01-0001", "Waiting for documents", 8),
        ("DEMO01-0002", "Safety assessment", 7),
    ]
    assert {c["case_id"] for c in board(seeded, stuck_days=0)["stuck"]} == {
        "DEMO01-0001", "DEMO01-0002", "DEMO01-0003", "DEMO01-0004", "DEMO01-0005",
        "DEMO01-0006", f"{OTHER}-0001",
    }  # every open case; never the closed or the withdrawn  # fmt: skip
    assert board(seeded, stuck_days=30)["stuck"] == []


def test_adjudicator_workload_is_counts_only(seeded):
    rows = {r["user"]: r for r in board(seeded, study=LEGACY_STUDY)["workload"]}
    assert rows[LINDQVIST] == {"user": LINDQVIST, "name": rows[LINDQVIST]["name"],
                               "open_reviews": 1, "chosen": 0}  # fmt: skip
    assert (rows[OKAFOR]["open_reviews"], rows[OKAFOR]["chosen"]) == (0, 1)  # signed; chosen
    assert all(r["open_reviews"] == r["chosen"] == 0 for u, r in rows.items()
               if u not in (OKAFOR, LINDQVIST))  # fmt: skip
    assert set(rows[OKAFOR]) == {"user", "name", "open_reviews", "chosen"}  # no answers


def test_the_study_filter(seeded):
    body = board(seeded)
    assert [s["value"] for s in body["studies"]] == [LEGACY_STUDY, OTHER]  # not CARD03
    demo = kpis(board(seeded, study=LEGACY_STUDY))
    assert (demo["total"], demo["open"]) == (8, 6)
    other = board(seeded, study=OTHER)
    assert kpis(other)["total"] == 1 and other["workload"] == [
        r for r in other["workload"] if r["open_reviews"] == r["chosen"] == 0
    ]
    assert [c["case_id"] for c in board(seeded, study=OTHER, stuck_days=0)["stuck"]] == [
        f"{OTHER}-0001"
    ]
    c = client(seeded, "dm.dana")
    assert c.get("/api/dashboard", params={"study": "CARD03"}).status_code == 403
    assert c.get("/api/dashboard", params={"study": "NOPE"}).status_code == 403


@pytest.mark.parametrize("user", ["admin.lena", "dbp.omar", "ss.anna", "site101.coord",
                                  "adj.okafor", "cec.sofia"])  # fmt: skip
def test_only_the_data_manager_opens_it(seeded, user):
    r = client(seeded, user).get("/api/dashboard")
    assert r.status_code == 403
    assert "Data Manager" in r.json()["detail"]


def test_no_cases_gives_empty_lists_not_made_up_numbers(tmp_path):
    body = board(folder(tmp_path))
    assert set(kpis(body).values()) == {0}
    assert body["series"] == [] and body["stuck"] == []
    assert all(s["cases"] == 0 for s in body["stages"])


def test_stamped_with_the_time_and_the_person(seeded):
    body = board(seeded)
    assert body["as_of"] == NOW.isoformat() and body["by"] == "dm.dana"


def test_running_totals_follow_reopened_withdrawn_and_older_cases(tmp_path):
    """The line chart's totals: a re-adjudication reopens a closed case and its second
    closing is not counted twice; a withdrawn case has ended; a case from before the
    90-day window still counts. The last point matches the Total and Open counts."""
    paths = folder(tmp_path)
    clock = SetClock()
    store = FileCaseStore(paths, clock=clock)
    again = [("readjudication.started", {}),
             ("adjudication.assigned", {**ASSIGN[1], "round": 2}),
             ("adjudication.signed", {"slot": "1"}), ("adjudication.signed", {"slot": "2"}),
             "comparison.agreed", *TO_CLOSE]  # fmt: skip
    seed(store, clock, "DEMO01-0001", day(1), TO_OUTCOME)
    seed(store, clock, "DEMO01-0001", day(2), TO_CLOSE)  # closed
    seed(store, clock, "DEMO01-0001", day(3), again[:1])  # reopened
    seed(store, clock, "DEMO01-0001", day(4), again[1:])  # closed again
    seed(store, clock, "DEMO01-0002", day(1), [])
    seed(store, clock, "DEMO01-0002", day(3), ["case.withdrawn"])
    seed(store, clock, "DEMO01-0003", NOW - timedelta(days=120), ["edc.related_data_pulled"])
    body = board(paths)
    series = body["series"]
    assert len(series) == 90 and series[0]["cases"] == 1  # the old case, from day one
    dec = {p["date"][-2:]: (p["cases"], p["ended"], p["closed"]) for p in series[-10:]}
    assert dec == {"01": (3, 0, 0), "02": (3, 1, 1), "03": (3, 1, 0), "04": (3, 2, 1),
                   **{f"{d:02d}": (3, 2, 0) for d in range(5, 11)}}  # fmt: skip
    last = series[-1]
    assert last["cases"] == kpis(body)["total"] == 3
    assert last["cases"] - last["ended"] == kpis(body)["open"] == 1
