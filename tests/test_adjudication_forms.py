"""Adjudication and safety assessment forms built in the form builder (plan P-66,
docs/adjudication-forms.md): who may build them, what publishing checks, the adjudicator's
screen rendered from the published version with the case's AE form read-only, blinding,
the stored responses and their audit entries, and Flow 3 to the end on the generic form.
AI is off; nothing here calls an API."""

from __future__ import annotations

import shutil

import pytest

from adjud.ae_form import AeFormDef
from adjud.flow3 import Flow3Refused, current_round
from adjud.flow4 import outcomes
from adjud.form_store import FormStore
from adjud.integrity import rebuild_all, verify_all
from adjud.paths import DataPaths
from adjud.workflow import State
from tests.test_ae_forms import CID, demo, publish_generic  # noqa: F401 - demo is a fixture
from tests.test_api import client
from tests.test_flow3 import (
    CHAIR,
    COORD,
    DM,
    FIRST,
    SS,
    finish,
    shown,
    templates,
    through_qc,
    to_qc_review,
    upload_first_case,
)

ADJ, DBP, ADMIN = "adjudication", "dbp.omar", "admin.lena"
SECRET = "Only the second adjudicator wrote this."
GENERIC = {"event_confirmed": "yes", "event_classification": "myocardial_infarction",
           "seriousness": "serious", "onset_date": "2026-03-14",
           "related_to_study_drug": "not_related", "related_to_device": "not_applicable",
           "rationale": "Troponin rise with ST elevation."}  # fmt: skip


def submit_ae_form(paths: DataPaths, cid: str, **change: str) -> None:
    """The Data Manager submits the case's AE form (P-62), filled from its data."""
    dm = client(paths, DM)
    page = dm.get(f"/api/cases/{cid}/ae-form").json()
    shown = {"form_id": page["form_id"], "version": page["version"]}
    values = {**page["values"], "AEACN": "DOSE_NOT_CHANGED", **change}
    body = {"answers": values, **shown, "reason": "Corrected" if page["bound"] else None}
    r = dm.post(f"/api/cases/{cid}/ae-form", json=body)
    assert r.status_code == 200, r.text


@pytest.fixture
def ready(tmp_path, clock):
    """DEMO01-0001 on the generic adjudication form the demo reset publishes: the AE form
    published and submitted, then the Quality Check, and the reviews started."""
    runner, store, cid = upload_first_case(tmp_path, clock, mi=False)
    publish_generic(store.paths)
    submit_ae_form(store.paths, cid)
    through_qc(runner, store, cid)
    assert store.state(cid).state == State.ADJ_REVIEW
    return runner, store, cid


# -- who builds them ----------------------------------------------------------------------------


def test_only_the_database_programmer_builds_and_publishes_adjudication_forms(demo):  # noqa: F811
    new = {"form_id": "adj_v2", "template": "adjudication_generic"}
    # P-74, P-75: the Admin manages people, not forms (and is in no study)
    for who in ("dm.dana", "ss.anna", "cec.sofia", "adj.okafor", "site101.coord", ADMIN):
        c = client(demo, who)
        assert c.post("/api/forms", json=new).status_code == 403, who
        assert c.get("/api/forms").status_code == 403, who
        assert c.post(f"/api/forms/{ADJ}/publish", json={"reason": "x"}).status_code == 403

    dbp = client(demo, DBP)
    assert dbp.post("/api/forms", json=new).status_code == 200
    detail = dbp.get("/api/forms/adj_v2").json()
    assert detail["kind"] == "adjudication" and detail["problems"] == []
    r = dbp.post("/api/forms/adj_v2/publish", json={"reason": "The study's own form"})
    assert r.status_code == 200 and "Adjudication rounds that start from now on" in r.json()["text"]
    scratch = {"form_id": "sa_scratch", "title": "Safety", "kind": "safety_assessment"}
    assert dbp.post("/api/forms", json=scratch).status_code == 200
    assert dbp.get("/api/forms/sa_scratch").json()["kind"] == "safety_assessment"

    # The kind is fixed at creation; one form of each kind is in use
    body = detail["draft"] | {"kind": "ae", "title": "Renamed"}
    assert dbp.put("/api/forms/adj_v2/draft", json={"form": body}).status_code == 200
    assert dbp.get("/api/forms/adj_v2").json()["draft"]["kind"] == "adjudication"
    home = dbp.get("/api/forms").json()
    assert home["in_use"] == {"ae": None, "adjudication": {"form_id": "adj_v2", "version": 1},
                              "safety_assessment": {"form_id": "safety_assessment",
                                                    "version": 1}}  # fmt: skip
    # Publishing an adjudication form never gives the cases an AE form
    assert client(demo, "dm.dana").get(f"/api/cases/{CID}/ae-form").json()["available"] is False
    entries = [e for e in FormStore(demo, "DEMO01").entries() if e["data"]["form_id"] == "adj_v2"]
    assert [(e["type"], e["actor"]) for e in entries] == [
        ("form.created", DBP), ("form.published", DBP), ("form.draft_saved", DBP)]  # fmt: skip
    assert entries[0]["data"]["kind"] == "adjudication"


