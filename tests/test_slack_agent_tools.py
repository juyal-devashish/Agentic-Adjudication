"""The Slack Agent's tools and its PHI gate (plan P-58): what each role's tools may see,
enforced in code (Q5, Q11), and the check on every text the Agent posts (Q17), with the
kit's seeded PHI. Nothing here reaches Slack or the Claude API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from adjud.ai.tools import ToolError
from adjud.documents import upload
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.slack_app.agent_tools import agent_toolbox
from adjud.slack_app.core import Workspace
from adjud.slack_app.phi_gate import PhiGate
from tests.test_flow3 import pdf, to_qc_review
from tools.reset_demo import DEMO_AES, reset

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "flow1-testkit"


@pytest.fixture
def data(tmp_path, monkeypatch) -> DataPaths:
    root = tmp_path / "data"
    root.mkdir()
    (root / "config").symlink_to(ROOT / "data" / "config")
    (root / "flow1-testkit").symlink_to(KIT)  # the seeded identities the gate searches
    monkeypatch.setenv("ADJUD_DATA_DIR", str(root))
    paths = DataPaths(root)
    reset(paths, preload=True, only=DEMO_AES)
    return paths


@pytest.fixture
def ws(data) -> Workspace:
    """Three cases: DEMO01-0001 and -0003 at site 101, -0002 at site 102."""
    w = Workspace(data)
    w.import_queued(w.people.by_id["dm.dana"])
    return w


def tool(ws: Workspace, person_id: str, name: str, **args) -> dict:
    return json.loads(agent_toolbox(ws, ws.people.by_id[person_id]).call(name, args))


def tool_names(ws: Workspace, person_id: str) -> set[str]:
    return {t["name"] for t in agent_toolbox(ws, ws.people.by_id[person_id]).definitions()}


# -- what each role may see (Q5, Q11), enforced in the tools -----------------------------------


def test_each_role_has_only_its_own_tools(ws):
    everyone = {"my_tasks", "my_cases", "case_status"}
    assert tool_names(ws, "dm.dana") == everyone | {"waiting_files", "records_not_a_case",
                                                    "case_summary", "import_waiting_files",
                                                    "pull_from_edc"}  # fmt: skip
    assert tool_names(ws, "site101.coord") == everyone | {
        "case_summary", "required_documents", "redaction_results", "query_text",
        "upload_attached_files"}  # fmt: skip
    assert tool_names(ws, "ss.anna") == everyone | {
        "case_summary", "qc_checks", "ai_suggestion", "dossier_summary", "narrative_draft",
        "query_text", "edit_narrative_draft", "draft_site_query"}  # fmt: skip
    for flows_3_4 in ("cec.sofia", "adj.okafor", "adj.lindqvist"):
        assert tool_names(ws, flows_3_4) == everyone


def test_a_site_sees_only_its_own_cases_and_another_sites_case_is_refused(ws):
    cases = [c["case"] for c in tool(ws, "site101.coord", "my_cases")["cases"]]
    assert cases == ["DEMO01-0001", "DEMO01-0003"]
    for name in ("case_status", "case_summary", "required_documents", "redaction_results",
                 "query_text"):  # fmt: skip
        with pytest.raises(ToolError) as theirs:
            tool(ws, "site101.coord", name, case="DEMO01-0002")  # Tom's site
        with pytest.raises(ToolError) as nobodys:
            tool(ws, "site101.coord", name, case="DEMO01-0099")
        # the same answer: a site cannot tell another site's case from no case
        assert str(theirs.value).replace("0002", "N") == str(nobodys.value).replace("0099", "N")
    assert tool(ws, "site102.coord", "case_status", case="0002")["case"] == "DEMO01-0002"
    summary = tool(ws, "site101.coord", "case_summary", case="0001")
    assert summary["ae_term"] == "Myocardial infarction" and summary["onset_date"] == "2026-03-14"
    assert summary["site"] == "Larkfield General Hospital"


def test_adjudicators_see_only_assigned_cases(ws):
    assert tool(ws, "adj.okafor", "my_cases")["cases"] == []
    with pytest.raises(ToolError):
        tool(ws, "adj.okafor", "case_status", case="0001")


def test_the_data_manager_sees_the_queue_and_why_a_record_is_not_a_case(data):
    w = Workspace(data)
    assert tool(w, "dm.dana", "waiting_files") == {"count": 1, "files": ["01_initial.csv"]}
    w.import_queued(w.people.by_id["dm.dana"])
    assert tool(w, "dm.dana", "waiting_files")["count"] == 0
    (rec,) = tool(w, "dm.dana", "records_not_a_case", ae_id="")["records"]
    assert rec["ae_id"] == "AE-008"
    assert rec["rules_not_met"][0]["rule"] == "R1"
    assert "serious is 'N'" in rec["rules_not_met"][0]["why"]
    assert tool(w, "dm.dana", "records_not_a_case", ae_id="ae-001")["records"] == []
    assert len(tool(w, "dm.dana", "my_cases")["cases"]) == 3  # every case


def test_the_site_sees_redaction_counts_and_the_safety_specialist_the_quality_check(ws):
    runner = Runner(ws.paths)
    store = ws.store
    upload(store, "DEMO01-0001", [("summary.pdf", pdf("DISCHARGE SUMMARY\nPatient: ROBERTS, "
                                                      "Philip\nChest pain."))],
           "site101.coord")  # fmt: skip
    required = tool(ws, "site101.coord", "required_documents", case="0001")
    assert required["required"] == ["Discharge or death summary", "ECG report"]
    assert required["uploaded"] == [{"file": "summary.pdf", "type": None}]  # typed when read
    to_qc_review(runner, store, "DEMO01-0001")
    required = tool(ws, "site101.coord", "required_documents", case="0001")
    assert required["missing"] == ["ECG report"]
    res = tool(ws, "site101.coord", "redaction_results", case="0001")
    (f,) = res["files"]
    assert (f["file"], f["status"], f["identifiers_left"]) == ("summary.pdf", "verified", 0)
    assert f["removed_by_kind"].get("patient names", 0) >= 1
    assert "Ro" not in json.dumps(res) and "…" not in json.dumps(res)  # counts, never text
    checks = tool(ws, "ss.anna", "qc_checks", case="0001")
    assert checks["waiting_for_review"] and checks["suggested_outcome"] in ("pass", "query",
                                                                            "none")  # fmt: skip
    assert {c["check"] for c in checks["checks"]}
    assert tool(ws, "ss.anna", "ai_suggestion", case="0001")["suggestion"] is None  # AI off
    assert tool(ws, "ss.anna", "dossier_summary", case="0001")["documents"][0]["file"] == (
        "summary.pdf"
    )
    draft = tool(ws, "ss.anna", "narrative_draft", case="0001")
    assert draft["source"] == "study template" and not draft["approved"]
    assert "DEMO01-0001" in draft["text"]
    assert tool(ws, "ss.anna", "query_text", case="0001")["query"] is None
    with pytest.raises(ToolError):
        tool(ws, "ss.anna", "qc_checks", case="0003")  # no Quality Check yet


# -- the PHI gate (Q17) --------------------------------------------------------------------------


def seeded_phi(subject: str | None = None) -> list[tuple[str, str]]:
    """The kit's must-redact identifiers (ground truth), of one subject or of all."""
    out = []
    for f in sorted((KIT / "ground_truth").glob("D*.json")):
        gt = json.loads(f.read_text())
        if subject in (None, gt["subject_id"]):
            out += [(i["category"], i["value"]) for i in gt["items"]
                    if i["requirement"] == "must_redact"]  # fmt: skip
    return out


