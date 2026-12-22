"""Rehearsal of the core demo script (the Flow 1 demo), end to end through
the same functions the UI calls. If this passes, every scenario in the script works on a
freshly reset demo."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from adjud.documents import documents_of, upload
from adjud.integrity import rebuild_all, verify_all
from adjud.paths import DataPaths
from adjud.review import change_redactions, delete_document, submission_status, submit
from adjud.runner import Runner
from adjud.workflow import State
from tools.reset_demo import DEMO_AES, reset

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "flow1-testkit"


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    data = tmp_path_factory.mktemp("demo") / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths)
    return Runner(paths)


def staged(runner, case_key, *names):
    folder = runner.paths.root / "demo_uploads" / "documents" / case_key
    return [(n, (folder / n).read_bytes()) for n in names]


def drop(runner, name):
    src = runner.paths.root / "demo_uploads" / "inbox_files" / name
    (runner.paths.inbox / name).write_bytes(src.read_bytes())
    runner.import_inbox()
    return json.loads((runner.paths.processed / f"{name}.report.json").read_text())


def test_1_to_3_import_reimport_updates(demo):
    rep = drop(demo, "01_initial.csv")
    assert (rep["records"], rep["new_cases"], rep["not_eligible"]) == (22, 11, 11)
    assert drop(demo, "02_reimport_identical.csv")["new_cases"] == 0
    rep = drop(demo, "03_updates.csv")
    assert (rep["new_cases"], rep["changed"], rep["stale"]) == (2, 2, 1)
    downgraded = demo.pipeline.case_for("DEMO01|DEMO01-101-0005|AE-006")
    st = demo.pipeline.case_state(downgraded)
    assert "no_longer_eligible" in st["flags"] and st["state"] == "AWAITING_DOCUMENTS"


def test_4_manual_entry(demo):
    v = json.loads((KIT / "inbox_scenarios" / "manual_entry_valid.json").read_text())
    r = demo.pipeline.manual_entry(v["record"], v["reason"], v["actor"])
    assert r.new_cases == 1


def test_5_text_pdfs_review_and_submit(demo):
    store = demo.pipeline.store
    cid = demo.pipeline.case_for("DEMO01|DEMO01-101-0001|AE-001")
    upload(
        store,
        cid,
        staged(
            demo,
            "DEMO01-101-0001_AE-001",
            "discharge_summary.pdf",
            "ecg_report.pdf",
            "troponin_results.xlsx",
        ),
        "site101.coord",
    )
    demo.run_case_steps()
    assert submission_status(store, cid).ready
    submit(store, cid, "site101.coord", "demo", demo.paths.config)
    demo.run_case_steps()  # handoff
    assert any(e["type"] == "handoff.flow2_ready" for e in store.events(cid))


def test_6_poor_scans_and_image_banner(demo):
    store = demo.pipeline.store
    cid = demo.pipeline.case_for("DEMO01|DEMO01-102-0004|AE-005")
    upload(
        store,
        cid,
        staged(
            demo,
            "DEMO01-102-0004_AE-005",
            "summary_letter_lowquality.jpg",
            "referral_letter_mixed.pdf",
        ),
        "site102.coord",
    )
    demo.run_case_steps()
    processed = documents_of(store, cid).processed
    assert {n: d["status"] for n, d in processed.items()} == {
        "summary_letter_lowquality.jpg": "verified",
        "referral_letter_mixed.pdf": "verified",
    }


def test_7_identifier_learned_in_one_file_is_removed_from_another(demo):
    """The residual-then-add-term flow is covered by tests/test_review.py (TC-DOC-M2/M3).
    Here: the MRN learned from the German letter's banner is also removed from a later,
    unlabelled lab note of the same case."""
    import pymupdf

    store = demo.pipeline.store
    cid = demo.pipeline.case_for("DEMO01|DEMO01-104-0006|AE-007")
    letter = staged(demo, "DEMO01-104-0006_AE-007", "entlassungsbrief.pdf")
    upload(store, cid, letter, "site104.coord")
    demo.run_case_steps()
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Lab sample 8859641 received.")  # bare number
        sample = doc.tobytes()
    upload(store, cid, [("lab_sample.pdf", sample)], "site104.coord")
    demo.run_case_steps()
    done = documents_of(store, cid).processed["lab_sample.pdf"]
    assert done["status"] == "verified" and done["findings"] >= 1


def test_8_untick_with_reason(demo):
    store = demo.pipeline.store
    cid = demo.pipeline.case_for("DEMO01|DEMO01-104-0006|AE-007")
    done = documents_of(store, cid).processed["entlassungsbrief.pdf"]
    report = store.get_json(cid, done["report"]["path"])
    staff = next(f for f in report["findings"] if f["category"] == "STAFF_NAME")
    change_redactions(
        store,
        cid,
        "site104.coord",
        reason="Treating physician may stay",
        keep=[{"file": "entlassungsbrief.pdf", **staff}],
    )
    demo.run_case_steps()
    assert store.state(cid).state == State.AWAITING_SITE_CONFIRMATION


def test_9_rejections(demo):
    store = demo.pipeline.store
    cid = demo.pipeline.case_for("DEMO01|DEMO01-104-0006|AE-007")
    upload(
        store,
        cid,
        staged(
            demo,
            "DEMO01-104-0006_AE-007",
            "befund_verschluesselt.pdf",
            "ekg_beschaedigt.pdf",
            "notizen.txt",
            "roentgen_thorax.pdf",
        ),
        "site104.coord",
    )
    demo.run_case_steps()
    processed = documents_of(store, cid).processed
    assert processed["befund_verschluesselt.pdf"]["reject_code"] == "ENCRYPTED"
    assert processed["ekg_beschaedigt.pdf"]["reject_code"] == "CORRUPT"
    assert processed["notizen.txt"]["reject_code"] == "UNSUPPORTED_TYPE"
    assert processed["roentgen_thorax.pdf"]["status"] == "verified"
    assert not submission_status(store, cid).ready
    for name in ("befund_verschluesselt.pdf", "ekg_beschaedigt.pdf", "notizen.txt"):
        delete_document(store, cid, name, "site104.coord", reason="rejected")
    assert submission_status(store, cid).ready


def test_11_tamper_detected_and_state_rebuilt(demo):
    assert all(r.ok for r in verify_all(demo.paths))
    cid = demo.pipeline.case_for("DEMO01|DEMO01-101-0001|AE-001")
    log = demo.pipeline.store.case_dir(cid) / "events.jsonl"
    original = log.read_text()
    lines = original.splitlines()
    rec = json.loads(lines[1])
    rec["actor"] = "someone.else"
    lines[1] = json.dumps(rec)
    log.write_text("\n".join(lines) + "\n")
    bad = [r for r in verify_all(demo.paths) if not r.ok]
    assert len(bad) == 1 and "line 2" in bad[0].problems[0]
    log.write_text(original)
    for case_id in demo.pipeline.store.list_cases():
        (demo.pipeline.store.case_dir(case_id) / "case.json").unlink()
    rebuild_all(demo.paths)
    assert all(r.ok for r in verify_all(demo.paths))
    assert not any(r.changed for r in rebuild_all(demo.paths, write=False))


def test_flows_1_and_2_demo_in_replay_mode(tmp_path, monkeypatch):
    """The Flows 1+2 demo (README): a site drops one ZIP; code and the recorded agent
    answers do the work between the people's steps, and the case reaches adjudication
    with exactly two signatures in its audit trail: the site's submission, and the Safety
    Specialist's one Quality Check signature over the QC pass and the AI-drafted narrative
    (P-37, P-39). A case whose letter has no title is typed by the agent, but the recorded
    live answer is unsure (confidence 0.7), so the Safety Specialist gets no suggestion."""
    import io
    import zipfile

    from adjud.paths import DataPaths
    from adjud.review import submit
    from adjud.runner import Runner
    from adjud.workflow import State
    from tools.reset_demo import reset

    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, preload=True)
    runner = Runner(paths)
    runner.run_once()
    store = runner.pipeline.store
    runner.take_uploads()  # folders for every case waiting for documents
    cases = {}
    for folder, site in (("DEMO01-101-0001_AE-001", "101"), ("DEMO01-102-0004_AE-005", "102")):
        subject, ae = folder.split("_")
        cid = runner.pipeline.case_for(f"DEMO01|{subject}|{ae}")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for f in sorted((KIT / "documents" / folder).iterdir()):
                zf.writestr(f.name, f.read_bytes())
        (paths.uploads / cid / "documents.zip").write_bytes(buf.getvalue())
        cases[cid] = f"site{site}.coord"
    runner.take_uploads()
    runner.take_uploads()  # unchanged since the last tick: imported
    runner.run_case_steps()  # identifiers removed
    for cid, site in cases.items():
        assert store.state(cid).state == State.AWAITING_SITE_CONFIRMATION
        submit(store, cid, site, "demo", paths.config)  # the one human signature
    for _ in range(2):  # handoff, QC (+ agents)
        runner.run_case_steps()
    (ae001, site), (ae005, _) = cases.items()
    assert store.state(ae001).state == State.QC_REVIEW  # every case waits for a person
    review = store.get_json(ae001, "qc/checks_v1.json")
    assert review["proposal"] == "pass" and review["suggestion"]["status"] == "ok"
    assert review["narrative"]["source"] == "ai"  # drafted before the review (P-39)
    text = store.get_file(ae001, review["narrative"]["draft"]["path"]).decode()
    edited = text + "\nThe patient was discharged home."
    runner.flow2.sign_qc_pass(ae001, "ss.anna", "demo", edited)
    runner.run_case_steps()  # Flow 3 handoff
    assert store.state(ae001).state == State.READY_FOR_ADJUDICATION
    signed = [e["type"] for e in store.events(ae001) if e.get("signature")]
    assert signed == ["submission.signed", "quality_check.signed"]
    passed = next(e for e in store.events(ae001) if e["type"] == "quality_check.signed")
    assert passed["data"]["edited"]  # the edited narrative, not the draft, goes forward
    package = store.get_json(ae001, "handoff/flow3_manifest.json")
    assert package["narrative"]["path"] == passed["data"]["narrative"]["path"]
    people = {e["actor"] for e in store.events(ae001)} - {"system:upload-folder"}
    assert {a for a in people if not a.startswith("system:")} == {site, "ss.anna"}
    assert store.state(ae005).state == State.QC_REVIEW
    assert store.get_json(ae005, "qc/checks_v1.json")["proposal"] == "unclear"


def test_the_short_demo_has_three_cases_and_keeps_its_recorded_ai(tmp_path, monkeypatch):
    """`tools.reset_demo` without --all: three cases and one record that is not eligible,
    and the recorded agent answers still match although the case numbers changed. The
    three demo stories (P-39): AE-001 a suggested pass, AE-005 nothing pre-selected (the
    AI is not sure), AE-006 a suggested query for the missing required documents."""
    from adjud.documents import upload
    from adjud.paths import DataPaths
    from adjud.review import submit
    from adjud.runner import Runner
    from adjud.workflow import State
    from tools.reset_demo import DEMO_AES, reset

    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    staged = sorted(p.name for p in (paths.root / "demo_uploads" / "documents").iterdir())
    assert staged == ["DEMO01-101-0001_AE-001", "DEMO01-101-0005_AE-006",
                      "DEMO01-102-0004_AE-005"]  # fmt: skip
    runner = Runner(paths)
    runner.run_once()
    pipe, store = runner.pipeline, runner.pipeline.store
    assert sorted(store.list_cases()) == ["DEMO01-0001", "DEMO01-0002", "DEMO01-0003"]
    assert pipe.case_for("DEMO01|DEMO01-102-0004|AE-005") == "DEMO01-0002"
    for folder in staged:
        subject, ae = folder.split("_")
        cid, site = pipe.case_for(f"DEMO01|{subject}|{ae}"), f"site{subject[7:10]}.coord"
        files = sorted((KIT / "documents" / folder).iterdir())
        upload(store, cid, [(f.name, f.read_bytes()) for f in files], site)
        runner.run_case_steps()
        submit(store, cid, site, "demo", paths.config)
    for _ in range(2):
        runner.run_case_steps()
    clean = store.get_json("DEMO01-0001", "qc/checks_v1.json")
    assert clean["proposal"] == "pass" and clean["suggestion"]["label"] == "AI"  # recorded
    assert clean["narrative"]["source"] == "ai" and clean["narrative"]["simulated"] is False
    unsure = store.get_json("DEMO01-0002", "qc/checks_v1.json")
    assert unsure["proposal"] == "unclear" and unsure["ai"][0]["label"] == "AI"
    more = store.get_json("DEMO01-0003", "qc/checks_v1.json")
    assert more["proposal"] == "query" and more["query_codes"] == ["missing_document"]
    assert more["suggestion"]["would_help"]  # the AI's advice, beside code's required list
    for cid in ("DEMO01-0001", "DEMO01-0002", "DEMO01-0003"):
        assert store.state(cid).state == State.QC_REVIEW  # one stop, a person decides


def round_two_after_a_query(tmp_path, monkeypatch, edit: str | None = None):
    """DEMO01-0001 in round 2 of the Quality check: a query (after an unsigned narrative
    edit, if given), the site's discharge summary sent again (no recorded AI answer for
    it, so round 2 has only the template), signed and checked. Returns (paths, runner,
    store, case id, round 1's AI narrative)."""
    from adjud.documents import upload
    from adjud.paths import DataPaths
    from adjud.review import submit
    from adjud.runner import Runner
    from tools.reset_demo import DEMO_AES, reset

    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    runner = Runner(paths)
    runner.run_once()
    store, cid, site = runner.pipeline.store, "DEMO01-0001", "site101.coord"
    files = sorted((KIT / "documents" / "DEMO01-101-0001_AE-001").iterdir())
    upload(store, cid, [(f.name, f.read_bytes()) for f in files], site)
    runner.run_case_steps()
    submit(store, cid, site, "demo", paths.config)
    for _ in range(2):
        runner.run_case_steps()
    first = store.get_json(cid, "qc/checks_v1.json")["narrative"]
    assert first["source"] == "ai"
    ai_text = store.get_file(cid, first["draft"]["path"]).decode()

    if edit:
        runner.flow2.save_narrative_draft(cid, "ss.anna", edit, via="app")
    runner.flow2.open_query(cid, ["missing_document"], "Send the discharge summary again.",
                            user_id="ss.anna", password="demo")  # fmt: skip
    again = files[0]
    upload(store, cid, [("discharge_summary-2.pdf", again.read_bytes())], site)
    runner.run_case_steps()
    submit(store, cid, site, "demo", paths.config)
    for _ in range(2):
        runner.run_case_steps()
    return paths, runner, store, cid, ai_text


def test_after_a_query_the_narrative_is_the_ai_draft_from_before_it(tmp_path, monkeypatch):
    """Nirav's run (P-59): the Safety Specialist sends a query without editing the AI
    narrative; the site answers with a new document, for which no AI answer is recorded,
    so round 2 has only the study template. The Quality check page and the Agent start
    from round 1's AI narrative."""
    from adjud.agent.tools import agent_toolbox
    from adjud.agent.workspace import Workspace
    from adjud.flow2 import qc_drafts
    from adjud.workflow import State

    paths, runner, store, cid, ai_text = round_two_after_a_query(tmp_path, monkeypatch)
    assert store.state(cid).state == State.QC_REVIEW
    assert store.get_json(cid, "qc/checks_v2.json")["narrative"]["source"] == "template"
    drafts = qc_drafts(store, cid)
    assert drafts.narrative == ai_text and drafts.narrative_via == "earlier_ai"
    assert drafts.narrative_round == 1 and not drafts.narrative_edited
    ws = Workspace(paths)
    toolbox = agent_toolbox(ws, ws.people.by_id["ss.anna"])
    said = json.loads(toolbox.call("narrative_draft", {"case": cid}))
    assert said["source"] == "AI, from before the query to the site"
    assert said["text"] == ai_text and not said["edited_unsigned"]


def test_a_carried_narrative_signed_unchanged_is_recorded_as_unchanged(tmp_path, monkeypatch):
    """QA (2026-11-19): round 1's AI narrative, carried into round 2 and signed as it was,
    was recorded as an edit of round 2's template, crediting the AI's text to the Safety
    Specialist; a carried edit likewise. The signature records what was carried."""
    paths, runner, store, cid, ai_text = round_two_after_a_query(tmp_path, monkeypatch)
    runner.flow2.sign_qc_pass(cid, "ss.anna", "demo", ai_text)
    signed = next(e for e in store.events(cid) if e["type"] == "quality_check.signed")["data"]
    assert signed["source"] == "ai" and signed["edited"] is False
    assert signed["carried_from_round"] == 1
    assert store.get_file(cid, signed["draft"]["path"]).decode() == ai_text


def test_a_carried_edit_is_compared_with_the_draft_it_was_made_from(tmp_path, monkeypatch):
    paths, runner, store, cid, ai_text = round_two_after_a_query(
        tmp_path, monkeypatch, edit="The patient had chest pain. Edited before the query."
    )
    from adjud.flow2 import qc_drafts

    kept = qc_drafts(store, cid).narrative
    runner.flow2.sign_qc_pass(cid, "ss.anna", "demo", kept)
    signed = next(e for e in store.events(cid) if e["type"] == "quality_check.signed")["data"]
    assert signed["source"] == "ai" and signed["edited"] is True  # edited from round 1's AI
    assert store.get_file(cid, signed["draft"]["path"]).decode() == ai_text


def test_reset_keeps_corpus_metrics_and_stages_demo_files(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True)
    paths.metrics.mkdir(exist_ok=True)
    (paths.metrics / "latest.json").write_text("{}")
    reset(paths)
    assert (paths.metrics / "latest.json").exists()
    assert (data / "demo_uploads" / "inbox_files" / "01_initial.csv").exists()
    assert (data / "demo_uploads" / "documents" / "DEMO01-101-0001_AE-001").is_dir()
    assert not any(paths.inbox.iterdir())


def test_a_reset_of_a_separate_demo_folder_brings_its_config_and_spares_data(tmp_path):
    """P-57: the demo runs in its own folder (ADJUD_DATA_DIR=data/demo), so starting over
    never touches the presenter's ./data. The committed config is copied into a folder
    that has none; config already there is kept as it is."""
    before = sorted(p.name for p in (ROOT / "data").iterdir())
    fresh = DataPaths(tmp_path / "demo")
    reset(fresh, preload=True, only=DEMO_AES)
    assert (fresh.config / "users.yaml").read_bytes() == (
        ROOT / "data" / "config" / "users.yaml"
    ).read_bytes()
    assert [p.name for p in fresh.inbox.iterdir()] == ["01_initial.csv"]
    (fresh.config / "users.yaml").write_text("users: []\n")  # a local change survives
    reset(fresh, only=DEMO_AES)
    assert (fresh.config / "users.yaml").read_text() == "users: []\n"
    assert sorted(p.name for p in (ROOT / "data").iterdir()) == before


def test_a_demo_folder_copied_earlier_takes_new_committed_settings(tmp_path):
    """P-58: a demo folder copied before the Agent's settings existed gets them on the next
    reset; a file the presenter changed there is kept, and an old copy is kept beside."""
    committed = (ROOT / "data" / "config" / "DEMO01" / "study.yaml").read_bytes()
    fresh = DataPaths(tmp_path / "demo")
    reset(fresh, only=DEMO_AES)
    study = fresh.config / "DEMO01" / "study.yaml"
    study.write_text("stale: true\n")  # as copied before P-58, with no record of the copy
    (fresh.config / ".copied.json").unlink()
    reset(fresh, only=DEMO_AES)
    assert study.read_bytes() == committed
    assert study.with_name("study.yaml.kept").read_text() == "stale: true\n"
    record = json.loads((fresh.config / ".copied.json").read_text())
    study.write_text("old copy\n")  # as copied, before data/config changed
    record["DEMO01/study.yaml"] = hashlib.sha256(b"old copy\n").hexdigest()
    (fresh.config / ".copied.json").write_text(json.dumps(record))
    reset(fresh, only=DEMO_AES)  # unchanged in the demo folder: it follows data/config
    assert study.read_bytes() == committed


def store_cases(runner: Runner) -> list[str]:
    return sorted(runner.pipeline.store.list_cases())


def test_a_new_file_notice_restarts_the_auto_import_countdown(tmp_path):
    """A reset from the app leaves the runner going: the queued file gets the full
    inbox_poll_minutes for the data manager's own import, counted from its notice."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, only=DEMO_AES)
    runner = Runner(paths)
    wait = runner.inbox_poll_seconds
    runner.tick(0)
    reset(paths, preload=True, only=DEMO_AES)  # Reset the demo, late in the interval
    runner.tick(wait - 10)
    runner.tick(wait + 10)  # the old countdown would have imported here
    assert not store_cases(runner)
    runner.tick(2 * wait)
    assert store_cases(runner) == ["DEMO01-0001", "DEMO01-0002", "DEMO01-0003"]


def test_a_demo_folder_without_the_kit_still_checks_for_the_seeded_identities(tmp_path):
    """data/demo (scripts/demo.sh) has no kit of its own: the de-identification
    check and the PHI gate both fall back to the repository's kit, so the final check of
    every redacted file still searches for the subject's seeded identifiers."""
    from adjud.agent.phi_gate import PhiGate
    from adjud.agent.workspace import Workspace
    from adjud.documents import DocumentProcessor

    paths = DataPaths(tmp_path / "demo")
    reset(paths, preload=True, only=DEMO_AES)  # copies the config, links no kit
    assert not (paths.root / "flow1-testkit").exists()
    runner = Runner(paths)
    processor = DocumentProcessor(runner.pipeline.store, paths.config)
    assert "DEMO01-101-0001" in processor.identities
    assert PhiGate.for_workspace(Workspace(paths)).identities == processor.identities


def test_a_reset_just_before_the_poll_still_tells_the_data_manager_first(tmp_path):
    """QA (2026-11-19): a reset a few seconds before the 5-minute poll imported the file
    at once, with no notice; the notice now comes first and restarts the countdown."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, only=DEMO_AES)
    runner = Runner(paths)
    wait = runner.inbox_poll_seconds
    runner.tick(0)
    reset(paths, preload=True, only=DEMO_AES)
    runner.tick(wait)  # exactly when the old countdown was due
    assert not store_cases(runner)
    assert [f.name.split("-")[-1] for f in sorted(paths.outbox.glob("*.json"))] == [
        "ae_file_waiting.json"
    ]


def test_the_demo_case_runs_through_all_four_flows(tmp_path, monkeypatch):
    """P-60: DEMO01-0001 from the import to CLOSED and through a re-adjudication, as the
    presenter runs it: each person's notice is queued for them, Adjudicator 3, the CEC
    Coordinator and the pharmacovigilance mailbox included, each step is that person's
    Task, and the answer sets of `scripts/demo.sh answers` sign the reviews."""
    from adjud.agent.workspace import Workspace
    from adjud.flow3 import current_round
    from adjud.review import submit
    from tools import make_flow3_fixtures as fx

    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))  # as scripts/demo.sh exports it
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    ws = Workspace(paths)
    runner = Runner(paths)
    store, f3, f4 = runner.pipeline.store, runner.flow3, runner.flow4
    case = "DEMO01-0001"
    seen: set[str] = set()
    now = 0

    def step() -> list[tuple[str, str]]:
        """One runner pass (10 s in the demo); this case's notices queued since the last."""
        nonlocal now
        runner.tick(now)
        now += 1
        fresh = [json.loads(p.read_text()) for p in sorted(paths.outbox.glob("*.json"))
                 if p.name not in seen]  # fmt: skip
        seen.update(p.name for p in paths.outbox.glob("*.json"))
        return sorted((n["to"], n["template"]) for n in fresh if n.get("case_id") == case)

    def task(person_id: str) -> str | None:
        found = [t.words for t in ws.tasks(ws.people.by_id[person_id]) if t.case_id == case]
        return found[0] if found else None

    # Flows 1 and 2
    runner.import_inbox()
    step()
    folder = data / "demo_uploads" / "documents" / "DEMO01-101-0001_AE-001"
    upload(store, case, [(f.name, f.read_bytes()) for f in sorted(folder.iterdir())],
           "site101.coord")  # fmt: skip
    step()
    submit(store, case, "site101.coord", "demo", paths.config)
    step()
    step()
    draft = next(e for e in store.events(case) if e["type"] == "narrative.drafted")
    text = store.get_file(case, draft["data"]["draft"]["path"]).decode()
    runner.flow2.sign_qc_pass(case, "ss.anna", "demo", text)
    assert step() == [("role:data_manager", "adjudicators_to_assign"),
                      ("role:safety_specialist", "ready_for_adjudication")]  # fmt: skip
    assert task("dm.dana") == "Assign the adjudicators"
    f3.add_adjudicators(case, "dm.dana", ["adj.okafor", "adj.lindqvist"])  # in the app (P-65)
    f3.start_reviews(case, "dm.dana")
    assert task("dm.dana") is None
    assert step() == [("user:adj.lindqvist", "adjudication_assigned"),
                      ("user:adj.okafor", "adjudication_assigned")]  # fmt: skip

    # Flow 3: the reviews disagree, Adjudicator 3 settles one field, the committee the other
    assert fx.apply(case, "disputed") == ["Adjudicator 1: Adjudicator A",
                                          "Adjudicator 2: Adjudicator B"]  # fmt: skip
    assert step() == [("user:adj.reyes", "adj3_assigned")]
    assert task("adj.reyes") == "Review the disputed questions as Adjudicator 3"
    assert fx.apply(case, "disputed") == ["Adjudicator 3: Adjudicator C"]
    assert step() == [("role:cec_coordinator", "committee_needed")]
    assert store.state(case).state == State.CEC_MEETING
    note = next(json.loads(p.read_text()) for p in paths.outbox.glob("*committee_needed*"))
    assert note["link"].startswith("/committee?")  # straight to the page that records it
    assert task("cec.sofia") == "Record the committee meeting"
    f3.record_meeting(case, "cec.sofia", held_on="2026-11-05",
                      attendees=["adj.okafor", "adj.lindqvist", "adj.reyes"],
                      summary="The committee reviewed the dossier.",
                      decisions={"related_to_study_drug": "not_related"})  # fmt: skip
    assert task("cec.sofia") is None  # recorded: the Chair signs next
    assert task("adj.okafor") == "Sign the committee's consensus"
    assert step() == [("user:adj.okafor", "consensus_to_sign")]
    f3.sign_consensus(case, "adj.okafor", "demo",
                      shown=current_round(store, case).meeting["data"]["meeting"])  # fmt: skip

    # Flow 4: the Chair signs the outcome off (P-65), then outcome, export, the mock EDC's
    # acknowledgement, close
    assert step() == [("user:adj.okafor", "outcome_to_sign")]
    assert store.state(case).state == State.OUTCOME  # nothing is exported before it
    assert task("adj.okafor") == "Sign off the outcome"
    f4.sign_off(case, "adj.okafor", "demo", shown=f4.proposed(case)[1])
    sent = step() + step() + step()
    assert ("role:cec_coordinator", "adjudication_complete") in sent
    assert ("role:safety_specialist", "adjudication_complete") in sent
    assert store.state(case).state == State.CLOSED
    assert (data / "exports" / "edc" / f"{case}_round1.csv").exists()

    # Re-adjudication: round 2 with the same adjudicators, related → pharmacovigilance
    f4.start_readjudication(case, "cec.sofia", "demo", "The sponsor found a later ECG")
    assert step() == [("role:safety_specialist", "readjudication_started"),  # the same pass
                      ("user:adj.lindqvist", "adjudication_assigned"),
                      ("user:adj.okafor", "adjudication_assigned")]  # fmt: skip
    assert len(fx.apply(case, "related")) == 2
    sent = step()  # compared: the reviews agree; the outcome waits for the Chair
    f4.sign_off(case, "adj.okafor", "demo", shown=f4.proposed(case)[1])
    sent += step() + step() + step()
    assert ("mailbox:pharmacovigilance", "outcome_for_pv") in sent
    assert store.state(case).state == State.CLOSED
    assert (data / "exports" / "edc" / f"{case}_round2.csv").exists()
    assert all(r.ok for r in verify_all(paths))
    assert not any(r.changed for r in rebuild_all(paths, write=False))
