"""Assignment by hand and the Chair's sign-off (plan P-65, Nirav Darji, 14 Dec 2026).

When a case is ready for adjudication the Data Manager chooses its adjudicators (the Safety
Specialist too where the study allows it), can take a choice off again before the reviews
start, and starts them; only then are the adjudicators told and given the case. Every
change is an audited event. Every outcome is signed off by the committee Chair, and only
the Chair, before it is exported; everyone else reads it. AI is off; nothing here calls an
API."""

from __future__ import annotations

import json

import pytest
import yaml

from adjud.agent.workspace import Workspace
from adjud.flow3 import Flow3Refused, assigned_cases, current_round
from adjud.flow4 import Flow4Refused
from adjud.integrity import rebuild_all, verify_all
from adjud.signatures import SignatureRefused
from adjud.workflow import State
from tests.test_api import client
from tests.test_flow3 import (  # noqa: F401 - uploaded is a fixture
    SS,
    answers,
    finish,
    templates,
    to_qc_review,
    uploaded,
)

DM, COORD = "dm.dana", "cec.sofia"
A, B, C = "adj.okafor", "adj.lindqvist", "adj.reyes"


@pytest.fixture
def ready(uploaded):  # noqa: F811 - the fixture imported above
    """A case whose Quality Check is signed and whose Flow 3 package is written."""
    runner, store, cid = uploaded
    text = to_qc_review(runner, store, cid)
    runner.flow2.sign_qc_pass(cid, SS, "demo", text, "Documents present")
    runner.run_case_steps()  # Flow 3 handoff
    return runner, store, cid


def types(store, cid) -> list[str]:
    return [e["type"] for e in store.events(cid)]


def test_a_ready_case_waits_for_the_data_manager_and_reaches_no_adjudicator(ready):
    runner, store, cid = ready
    for _ in range(3):  # the runner no longer assigns a first round
        runner.run_case_steps()
    assert store.state(cid).state == State.READY_FOR_ADJUDICATION
    assert "adjudication.assigned" not in types(store, cid)
    assert ("adjudicators_to_assign", "role:data_manager") in templates(store)
    assert not [t for t, to in templates(store) if t == "adjudication_assigned"]
    ws = Workspace(store.paths)
    for adj in (A, B, C):  # unassigned: no adjudicator sees the case or has a task for it
        assert cid not in assigned_cases(store, adj, chair=adj == A)
        assert cid not in {cs.case_id for cs in ws.cases(ws.people.by_id[adj])}
        assert not ws.tasks(ws.people.by_id[adj])
    (task,) = [t for t in ws.tasks(ws.people.by_id[DM]) if t.case_id == cid]
    assert (task.words, task.page) == ("Assign the adjudicators", "assignments")
    assert not [t for t in ws.tasks(ws.people.by_id["ss.anna"]) if t.case_id == cid]


def test_only_the_data_manager_assigns_unless_the_study_lets_the_safety_specialist(ready):
    runner, store, cid = ready
    f3 = runner.flow3
    for who in ("ss.anna", COORD, A, "site101.coord", "admin.lena", "dbp.omar"):
        with pytest.raises(SignatureRefused, match="only the data manager"):
            f3.add_adjudicators(cid, who, [A])
    f3.cfg = {**f3.cfg, "safety_specialist_assigns": True}  # study.yaml switch
    f3.add_adjudicators(cid, "ss.anna", [A])
    with pytest.raises(SignatureRefused):
        f3.add_adjudicators(cid, COORD, [B])
    assert f3.chosen(cid) == [A]


def test_the_required_number_distinct_people_and_independence_are_checked(ready, monkeypatch):
    runner, store, cid = ready
    f3 = runner.flow3
    with pytest.raises(Flow3Refused, match="choose 2 adjudicators first; 0 chosen"):
        f3.start_reviews(cid, DM)
    f3.add_adjudicators(cid, DM, [A])
    with pytest.raises(Flow3Refused, match="choose 2 adjudicators first; 1 chosen"):
        f3.start_reviews(cid, DM)
    with pytest.raises(Flow3Refused, match="each adjudicator can be chosen once"):
        f3.add_adjudicators(cid, DM, [A])
    with pytest.raises(Flow3Refused, match="each adjudicator can be chosen once"):
        f3.add_adjudicators(cid, DM, [B, B])
    with pytest.raises(Flow3Refused, match="a case has 2 adjudicators"):
        f3.add_adjudicators(cid, DM, [B, C])
    with pytest.raises(Flow3Refused, match="not one of the study's adjudicators"):
        f3.add_adjudicators(cid, DM, [COORD])
    users = f3.users()
    users[B] = {**users[B], "affiliated_sites": ["101"]}  # B now works at the case's site
    monkeypatch.setattr(type(f3), "users", lambda self: users)
    with pytest.raises(Flow3Refused, match="works at the case's site"):  # ASN-03
        f3.add_adjudicators(cid, DM, [B])
    assert types(store, cid).count("adjudication.adjudicator_added") == 1  # refusals write nothing