def test_the_gate_holds_every_seeded_identifier_of_the_kit(ws):
    gate = PhiGate.for_workspace(ws)
    phi = seeded_phi()
    assert len(phi) > 80
    for category, value in phi:  # about a case of the turn or not
        for cases in (["DEMO01-0001"], []):
            verdict = gate.check(f"The letter on page 1 says {value}, as recorded.", cases)
            assert verdict.held, (category, cases)
            assert value not in json.dumps(verdict.summary)  # categories, never the text
    for value in ("Philip Roberts", "Wendy Roberts", "philip.roberts1@example.org",
                  "24/07/1955", "9 Victoria Ridges, South Joel W95 2AN"):  # fmt: skip
        assert gate.check(f"*{value}*", ["DEMO01-0001"]).held
    assert gate.check("Uploaded `Roberts_Philip_letter.pdf`.", []).held  # in a file name too


def test_the_gate_passes_ordinary_answers_and_the_apps_people(ws):
    gate = PhiGate.for_workspace(ws)
    ordinary = [
        "You have *2 tasks*:\n• `DEMO01-0001` · Upload the documents\n• `DEMO01-0003` · "
        "Review the redacted pages and sign",
        "I act as *Site user 101 (Larkfield General Hospital)*.",
        "The Safety Specialist reviews the Quality Check and signs in the app. The Data "
        "Manager imports the records.",
        "Adjudicator A and Adjudicator B are assigned; the CEC Coordinator records the "
        "committee at Northgate University Hospital.",
        "Site user 104 at Klinikum Auenstadt; Site user 102 at Brennan Valley Medical Centre.",
        "*DEMO01-0001* (subject DEMO01-101-0001, AE-001): Myocardial infarction, onset "
        "2026-03-14, ended 2026-03-21. Serious: hospitalisation. Outcome: recovered.",
        "AE-008 (subject DEMO01-101-0006) is not a case: R1 Serious adverse event is not met "
        "(serious is 'N').",
        "Redaction results for `DEMO01-0001`:\n• discharge_summary.pdf: verified, 2 pages, 17 "
        "identifiers removed (patient names 4, dates of birth 2, addresses 1), none left.",
        "*AI Suggestion* (Simulated AI): Outcome: Discharged home on ongoing medication (not "
        "sure). The patient was on the cardiology ward and troponin rose overnight.",
        "The narrative draft: Subject DEMO01-101-0001 at site 101 had Myocardial infarction "
        "with onset on 2026-03-14. Severity: SEVERE. Outcome: RECOVERED.",
    ]
    for text in ordinary:
        verdict = gate.check(text, ["DEMO01-0001"])
        assert not verdict.held, (text, verdict.found)