def adjudication(*fields: dict, **kw) -> AeFormDef:
    return AeFormDef(form_id="adj", kind="adjudication", title="Adjudication",
                     sections=[{"title": "Event", "fields": list(fields)}], **kw)  # fmt: skip


CONFIRMED = {"id": "confirmed", "label": "Confirmed?", "type": "enum", "required": True,
             "options": [["yes", "Yes"], ["no", "No"]]}  # fmt: skip
RELATED = {"field": "related_to_study_drug", "value": "related"}


def test_publishing_checks_that_code_can_compare_the_answers():
    ok = adjudication(CONFIRMED, {"id": "when", "label": "Date", "type": "date",
                                  "comparator": {"date_tolerance_days": 1},
                                  "show_if": {"confirmed": "yes"}})  # fmt: skip
    assert ok.problems(set()) == []
    assert [f.compares for f in ok.fields] == ["exact", {"date_tolerance_days": 1}]

    def problems(*fields: dict, related: dict | None = None) -> str:
        return " ".join(adjudication(*fields).problems({"ae.onset_date"}, related))

    assert "one choice, a date or text" in problems(CONFIRMED, {"id": "n", "label": "N",
                                                                "type": "number"})  # fmt: skip
    assert "never filled from the case's data" in problems(CONFIRMED | {"source": "ae.onset_date"})
    assert "no checks beyond Required" in problems(
        CONFIRMED, {"id": "d", "label": "D", "type": "date",
                    "validation": {"not_in_future": True}})  # fmt: skip
    assert "only a date can agree within" in problems(
        CONFIRMED | {"comparator": {"date_tolerance_days": 2}}
    )
    assert "choice field above it" in problems(
        {"id": "t", "label": "T", "type": "text", "show_if": {"confirmed": "yes"}}, CONFIRMED
    )
    assert "'maybe' is not a choice" in problems(
        CONFIRMED, {"id": "t", "label": "T", "type": "date", "show_if": {"confirmed": "maybe"}}
    )
    assert "Compare at least one field" in problems({"id": "why", "label": "Why",
                                                     "type": "long_text"})  # fmt: skip
    assert "tells pharmacovigilance" in problems(CONFIRMED, related=RELATED)
    # comparing and hiding belong to adjudication forms only
    ae = AeFormDef(form_id="ae", title="AE", sections=[{"title": "S", "fields": [
        CONFIRMED | {"comparator": "exact"}]}])  # fmt: skip
    assert "only an adjudication form" in " ".join(ae.problems(set()))


def test_a_study_without_a_published_adjudication_form_cannot_start_reviews(tmp_path, clock):
    runner, store, cid = upload_first_case(tmp_path, clock, mi=False)
    shutil.rmtree(store.paths.root / "forms")  # as if the reset had published none
    text = to_qc_review(runner, store, cid)
    runner.flow2.sign_qc_pass(cid, SS, "demo", text, "Documents present")
    runner.run_case_steps()  # Flow 3 handoff
    runner.flow3.add_adjudicators(cid, DM, list(FIRST))
    with pytest.raises(Flow3Refused, match="no published adjudication form"):
        runner.flow3.start_reviews(cid, DM)
    assert store.state(cid).state == State.READY_FOR_ADJUDICATION
    assert current_round(store, cid) is None
    assert not (store.case_dir(cid) / "adjudication").exists()


