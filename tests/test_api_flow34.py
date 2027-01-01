"""Flows 3 and 4 through the web app's API (P-61): the blind review, Adjudicator 3, the
committee, the Coordinator's assignments and re-adjudication, and the outcome. Blinding is
checked on the response bodies. Offline, AI off."""

from __future__ import annotations

from adjud.flow3 import current_round
from adjud.workflow import State
from tests.test_api import client
from tests.test_flow3 import USERS, answers, finish, reviewing  # noqa: F401 - fixture

SECRET = "Only the second adjudicator wrote this."


def to_adj3(runner, store, cid) -> str:
    """Reviews that disagree on the MI type only: Adjudicator 3 is assigned."""
    f3 = runner.flow3
    rnd = current_round(store, cid)
    f3.sign_review(cid, rnd.holders["1"], "demo", answers(mi_type="type_1"))
    f3.sign_review(cid, rnd.holders["2"], "demo", answers(mi_type="type_2", rationale=SECRET))
    runner.run_case_steps()
    assert store.state(cid).state == State.ADJ3_REVIEW
    return current_round(store, cid).holders["3"]


def to_committee(runner, store, cid) -> None:
    a3 = to_adj3(runner, store, cid)
    runner.flow3.sign_review(cid, a3, "demo", {"mi_type": "type_4"})
    runner.run_case_steps()
    assert store.state(cid).state == State.CEC_MEETING