def name_two_staff(ws: Workspace) -> None:
    """The demo people are named by role; a real study's staff have personal names. Two get
    one here, so the gate's rule for users' names is still tested: allowed in prose, never
    as a patient's."""
    names = {"ss.anna": "Dr. Anna Weber", "adj.okafor": "Dr. Daniel Okafor"}
    for u in ws.people.users:
        u["name"] = names.get(u["id"], u["name"])


def test_the_gate_passes_staff_names_but_a_patient_named_like_them_is_held(ws):
    name_two_staff(ws)
    gate = PhiGate.for_workspace(ws)
    for text in ("Dr. Anna Weber reviews the Quality Check; Dr. Weber signs in the app.",
                 "Dr. Daniel Okafor is assigned."):  # fmt: skip
        verdict = gate.check(text, ["DEMO01-0001"])
        assert not verdict.held, (text, verdict.found)
    # a patient named like a user is still caught: only the user's own name is allowed
    assert gate.check("The next of kin is Anna Bell.", []).held
    assert gate.check("Dr Rupert Okafor signed the letter.", []).held  # not Dr. Daniel Okafor


def test_a_labelled_patient_or_next_of_kin_named_like_a_user_is_still_held(ws):
    # the users' name words are allowed in prose, never as a labelled patient or next of kin
    name_two_staff(ws)
    gate = PhiGate.for_workspace(ws)
    for text in ("Patient Anna Nair was admitted.", "Patient: Tom Weber", "Next of kin: Tom Weber",
                 "Patient: Rahul Hollis", "The patient, Priya Okafor, was admitted",
                 "Patient Weber was admitted.", "Next of kin: Okafor"):  # fmt: skip
        for cases in (["DEMO01-0001"], []):
            assert gate.check(text, cases).held, (text, cases)
    assert not gate.check("Reported by Dr. Daniel Okafor; Dr. Anna Weber signs.", []).held