# -- the adjudicator's screen ---------------------------------------------------------------------


def test_the_review_renders_the_published_version_fixed_for_the_round(ready):
    runner, store, cid = ready
    a1, _a2 = FIRST
    me = client(store.paths, a1)
    review = me.get(f"/api/cases/{cid}/review").json()
    published = FormStore(store.paths, "DEMO01").version(ADJ, 1)[1]["form"]
    fields = [f for s in published["sections"] for f in s["fields"]]
    assert review["form"] == {"id": ADJ, "version": 1}
    assert review["title"] == published["title"]
    assert [(f["id"], f["label"], f["help"]) for f in review["fields"]] == [
        (f["id"], f["label"], f["help"]) for f in fields]  # fmt: skip
    choices = {f["id"]: [o["value"] for o in f["options"]] for f in review["fields"]}
    assert choices["event_confirmed"] == ["yes", "no", "insufficient_data"]
    assert next(f for f in review["fields"] if f["id"] == "rationale")["type"] == "text"

    # A new version applies to rounds that start later, never to the open one (ADJ-01)
    dbp = client(store.paths, DBP)
    body = dbp.get(f"/api/forms/{ADJ}").json()["draft"]
    body["sections"][0]["fields"][0]["label"] = "Is the event confirmed by the documents?"
    assert dbp.put(f"/api/forms/{ADJ}/draft", json={"form": body}).status_code == 200
    assert dbp.post(f"/api/forms/{ADJ}/publish", json={"reason": "Wording"}).status_code == 200
    again = me.get(f"/api/cases/{cid}/review").json()
    assert again["form"]["version"] == 1 and again["fields"][0]["label"] == fields[0]["label"]
    assert runner.flow3.study_form().version == 2


def test_the_adjudicator_reads_the_ae_form_as_it_stood_when_the_reviews_opened(ready):
    runner, store, cid = ready
    a1, a2 = FIRST
    view = client(store.paths, a1).get(f"/api/cases/{cid}/review").json()["ae_form"]
    assert view["available"] and view["version"] == 1
    rows = {r["label"]: r["value"] for s in view["sections"] for r in s["rows"]}
    assert rows["Event term (as reported)"] == "Myocardial infarction"
    assert "origins" not in str(view) and "Data Manager" not in str(view)

    # The Data Manager corrects the AE form: both reviewers still read the pinned one
    submit_ae_form(store.paths, cid, AETERM="Changed after the reviews opened")
    for who in (a1, a2):
        view = client(store.paths, who).get(f"/api/cases/{cid}/review").json()["ae_form"]
        rows = {r["label"]: r["value"] for s in view["sections"] for r in s["rows"]}
        assert rows["Event term (as reported)"] == "Myocardial infarction"
    # the AE form page itself stays closed to adjudicators
    assert client(store.paths, a1).get(f"/api/cases/{cid}/ae-form").status_code in (403, 404)


def test_no_adjudicator_sees_another_ones_answers(ready):
    """ADJ-02 on the form from the builder: drafts and signed answers stay with their author
    while the reviews are open."""
    runner, store, cid = ready
    a1, a2 = FIRST
    other = client(store.paths, a2)
    draft = {**GENERIC, "rationale": SECRET}
    assert other.post(f"/api/cases/{cid}/review/draft", json={"answers": draft}).status_code == 200
    me = client(store.paths, a1)
    paths = (f"cases/{cid}", f"cases/{cid}/timeline", f"cases/{cid}/review",
             f"cases/{cid}/outcome", f"cases/{cid}/committee", "cases", "tasks")  # fmt: skip
    assert SECRET not in "".join(me.get(f"/api/{p}").text for p in paths)
    assert me.get(f"/api/cases/{cid}/review").json()["draft"] == {}
    r = other.post(f"/api/cases/{cid}/review/sign", json={"password": "demo", "answers": draft})
    assert r.status_code == 200, r.text
    assert SECRET not in "".join(me.get(f"/api/{p}").text for p in paths)


