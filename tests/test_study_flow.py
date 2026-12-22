"""Flows 3 and 4 follow the case's configuration version (P-69): each assignment strategy,
"adjudication required?", the Chair's signature switched off, and versioning (a case keeps
the version it pinned unless the Database Programmer migrates it). Offline: no AI."""

from __future__ import annotations

from collections import Counter

import pytest

from adjud.agent.workspace import Workspace
from adjud.dashboard import case_facts, kpis
from adjud.documents import upload
from adjud.flow2 import Flow2Refused
from adjud.flow3 import BY_HAND, SYSTEM_ASSIGN, Flow3Refused, current_round
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.signatures import SignatureRefused
from adjud.study_config import ConfigStore
from adjud.workflow import State
from tests.test_flow3 import ROOT, SS, answers, pdf, publish_form, templates, to_qc_review
from tools.reset_demo import reset

DBP, DM, CEC = "dbp.omar", "dm.dana", "cec.sofia"
A, B, C = "adj.okafor", "adj.lindqvist", "adj.reyes"
CID = "DEMO01-0001"  # AE-001, site 101


def configure(paths: DataPaths, reason: str = "Set up in the app", **sections) -> int:
    store = ConfigStore(paths, "DEMO01")
    for section, body in sections.items():
        store.save_section(DBP, section, body)
    return store.publish(DBP, reason, [], approver="admin.lena").version