def test_an_adjudicator_reviews_blind_and_signs_through_the_form(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    rnd = current_round(store, cid)
    a1, a2 = rnd.holders["1"], rnd.holders["2"]
    runner.flow3.sign_review(cid, a2, "demo", answers(mi_type="type_2", rationale=SECRET))

    me = client(runner.paths, a1)
    body = me.get(f"/api/cases/{cid}/review")
    assert SECRET not in body.text and body.json()["draft"] == {}
    review = body.json()
    assert review["mode"] == "open" and review["slot"] == "1" and review["can_ask_more"]
    assert [f["id"] for f in review["fields"]][:2] == ["event_confirmed", "mi_type"]
    assert review["package"]["dossier_pages"] >= 1 and review["package"]["narrative"]
    page = me.get(f"/api/cases/{cid}/package/dossier/1")
    assert page.content[:4] == b"\x89PNG"
    for path in ("outcome", "committee"):  # the reviews are open: nothing of the others
        assert SECRET not in me.get(f"/api/cases/{cid}/{path}").text
    assert me.get(f"/api/cases/{cid}/outcome").json()["hidden"] is True

    mine = answers(mi_type="type_1")
    assert me.post(f"/api/cases/{cid}/review/draft", json={"answers": mine}).status_code == 200
    assert me.get(f"/api/cases/{cid}/review").json()["draft"]["mi_type"] == "type_1"
    wrong = me.post(f"/api/cases/{cid}/review/sign", json={"password": "x", "answers": mine})
    assert wrong.status_code == 403
    ok = me.post(f"/api/cases/{cid}/review/sign", json={"password": "demo", "answers": mine})
    assert ok.status_code == 200
    signed = me.get(f"/api/cases/{cid}/review").json()
    assert signed["mode"] == "signed" and SECRET not in str(signed)

    site = client(runner.paths, "site101.coord")
    for path in ("review", "outcome", "assignments", "committee", "package/dossier/1"):
        assert site.get(f"/api/cases/{cid}/{path}").status_code in (403, 404)


def test_an_open_review_shows_none_of_the_other_answers_anywhere(reviewing):  # noqa: F811
    """ADJ-02: neither sees the other's answers. Who holds the other review, and that it is
    signed, are shown, as the earlier screens did (an open question for the study)."""
    runner, store, cid = reviewing
    rnd = current_round(store, cid)
    a1, a2 = rnd.holders["1"], rnd.holders["2"]
    runner.flow3.sign_review(cid, a2, "demo", answers(mi_type="type_2", rationale=SECRET))
    me = client(runner.paths, a1)
    raw = "".join(me.get(f"/api/{path}").text for path in (
        f"cases/{cid}", f"cases/{cid}/timeline", f"cases/{cid}/notifications",
        f"cases/{cid}/review", f"cases/{cid}/outcome", "cases", "tasks"))  # fmt: skip
    assert SECRET not in raw  # the option values are the form's; no answer is sent
    assert me.get(f"/api/cases/{cid}/review").json()["draft"] == {}


def test_adjudicator_3_gets_only_the_disputed_question_and_no_earlier_answer(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    a3 = to_adj3(runner, store, cid)
    me = client(runner.paths, a3)
    body = me.get(f"/api/cases/{cid}/review")
    review = body.json()
    assert [f["id"] for f in review["fields"]] == ["mi_type"]
    assert review["fields"][0]["show_if"] is None  # settled on the agreed value, not sent
    assert review["draft"] == {}  # option values are the form's; no one's answer is sent
    for leak in (SECRET, "Troponin rise", "not_related"):
        assert leak not in body.text, leak
    assert me.get(f"/api/cases/{cid}/outcome").json()["reviews"] == []


def test_the_coordinator_records_the_meeting_and_the_chair_signs(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    to_committee(runner, store, cid)
    coord = client(runner.paths, "cec.sofia")
    page = coord.get(f"/api/cases/{cid}/committee").json()
    assert page["waiting"] and page["open_fields"][0]["Question"].startswith("MI type")
    assert {"Adjudicator 1", "Adjudicator 2", "Adjudicator 3"} <= set(page["open_fields"][0])
    members = [m["value"] for m in page["members"]]
    meeting = {"held_on": "2026-11-18", "attendees": members, "summary": "v1: type 1.",
               "decisions": {"mi_type": "type_1"}}  # fmt: skip
    assert coord.post(f"/api/cases/{cid}/committee/meeting", json=meeting).status_code == 200

    other = next(u for u in ("adj.lindqvist", "adj.reyes") if not USERS[u].get("chair"))
    blocked = client(runner.paths, other).get(f"/api/cases/{cid}/committee")
    assert blocked.status_code in (403, 404)
    chair = client(runner.paths, "adj.okafor")
    seen = chair.get(f"/api/cases/{cid}/committee").json()["meeting"]
    assert seen["can_sign"] and seen["decisions"] == [
        {"Question": "MI type (Fourth Universal Definition)", "Decision": "Type 1"}
    ]
    again = {**meeting, "summary": "v2: type 2.", "decisions": {"mi_type": "type_2"}}
    coord.post(f"/api/cases/{cid}/committee/meeting", json=again)
    stale = chair.post(f"/api/cases/{cid}/committee/consensus",
                       json={"password": "demo", "shown": seen["ref"]})  # fmt: skip
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]
    ref = chair.get(f"/api/cases/{cid}/committee").json()["meeting"]["ref"]
    ok = chair.post(
        f"/api/cases/{cid}/committee/consensus", json={"password": "demo", "shown": ref}
    )
    assert ok.status_code == 200 and store.state(cid).state == State.OUTCOME

    finish(runner)  # the Chair's sign-off (P-65); outcome, export, acknowledgement
    out = coord.get(f"/api/cases/{cid}/outcome").json()
    final = out["outcomes"][0]
    assert not final["superseded"] and final["export"].startswith("Exported to the EDC")
    mi = next(r for r in final["rows"] if r["Question"].startswith("MI type"))
    assert (mi["Final answer"], mi["Decided by"]) == ("Type 2", "Committee consensus")
    assert out["package"]["signed"].startswith("Signed by")


def test_the_coordinator_reassigns_with_the_screen_it_saw_and_re_adjudicates(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    coord = client(runner.paths, "cec.sofia")
    page = coord.get(f"/api/cases/{cid}/assignments").json()
    assert page["open_slots"] == ["1", "2"] and page["free"]
    old = page["reviews"][0]["holder"]
    move = {"slot": "1", "to": page["free"][0]["value"], "reason": "On leave",
            "expected_from": old, "token": "stale"}  # fmt: skip
    assert coord.post(f"/api/cases/{cid}/assignments/reassign", json=move).status_code == 409
    move["token"] = page["token"]
    assert coord.post(f"/api/cases/{cid}/assignments/reassign", json=move).status_code == 200
    assert current_round(store, cid).holders["1"] == move["to"]
    adjudicator = client(runner.paths, "adj.lindqvist")
    assert adjudicator.get(f"/api/cases/{cid}/assignments").status_code in (403, 404)

    rnd = current_round(store, cid)
    for slot in ("1", "2"):
        runner.flow3.sign_review(cid, rnd.holders[slot], "demo", answers())
    runner.run_case_steps()  # compared: they agree
    finish(runner)  # the Chair's sign-off (P-65); outcome, export, acknowledgement
    assert store.state(cid).state == State.CLOSED
    assert coord.get(f"/api/cases/{cid}/assignments").json()["closed"] is True
    body = {"password": "demo", "reason": "New ECG reading"}
    assert coord.post(f"/api/cases/{cid}/readjudicate", json=body).status_code == 200
    runner.run_case_steps()  # the runner assigns round 2
    assert current_round(store, cid).number == 2
    out = coord.get(f"/api/cases/{cid}/outcome").json()
    assert out["round"] == 2 and [o["round"] for o in out["outcomes"]] == [1]
    assert out["outcomes"][0]["superseded"] is False  # until round 2 derives its own (RDJ-03)


def test_the_status_line_follows_the_adjudicators_own_review(reviewing):  # noqa: F811
    """B33: after signing, or after being reassigned away, an adjudicator is not told to
    complete and sign the form; only the one with an open review is."""
    runner, store, cid = reviewing
    rnd = current_round(store, cid)
    a1, a2 = rnd.holders["1"], rnd.holders["2"]
    a3 = next(a for a in ("adj.okafor", "adj.lindqvist", "adj.reyes") if a not in (a1, a2))
    runner.flow3.sign_review(cid, a1, "demo", answers())
    runner.flow3.reassign(cid, "cec.sofia", "2", a3, "On leave")

    expected = {
        a1: "You signed your review. Waiting for the other review.",
        a2: "You hold no review on this case.",
        a3: "Your independent review is open: complete and sign the form.",
    }
    for uid, line in expected.items():
        assert client(runner.paths, uid).get(f"/api/cases/{cid}").json()["next"] == line, uid


def test_a_meeting_below_quorum_is_recorded_and_the_chair_is_not_told_to_sign(reviewing):  # noqa: F811
    """F-003: without a quorum the Chair is not asked (P-48), and the reply says so."""
    runner, store, cid = reviewing
    to_committee(runner, store, cid)
    coord = client(runner.paths, "cec.sofia")
    meeting = {"held_on": "2026-11-18", "attendees": ["adj.okafor"], "summary": "Too few.",
               "decisions": {"mi_type": "type_1"}}  # fmt: skip
    few = coord.post(f"/api/cases/{cid}/committee/meeting", json=meeting)
    assert few.status_code == 200
    assert "The Chair is asked to sign" not in few.json()["text"]
    assert "quorum" in few.json()["text"]
    members = [m["value"] for m in coord.get(f"/api/cases/{cid}/committee").json()["members"]]
    full = coord.post(f"/api/cases/{cid}/committee/meeting",
                      json={**meeting, "attendees": members})  # fmt: skip
    assert full.json()["text"] == "Meeting recorded. The Chair is asked to sign."


def test_a_committee_refusal_names_the_roles_not_the_chair(reviewing):  # noqa: F811
    """F-012: whoever is refused is not told who chairs the committee."""
    runner, store, cid = reviewing
    to_committee(runner, store, cid)
    for who in ("site101.coord", "adj.lindqvist"):
        r = client(runner.paths, who).get(f"/api/cases/{cid}/committee")
        assert r.status_code in (403, 404)
        if r.status_code == 403:
            detail = r.json()["detail"]
            assert USERS["adj.okafor"]["name"] not in detail, detail
            assert detail == "This step is for the CEC Coordinator or the committee's Chair."


def test_the_assignments_refusal_names_who_assigns_in_this_study(reviewing, monkeypatch):  # noqa: F811
    """C-09: where the Safety Specialist assigns, the Data Manager is not told it is theirs."""
    from adjud.flow3 import Flow3

    runner, store, cid = reviewing
    monkeypatch.setattr(Flow3, "assigners", lambda self, case_id=None: ("safety_specialist",))
    r = client(runner.paths, "dm.dana").get(f"/api/cases/{cid}/assignments")
    assert r.status_code == 403
    assert r.json()["detail"] == "This step is for the Safety Specialist or the CEC Coordinator."


def test_the_assignments_refusal_names_the_cec_coordinator_once(reviewing, monkeypatch):  # noqa: F811
    """Where the CEC Coordinator is among the study's assigners (P-70), the refusal names
    them once."""
    from adjud.flow3 import Flow3

    runner, store, cid = reviewing
    both = ("data_manager", "cec_coordinator")
    monkeypatch.setattr(Flow3, "assigners", lambda self, case_id=None: both)
    r = client(runner.paths, "ss.anna").get(f"/api/cases/{cid}/assignments")
    assert r.status_code == 403
    assert r.json()["detail"] == "This step is for the Data Manager or the CEC Coordinator."


def test_a_case_offers_each_person_only_an_action_on_a_tab_they_have(reviewing):  # noqa: F811
    """D-01: an adjudicator who is not the Chair was offered the Committee, which refuses
    them, and opened on it."""
    runner, store, cid = reviewing
    to_committee(runner, store, cid)
    for who in ("adj.okafor", "adj.lindqvist", "adj.reyes", "cec.sofia", "dm.dana"):
        head = client(runner.paths, who).get(f"/api/cases/{cid}")
        if head.status_code != 200:
            continue
        action, tabs = head.json()["action"], [t["key"] for t in head.json()["tabs"]]
        assert action is None or action["tab"] in tabs, (who, action, tabs)
    chair = client(runner.paths, "adj.okafor").get(f"/api/cases/{cid}").json()
    assert chair["action"]["tab"] == "committee"


def test_refusals_write_the_data_manager_as_the_guides_do(reviewing):  # noqa: F811
    """C2-02: the guides write "Data Manager"; refusals wrote "Data manager"."""
    runner, store, cid = reviewing
    r = client(runner.paths, "ss.anna").get(f"/api/cases/{cid}/assignments")
    assert r.json()["detail"] == "This step is for the Data Manager or the CEC Coordinator."