def test_responses_are_stored_against_the_form_version_and_the_adjudicator(ready):
    runner, store, cid = ready
    a1, _a2 = FIRST
    me = client(store.paths, a1)
    no = {"event_confirmed": "no", "related_to_study_drug": "not_related",
          "related_to_device": "not_applicable", "rationale": "No rise in troponin."}  # fmt: skip
    assert me.post(f"/api/cases/{cid}/review/draft", json={"answers": no}).status_code == 200
    r = me.post(f"/api/cases/{cid}/review/sign", json={"password": "demo", "answers": no})
    assert r.status_code == 200, r.text

    rnd = current_round(store, cid)
    draft = next(e for e in store.events(cid) if e["type"] == "adjudication.draft_saved")
    signed = rnd.signed["1"]
    assert draft["actor"] == a1 and signed["actor"] == a1
    assert signed["data"]["form"] == {"id": ADJ, "version": 1}
    records = {r["name"]: r for r in signed["signature"]["records"]}
    assert (records["form"]["path"], records["form"]["sha256"]) == (
        rnd.form["path"], rnd.form["sha256"])  # fmt: skip
    stored = store.get_json(cid, signed["data"]["answers"]["path"])
    assert stored == {**no, "event_classification": None, "seriousness": None,
                      "onset_date": None}  # hidden by "no": no answer  # fmt: skip
    assigned = next(e for e in store.events(cid) if e["type"] == "adjudication.assigned")
    assert assigned["data"]["form"]["id"] == ADJ and assigned["data"]["ae_form"]["version"] == 1
    forms_log = FormStore(store.paths, "DEMO01").entries()
    assert forms_log[1]["type"] == "form.published" and forms_log[1]["actor"] == "system:demo_reset"
    assert all(r.ok for r in verify_all(store.paths))


def test_flow3_completes_on_the_generic_form(ready):
    """End to end on the synthetic form: the reviews disagree, Adjudicator 3 settles the
    classification, the committee settles relatedness, the Chair signs the consensus and
    the outcome, which is exported and closes the case; pharmacovigilance is told."""
    runner, store, cid = ready
    f3 = runner.flow3
    a1, a2 = FIRST
    f3.sign_review(cid, a1, "demo", {**GENERIC, "related_to_study_drug": "related"})
    f3.sign_review(cid, a2, "demo", {**GENERIC, "event_classification": "other",
                                     "onset_date": "2026-03-15"})  # fmt: skip
    runner.run_case_steps()
    rnd = current_round(store, cid)
    assert store.state(cid).state == State.ADJ3_REVIEW
    assert rnd.disputed == ["event_classification", "related_to_study_drug"]
    a3 = rnd.holders["3"]
    fields = client(store.paths, a3).get(f"/api/cases/{cid}/review").json()["fields"]
    assert [f["id"] for f in fields] == rnd.disputed  # blinded: the disputed questions only
    f3.sign_review(cid, a3, "demo", {"event_classification": "myocardial_infarction",
                                     "related_to_study_drug": "unable_to_assess"})  # fmt: skip
    runner.run_case_steps()
    assert store.state(cid).state == State.CEC_MEETING
    committee = client(store.paths, COORD).get(f"/api/cases/{cid}/committee").json()
    assert [r["question"] for r in committee["rationales"]] == ["Rationale"] * 2
    f3.record_meeting(cid, COORD, held_on="2026-11-05", attendees=["adj.okafor",
                      "adj.lindqvist", "adj.reyes"], summary="Reviewed the dossier.",
                      decisions={"related_to_study_drug": "related"})  # fmt: skip
    f3.sign_consensus(cid, CHAIR, "demo", shown=shown(store, cid))
    assert store.state(cid).state == State.OUTCOME
    finish(runner)
    assert store.state(cid).state == State.CLOSED

    [out] = outcomes(store, cid)
    outcome = store.get_json(cid, out["outcome"]["path"])
    assert set(outcome["values"]) == set(f3.form(cid).compared_ids)
    assert outcome["values"]["event_classification"]["how"] == "adjudicator_3"
    assert outcome["values"]["related_to_study_drug"]["how"] == "committee"
    assert outcome["values"]["onset_date"]["value"] == "2026-03-14"  # within the tolerance
    assert outcome["related"] and ("outcome_for_pv", "mailbox:pharmacovigilance") in templates(
        store
    )
    assert all(r.ok for r in verify_all(store.paths))
    assert not any(r.changed for r in rebuild_all(store.paths, write=False))