def test_a_choice_can_be_changed_before_the_reviews_start_and_every_change_is_audited(ready):
    runner, store, cid = ready
    f3 = runner.flow3
    f3.add_adjudicators(cid, DM, [A, B])
    f3.remove_adjudicator(cid, DM, B)
    with pytest.raises(Flow3Refused, match="not chosen"):
        f3.remove_adjudicator(cid, DM, B)
    f3.add_adjudicators(cid, DM, [C])
    assert not [t for t, to in templates(store) if t == "adjudication_assigned"]
    assert cid not in assigned_cases(store, C)  # chosen is not assigned: nothing reaches C yet
    f3.start_reviews(cid, DM)

    assert store.state(cid).state == State.ADJ_REVIEW
    assert current_round(store, cid).holders == {"1": A, "2": C}
    changes = [(e["type"], e["actor"], e["data"].get("adjudicator")) for e in store.events(cid)
               if e["type"].startswith("adjudication.")]  # fmt: skip
    assert changes == [
        ("adjudication.adjudicator_added", DM, A),
        ("adjudication.adjudicator_added", DM, B),
        ("adjudication.adjudicator_removed", DM, B),
        ("adjudication.adjudicator_added", DM, C),
        ("adjudication.assigned", DM, None),
    ]
    notified = sorted(to for t, to in templates(store) if t == "adjudication_assigned")
    assert notified == [f"user:{A}", f"user:{C}"]  # the newly assigned, never B
    assert cid in assigned_cases(store, A) and cid in assigned_cases(store, C)
    assert cid not in assigned_cases(store, B)
    for who in (DM,):  # once the reviews started, the choice is closed
        with pytest.raises(Flow3Refused, match="not waiting for its adjudicators"):
            f3.add_adjudicators(cid, who, [B])
        with pytest.raises(Flow3Refused, match="not waiting for its adjudicators"):
            f3.remove_adjudicator(cid, who, C)
    # the adjudicators adjudicate as before
    f3.save_draft(cid, C, {"event_confirmed": "yes"})
    assert all(r.ok for r in verify_all(store.paths)), [r.problems for r in verify_all(store.paths)]
    assert not any(r.changed for r in rebuild_all(store.paths, write=False))


def test_the_data_manager_assigns_in_the_web_app_and_others_cannot(ready):
    runner, store, cid = ready
    paths = store.paths
    dm = client(paths, DM)
    page = dm.get(f"/api/cases/{cid}/assignments").json()
    assert page["started"] is False and page["choice"]["required"] == 2
    assert {o["value"] for o in page["choice"]["eligible"]} == {A, B, C}
    assert page["choice"]["can_assign"] and page["choice"]["package_ready"]
    head = dm.get(f"/api/cases/{cid}").json()
    assert "assignments" in [t["key"] for t in head["tabs"]]
    assert head["action"] == {"tab": "assignments", "label": "Assign adjudicators"}

    for who in (COORD, "ss.anna", "site101.coord", A):
        r = client(paths, who).post(f"/api/cases/{cid}/assignments/add",
                                    json={"adjudicators": [A]})  # fmt: skip
        assert r.status_code in (403, 404), (who, r.status_code)
    assert client(paths, A).get(f"/api/cases/{cid}").status_code == 404  # not assigned yet
    assert client(paths, "ss.anna").get(f"/api/cases/{cid}/assignments").status_code == 403

    r = dm.post(f"/api/cases/{cid}/assignments/add", json={"adjudicators": [A, B]})
    assert r.status_code == 200 and r.json()["text"].startswith("2 of 2 chosen")
    r = dm.post(f"/api/cases/{cid}/assignments/remove", json={"adjudicator": B})
    assert r.json()["text"] == "Adjudicator B taken off. 1 of 2 chosen. Choose 1 more."
    assert dm.post(f"/api/cases/{cid}/assignments/start").status_code == 409
    dm.post(f"/api/cases/{cid}/assignments/add", json={"adjudicators": [C]})
    r = dm.post(f"/api/cases/{cid}/assignments/start")
    assert r.status_code == 200, r.text

    after = dm.get(f"/api/cases/{cid}/assignments").json()
    assert after["started"] and after["assigned_by"] == "Data Manager"
    assert not after["is_coordinator"]  # reassigning an open review stays the Coordinator's
    assert client(paths, A).get(f"/api/cases/{cid}/review").json()["mode"] == "open"
    assert client(paths, B).get(f"/api/cases/{cid}").status_code == 404
    entries = dm.get(f"/api/cases/{cid}/timeline").json()["entries"]
    words = [e["what"] for e in entries]
    assert words.count("Adjudicator chosen for the reviews") == 3
    assert "Adjudicator taken off before the reviews started" in words
    site_words = json.dumps(client(paths, "site101.coord").get(f"/api/cases/{cid}/timeline").json())
    assert "Adjudicator" not in site_words and "assign" not in site_words.lower()  # ACC-04


def test_the_study_config_names_the_data_manager_as_the_assigner():
    from tests.committed_config import ROOT

    study = yaml.safe_load((ROOT / "data/config/DEMO01/study.yaml").read_text())
    assert study["adjudication"]["safety_specialist_assigns"] is False