def test_a_seeded_date_of_birth_in_words_or_a_street_without_its_postcode_is_held(ws):
    gate = PhiGate.for_workspace(ws)  # subject DEMO01-101-0001: born 1955-07-24
    for text in ("Born 24 July 1955.", "DOB: 24 Jul 1955", "born on July 24, 1955",
                 "Date of birth 24.07.1955", "lives at 9 Victoria Ridges"):  # fmt: skip
        for cases in (["DEMO01-0001"], []):
            assert gate.check(text, cases).held, (text, cases)


def test_counted_categories_are_not_a_label_with_a_value(ws):
    """Live run: "1 address, 1 date of birth and 1 phone number" in a redaction summary was
    held, the ADDRESS label reading the rest of the list as an address. A label word
    counted in lower case ("1 address", "5 hospital names and addresses") is a category,
    not a label; a real label with a value is still held."""
    gate = PhiGate.for_workspace(ws)
    summary = (
        "On `DEMO01-0001`, 104 identifiers were removed. troponin_results.xlsx: 17 "
        "patient names, 12 hospital record numbers, 4 other names, 1 address, 1 date "
        "of birth and 1 phone number. ecg_report.pdf: 2 hospital names and addresses, "
        "3 next-of-kin names, 2 e-mail addresses and 2 telephone numbers."
    )
    assert not gate.check(summary, ["DEMO01-0001"]).held, gate.check(summary, []).found
    for text in ("Address: 14 Oak Lane, Leeds LS2 9JT", "Patient: Tom Weber",
                 "Page 1 Patient: Tom Weber", "Tel 07700 900123"):  # fmt: skip
        assert gate.check(text, []).held, text


def test_the_gate_passes_the_words_live_answers_held_by_mistake(ws):
    """Live capture run: "you can do it here in Slack" was held (NER took Slack for a
    place), and "...isn't signed. No record I can see..." was held (the staff label "To"
    read in prose). Slack is the app's own word; a staff label counts only with a colon
    after it. A staff name after a real label is still held."""
    gate = PhiGate.for_workspace(ws)
    for text in ("You have one thing waiting, and you can do it here in Slack.",
                 "I haven't changed the narrative yet. The Quality Check isn't signed. No "
                 "record I can see shows that it was reviewed, so I want to check with you "
                 "first before I edit it.",
                 # 11 Dec live narrative: NER took the unit for a person (study.yaml allow)
                 "Troponin T was 1,240 ng/L on 14/03/2026 and 3,860 ng/L on 16/03/2026, "
                 "against a reference below 14 ng/L. [dossier p. 6]",
                 # 11 Dec live upload reply: "name." ended the sentence, not a label
                 "I added `discharge_summary.pdf` to `DEMO01-0001`, uploaded under your name. "
                 "Identifiers are being removed from it automatically now."):  # fmt: skip
        assert not gate.check(text, ["DEMO01-0001"]).held, gate.check(text, []).found
    for text in (
        "To: Dr Rupert Pemberton",
        "Signed: Rupert Pemberton",
        "Reported by: Ann Pike",
        "Name. Rupert Pemberton",
        "Patient name. Rupert Pemberton",
    ):
        assert gate.check(text, []).held, text