def start(tmp_path, clock, **sections):
    """The short demo with this configuration published before the import, so its cases
    pin it; the MI adjudication form; DEMO01-0001's documents uploaded."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    paths = DataPaths(data)
    reset(paths, preload=True)
    publish_form(paths)
    if sections:
        configure(paths, **sections)
    runner = Runner(paths, clock=clock)
    runner.run_once()
    store = runner.pipeline.store
    assert runner.pipeline.case_for("DEMO01|DEMO01-101-0001|AE-001") == CID
    files = [("summary.pdf", pdf("DISCHARGE SUMMARY\nChest pain.")),
             ("ecg.pdf", pdf("ECG REPORT\nST elevation."))]  # fmt: skip
    upload(store, CID, files, "site101.coord")
    return runner, store


def to_ready(runner, store, cid: str = CID) -> None:
    """De-identification, the site's signature, the Quality Check signed, the Flow 3
    package: the case is READY_FOR_ADJUDICATION, nothing more."""
    text = to_qc_review(runner, store, cid)
    runner.flow2.sign_qc_pass(cid, SS, "demo", text, "Documents present")
    runner.run_case_steps()  # Flow 3 handoff (and, under a strategy, the next steps)


def holders(store, cid: str = CID) -> list[str]:
    rnd = current_round(store, cid)
    return [rnd.holders[s] for s in ("1", "2")] if rnd else []


def chosen_by(store, cid: str = CID) -> list[dict]:
    return [e for e in store.events(cid) if e["type"] == "adjudication.adjudicator_added"]


def test_by_hand_the_role_the_study_names_assigns(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={
        "strategy": "manual", "manual_roles": ["safety_specialist"]})  # fmt: skip
    to_ready(runner, store)
    f3 = runner.flow3
    assert f3.waits_for_assignment(CID) and f3.by_hand(CID)
    assert f3.assigners(CID) == ("safety_specialist",)
    with pytest.raises(SignatureRefused, match="only the safety specialist"):
        f3.add_adjudicators(CID, DM, [A])
    f3.add_adjudicators(CID, SS, [A, B])
    f3.start_reviews(CID, SS)
    assert holders(store) == [A, B]
    # AI is off in a published configuration unless switched on: every agent step was
    # blocked, logged, and the case went on by its manual path
    blocked = [e["data"]["function"] for e in store.events(CID) if e["type"] == "ai.blocked"]
    assert "narrative" in blocked
    assert not any(e["type"] == "ai.called" for e in store.events(CID))


def test_the_cec_coordinator_can_be_the_one_who_assigns(tmp_path, clock):
    """P-70 (Nirav's Q6, ASN-02): the study can name the CEC Coordinator to assign by hand;
    they get the task, and the Data Manager is refused."""
    runner, store = start(tmp_path, clock, assignment={
        "strategy": "manual", "manual_roles": ["cec_coordinator"]})  # fmt: skip
    to_ready(runner, store)
    f3 = runner.flow3
    assert f3.assigners(CID) == ("cec_coordinator",)
    ws = Workspace(store.paths)
    (task,) = [t for t in ws.tasks(ws.people.by_id[CEC]) if t.case_id == CID]
    assert (task.words, task.page) == ("Assign the adjudicators", "assignments")
    assert ("adjudicators_to_assign", "role:cec_coordinator") in templates(store)
    with pytest.raises(SignatureRefused, match="only the cec coordinator"):
        f3.add_adjudicators(CID, DM, [A])
    f3.add_adjudicators(CID, CEC, [A, B])
    f3.start_reviews(CID, CEC)
    assert holders(store) == [A, B]


ASSESSMENT = {"serious": "Y", "seriousness_criteria": ["hospitalisation"],
              "expectedness": "unexpected", "causality_drug": "related",
              "assessment_date": "2026-11-05"}  # fmt: skip


def test_the_safety_specialist_signs_the_safety_assessment_with_the_qc_pass(tmp_path, clock):
    """P-70 (Nirav's Q8): when the configuration names a safety assessment form, the Safety
    Specialist fills it at the Quality Check and one signature covers it with the pass and
    the narrative; the Flow 3 manifest lists it by path and hash."""
    steps = [{"key": "safety_assessment", "form_id": "safety_assessment"},
             {"key": "adjudication_required", "on": False}, {"key": "adjudication"},
             {"key": "chair_signature"}]  # fmt: skip
    runner, store = start(tmp_path, clock, flow={"steps": steps})
    text = to_qc_review(runner, store, CID)
    f2 = runner.flow2
    with pytest.raises(Flow2Refused, match="complete the safety assessment: Is the event serious"):
        f2.sign_qc_pass(CID, SS, "demo", text, "Documents present")
    with pytest.raises(Flow2Refused, match="complete the safety assessment"):
        f2.sign_qc_pass(CID, SS, "demo", text, "Documents present", {**ASSESSMENT, "serious": "X"})
    f2.sign_qc_pass(CID, SS, "demo", text, "Documents present", ASSESSMENT)
    signed = next(e for e in store.events(CID) if e["type"] == "quality_check.signed")
    ref = signed["data"]["assessment"]
    assert (ref["path"], ref["form_id"]) == ("safety/assessment_v1.json", "safety_assessment")
    assert {"name": "safety assessment", "path": ref["path"], "sha256": ref["sha256"]} in (
        signed["signature"]["records"])  # fmt: skip
    filled = store.get_json(CID, ref["path"])
    assert filled["answers"]["causality_drug"] == "related"
    assert filled["answers"]["comment"] is None  # every field, empty ones as None
    runner.run_case_steps()
    ready = next(e for e in store.events(CID) if e["type"] == "handoff.flow3_ready")
    assert store.get_json(CID, ready["data"]["manifest"]["path"])["safety_assessment"] == ref


def test_the_quality_check_page_sends_the_form_and_takes_the_answers(tmp_path, clock):
    """Through the API, as the web app does: options as {value, label}, like every form the
    app shows (routes_forms.form_json)."""
    from tests.test_api import client

    steps = [{"key": "safety_assessment", "form_id": "safety_assessment"},
             {"key": "adjudication_required", "on": False}, {"key": "adjudication"},
             {"key": "chair_signature"}]  # fmt: skip
    runner, store = start(tmp_path, clock, flow={"steps": steps})
    text = to_qc_review(runner, store, CID)
    ss = client(store.paths, SS)
    page = ss.get(f"/api/cases/{CID}/qc").json()
    fields = {f["id"]: f for s in page["assessment"]["form"]["sections"] for f in s["fields"]}
    assert fields["serious"]["options"] == [{"value": "Y", "label": "Yes"},
                                            {"value": "N", "label": "No"}]  # fmt: skip
    body = {"password": "demo", "narrative": text, "reason": "Documents present"}
    refused = ss.post(f"/api/cases/{CID}/qc/pass", json=body)
    assert refused.status_code == 409 and "safety assessment" in refused.json()["detail"]
    done = ss.post(f"/api/cases/{CID}/qc/pass", json={**body, "assessment": ASSESSMENT})
    assert done.status_code == 200, done.text


def test_without_a_named_form_the_quality_check_is_as_before(tmp_path, clock):
    runner, store = start(tmp_path, clock)  # the folder's settings: no form named
    assert runner.flow2.assessment_form(CID) is None


def test_round_robin_assigns_automatically_as_the_system(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={"strategy": "round_robin"})
    to_ready(runner, store)
    runner.run_case_steps()  # the runner assigns; nobody is asked
    assert store.state(CID).state == State.ADJ_REVIEW
    assert holders(store) == [A, B]  # the first case: the pool in order
    picks = chosen_by(store)
    assert {e["actor"] for e in picks} == {SYSTEM_ASSIGN}
    assert {e["data"]["strategy"] for e in picks} == {"round_robin"}
    assigned = next(e for e in store.events(CID) if e["type"] == "adjudication.assigned")
    assert assigned["actor"] == SYSTEM_ASSIGN


def test_least_loaded_takes_the_adjudicators_with_fewest_open_reviews(tmp_path, clock, monkeypatch):
    runner, store = start(tmp_path, clock, assignment={"strategy": "least_loaded"})
    to_ready(runner, store)
    monkeypatch.setattr(runner.flow3, "_open_reviews", lambda: Counter({A: 3, B: 1}))
    assert runner.flow3.candidates(CID)[0] == [C, B, A]
    runner.run_case_steps()
    assert holders(store) == [C, B]


@pytest.mark.parametrize("pools", [
    {"pools": [{"name": "Larkfield", "sites": ["101"], "adjudicators": [C, B]},
               {"name": "Brennan", "sites": ["102"], "adjudicators": [A, B]}]},
    {"site_countries": {"101": "UK", "102": "UK", "104": "DE"},
     "pools": [{"name": "UK", "countries": ["UK"], "adjudicators": [C, B]},
               {"name": "Germany", "countries": ["DE"], "adjudicators": [A, B]}]},
])  # fmt: skip
def test_by_site_or_country_takes_the_case_sites_pool(tmp_path, clock, pools):
    runner, store = start(tmp_path, clock, assignment={"strategy": "by_site", **pools})
    to_ready(runner, store)
    runner.run_case_steps()
    assert sorted(holders(store)) == sorted([C, B])  # never A: not in the case's pool
    assert all("pool" in e["data"] and A not in e["data"]["pool"] for e in chosen_by(store))


def test_by_rule_sends_the_case_to_the_pool_its_record_matches(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={
        "strategy": "by_rule",
        "pools": [{"name": "MI", "adjudicators": [B, C]},
                  {"name": "General", "adjudicators": [A, B]}],
        "pool_rules": [{"field": "pt_code", "equals": "90000101", "pool": "MI"}],
        "default_pool": "General"})  # fmt: skip
    to_ready(runner, store)
    runner.run_case_steps()
    assert sorted(holders(store)) == [B, C]
    assert chosen_by(store)[0]["data"]["pool"] == "pool MI (pt_code is 90000101)"


def test_too_few_adjudicators_in_the_pool_falls_back_to_the_data_manager(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={"strategy": "by_site", "pools": [
        {"name": "Larkfield", "sites": ["101"], "adjudicators": [C]}]})  # fmt: skip
    to_ready(runner, store)
    runner.run_case_steps()
    f3 = runner.flow3
    assert store.state(CID).state == State.READY_FOR_ADJUDICATION
    [flag] = [e for e in store.events(CID) if e["data"].get("flag") == BY_HAND]
    assert flag["data"]["reason"] == "1 eligible adjudicator(s) in pool Larkfield"
    assert f3.by_hand(CID) and f3.pending_auto() == []  # asked once, not every tick
    assert ("adjudicators_to_assign", "role:data_manager") in templates(store)
    f3.add_adjudicators(CID, DM, [A, C])
    f3.start_reviews(CID, DM)
    assert holders(store) == [A, C]


NOT_FATAL = {
    "steps": [{"key": "safety_assessment"}, {"key": "adjudication_required", "on": True},
              {"key": "adjudication"}, {"key": "chair_signature"}],
    "required_rules": [{"id": "F1", "description": "Fatal", "field": "outcome",
                        "equals": "FATAL"}]}  # fmt: skip


def test_a_case_the_rules_do_not_need_adjudicated_waits_for_the_safety_specialist(tmp_path, clock):
    """P-70: code checks the rules; closing without adjudication is the Safety Specialist's
    signed decision (P-37), never an automatic one."""
    runner, store = start(tmp_path, clock, flow=NOT_FATAL)
    to_ready(runner, store)
    runner.run_case_steps()  # the rules are checked: AE-001 recovered, not fatal
    runner.run_case_steps()  # and nothing closes it on a later tick
    assert store.state(CID).state == State.READY_FOR_ADJUDICATION
    checked = next(e for e in store.events(CID) if e["type"] == "adjudication.required_checked")
    assert checked["data"]["required"] is False and checked["data"]["failed_rules"] == ["F1"]
    assert checked["data"]["config_version"] == 1
    f3 = runner.flow3
    assert f3.waits_for_required_confirmation(CID) and not f3.waits_for_assignment(CID)
    assert ("no_adjudication_to_confirm", "role:safety_specialist") in templates(store)
    ws = Workspace(store.paths)
    (task,) = [t for t in ws.tasks(ws.people.by_id[SS]) if t.case_id == CID]
    assert (task.words, task.page) == ("Confirm the case needs no adjudication", "required")
    with pytest.raises(Flow3Refused, match="say why"):
        f3.confirm_not_required(CID, SS, "demo", " ")
    with pytest.raises(SignatureRefused, match="wrong password"):
        f3.confirm_not_required(CID, SS, "nope", "Recovered, not serious")
    with pytest.raises(SignatureRefused):
        f3.confirm_not_required(CID, "dm.dana", "demo", "Recovered, not serious")
    f3.confirm_not_required(CID, SS, "demo", "Recovered, not serious")
    assert store.state(CID).state == State.CLOSED
    closed = store.events(CID)[-1]
    assert closed["type"] == "adjudication.not_required" and closed["actor"] == SS
    assert closed["signature"]["signer_id"] == SS and closed["reason"] == "Recovered, not serious"
    assert current_round(store, CID) is None  # no adjudicator ever saw it
    assert kpis([case_facts(store, CID)])["reviewed_not_adjudicated"] == 1


def test_the_safety_specialist_can_send_such_a_case_to_adjudication(tmp_path, clock):
    runner, store = start(tmp_path, clock, flow=NOT_FATAL)
    to_ready(runner, store)
    runner.run_case_steps()
    f3 = runner.flow3
    f3.send_to_adjudication(CID, SS, "Troponin pattern worth a review")
    assert not f3.waits_for_required_confirmation(CID) and f3.waits_for_assignment(CID)
    with pytest.raises(Flow3Refused):  # decided once
        f3.confirm_not_required(CID, SS, "demo", "changed my mind")
    assert ("adjudicators_to_assign", "role:data_manager") in templates(store)


def test_a_case_the_rules_need_adjudicated_goes_on(tmp_path, clock):
    runner, store = start(tmp_path, clock, flow={
        "steps": [{"key": "safety_assessment"}, {"key": "adjudication_required", "on": True},
                  {"key": "adjudication"}, {"key": "chair_signature"}],
        "required_rules": [{"id": "S1", "field": "serious", "equals": "Y"}]})  # fmt: skip
    to_ready(runner, store)
    assert not runner.flow3.waits_for_assignment(CID)  # not before the rules are checked
    runner.run_case_steps()
    assert store.state(CID).state == State.READY_FOR_ADJUDICATION
    assert runner.flow3.waits_for_assignment(CID)


def test_without_the_chairs_signature_the_outcome_is_derived_and_exported(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={"strategy": "round_robin"}, flow={
        "steps": [{"key": "safety_assessment"}, {"key": "adjudication_required", "on": False},
                  {"key": "adjudication"}, {"key": "chair_signature", "on": False}]})  # fmt: skip
    to_ready(runner, store)
    runner.run_case_steps()
    for who in holders(store):
        runner.flow3.sign_review(CID, who, "demo", answers())
    for _ in range(4):  # compare, derive, export, acknowledge
        runner.run_case_steps()
    assert store.state(CID).state == State.CLOSED
    types = [e["type"] for e in store.events(CID)]
    assert "outcome.signed" not in types
    derived = next(e for e in store.events(CID) if e["type"] == "outcome.derived")
    assert derived["data"]["signed_off"] is None
    assert not any(to == "user:adj.okafor" and t.startswith("outcome")
                   for t, to in templates(store))  # fmt: skip


def test_a_case_keeps_its_version_until_the_database_programmer_migrates_it(tmp_path, clock):
    runner, store = start(tmp_path, clock, assignment={
        "strategy": "manual", "manual_roles": ["safety_specialist"]})  # fmt: skip
    v2 = configure(store.paths, "Assign automatically from now on",
                   assignment={"strategy": "round_robin"})  # fmt: skip
    assert v2 == 2
    to_ready(runner, store)
    runner.run_case_steps()
    f3 = runner.flow3
    assert store.state(CID).state == State.READY_FOR_ADJUDICATION  # still version 1: by hand
    assert f3.by_hand(CID)

    with pytest.raises(SignatureRefused, match="Database Programmer"):
        f3.migrate(CID, DM, 2, "try")
    with pytest.raises(Flow3Refused, match="reason"):
        f3.migrate(CID, DBP, 2, " ")
    with pytest.raises(Flow3Refused, match="no configuration version 9"):
        f3.migrate(CID, DBP, 9, "typo")
    f3.migrate(CID, DBP, 2, "The sponsor approved automatic assignment for open cases")
    moved = next(e for e in store.events(CID) if e["type"] == "flow.migrated")
    assert (moved["actor"], moved["data"]) == (DBP, {"from": 1, "to": 2})
    entry = ConfigStore(store.paths, "DEMO01").entries()[-1]
    assert entry["type"] == "config.case_migrated" and entry["data"]["case"] == CID
    runner.run_case_steps()
    assert store.state(CID).state == State.ADJ_REVIEW  # now version 2: assigned by the system

    other = "DEMO01-0002"  # created under version 1 too, and not migrated
    assert f3.case_config(other).assignment.strategy == "manual"


def test_the_decision_screen_is_the_safety_specialists_own(tmp_path, clock):
    from tests.test_api import client

    runner, store = start(tmp_path, clock, flow=NOT_FATAL)
    to_ready(runner, store)
    runner.run_case_steps()
    ss = client(store.paths, SS)
    tabs = [t["key"] for t in ss.get(f"/api/cases/{CID}").json()["tabs"]]
    assert tabs[:2] == ["qc", "required"]
    shown = ss.get(f"/api/cases/{CID}/required").json()
    assert shown["can_decide"] and shown["required"] is False and shown["decided"] is None
    assert shown["rules"] == [{"Rule": "Fatal", "Result": "Not met"}]
    assert client(store.paths, "dm.dana").get(f"/api/cases/{CID}/required").status_code == 403
    r = ss.post(f"/api/cases/{CID}/required/confirm", json={"password": "nope", "reason": "x"})
    assert r.status_code == 403  # a wrong password writes nothing
    r = ss.post(f"/api/cases/{CID}/required/send", json={"reason": "Worth a review"})
    assert r.status_code == 200, r.text
    shown = ss.get(f"/api/cases/{CID}/required").json()
    assert not shown["can_decide"] and shown["decided"]["closed"] is False
    assert shown["decided"]["reason"] == "Worth a review"