# -- the committee Chair signs off the outcome (P-65) ------------------------------------------


@pytest.fixture
def agreed(ready):
    """Adjudicators B and C (not the Chair) agree; the outcome waits for the Chair."""
    runner, store, cid = ready
    runner.flow3.add_adjudicators(cid, DM, [B, C])
    runner.flow3.start_reviews(cid, DM)
    assert client(store.paths, A).get(f"/api/cases/{cid}").status_code == 404  # not yet his
    for who in (B, C):
        runner.flow3.sign_review(cid, who, "demo", answers())
    runner.run_case_steps()  # compared: they agree
    assert store.state(cid).state == State.OUTCOME
    return runner, store, cid


def test_only_the_chair_signs_off_and_nothing_is_exported_before(agreed):
    runner, store, cid = agreed
    f4 = runner.flow4
    assert ("outcome_to_sign", f"user:{A}") in templates(store)
    for _ in range(3):  # the runner waits for the sign-off
        runner.run_case_steps()
    assert store.state(cid).state == State.OUTCOME
    assert not (store.paths.edc_exports / f"{cid}_round1.csv").exists()
    shown = f4.proposed(cid)[1]
    for who in (B, C, COORD, DM, "ss.anna", "site101.coord", "dbp.omar"):
        with pytest.raises(SignatureRefused, match="only the committee Chair"):
            f4.sign_off(cid, who, "demo", shown=shown)
    with pytest.raises(SignatureRefused):
        f4.sign_off(cid, A, "wrong", shown=shown)
    with pytest.raises(Flow4Refused, match="changed since you opened it"):
        f4.sign_off(cid, A, "demo", shown={**shown, "sha256": "sha256:0"})
    assert "outcome.signed" not in types(store, cid)  # refusals write nothing

    f4.sign_off(cid, A, "demo", shown=shown)
    (signed,) = [e for e in store.events(cid) if e["type"] == "outcome.signed"]
    assert signed["actor"] == A and signed["data"]["outcome"] == shown
    sig = signed["signature"]
    assert (
        sig["signer"] == "Adjudicator A" and "signed off by the committee Chair" in sig["meaning"]
    )
    assert [r["sha256"] for r in sig["records"]] == [shown["sha256"]]
    assert store.get_json(cid, shown["path"]) == f4.proposed(cid)[0]
    with pytest.raises(Flow4Refused, match="already signed off"):
        f4.sign_off(cid, A, "demo", shown=shown)

    finish(runner, times=3)
    assert store.state(cid).state == State.CLOSED
    (derived,) = [e for e in store.events(cid) if e["type"] == "outcome.derived"]
    assert derived["data"]["outcome"] == shown  # the file the Chair signed is the one exported
    assert derived["data"]["signed_off"] == {"event_seq": signed["seq"], "signer": "Adjudicator A"}
    at = [e["type"] for e in store.events(cid)]
    assert at.index("outcome.signed") < at.index("outcome.derived") < at.index("export.sent")
    assert all(r.ok for r in verify_all(store.paths))
    assert not any(r.changed for r in rebuild_all(store.paths, write=False))


def test_others_read_the_outcome_and_the_chair_signs_it_in_the_web_app(agreed):
    runner, store, cid = agreed
    paths = store.paths
    chair = client(paths, A)
    head = chair.get(f"/api/cases/{cid}").json()  # the case reaches him for the sign-off
    assert head["action"] == {"tab": "outcome", "label": "Sign off the outcome"}
    page = chair.get(f"/api/cases/{cid}/outcome").json()["sign_off"]
    assert page["can_sign"] and page["rows"] and page["signed"] is None
    for who in (B, COORD, DM, "ss.anna"):
        other = client(paths, who).get(f"/api/cases/{cid}/outcome").json()["sign_off"]
        assert other["rows"] == page["rows"] and other["can_sign"] is False, who  # read only
        r = client(paths, who).post(f"/api/cases/{cid}/outcome/sign-off",
                                    json={"password": "demo", "shown": page["shown"]})  # fmt: skip
        assert r.status_code == 403, who
    assert client(paths, "site101.coord").get(f"/api/cases/{cid}/outcome").status_code == 403
    r = chair.post(f"/api/cases/{cid}/outcome/sign-off",
                   json={"password": "demo", "shown": page["shown"]})  # fmt: skip
    assert r.status_code == 200, r.text
    assert (
        chair.get(f"/api/cases/{cid}/outcome")
        .json()["sign_off"]["signed"]
        .startswith("Signed off by Adjudicator A on ")
    )
    words = [
        e["what"] for e in client(paths, DM).get(f"/api/cases/{cid}/timeline").json()["entries"]
    ]
    assert "Outcome signed off by the committee Chair" in words
    finish(runner)
    rounds = client(paths, COORD).get(f"/api/cases/{cid}/outcome").json()["outcomes"]
    assert rounds[0]["signed_off"] == "Signed off by Adjudicator A, committee Chair."
