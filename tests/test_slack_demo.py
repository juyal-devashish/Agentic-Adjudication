"""The Slack demo (plan P-57): DEMO01-0001 from the Slack import to the adjudicators'
Assignment (by the Data Manager in the app since P-65), through the runner with Slack on,
as the presenter sees it. A fake Slack client stands in for slack_sdk: nothing here
reaches Slack. Also: resetting a separate demo folder copies the committed config and
leaves the repo's data alone."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from adjud.paths import DataPaths
from adjud.review import submit
from adjud.runner import Runner
from adjud.slack_app.app import SlackHandlers
from adjud.slack_app.core import SlackActionsLog, Workspace
from adjud.slack_app.dm import SlackSettings
from adjud.workflow import State
from tests.test_slack import PRESENTER, FakeClient
from tests.test_slack_agent_demo import phi_in
from tools.reset_demo import DEMO_AES, reset

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "flow1-testkit"
CASE = "DEMO01-0001"


class FakeHomeClient:
    """Takes the App Home views the handlers publish."""

    def views_publish(self, user_id, view):
        pass


def dm_lines(posts: list[dict]) -> list[tuple[str, str, str, str | None]]:
    """(task, for whom, next step, app page) for each DM, as the presenter reads it."""
    out = []
    for p in posts:
        body = p["blocks"][0]["text"]["text"]
        task = re.search(r"Case \S+: (.+?)\*", body).group(1)
        who = re.search(r"For: (.+?)(?: \(|\n|$)", body).group(1)
        nxt = re.search(r"Next: (.+)", body).group(1)
        urls = [e["url"] for b in p["blocks"] if b["type"] == "actions" for e in b["elements"]]
        page = urls[0].split("8501/")[1].split("?")[0] if urls else None
        out.append((task, who, nxt, page))
    return out


def test_the_slack_demo_runs_from_the_import_to_the_assignment(tmp_path, monkeypatch):
    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    monkeypatch.setenv("NOTIFY_CHANNELS", "outbox,slack")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test-secret-token")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    client = FakeClient()
    monkeypatch.setattr(SlackSettings, "client", lambda self: client)
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    ws = Workspace(paths)
    ws.people.act_as(PRESENTER, "dm.dana")  # /adj act-as data manager
    runner = Runner(paths)
    store = runner.pipeline.store
    seen = 0

    def new_dms() -> list[tuple[str, str, str, str | None]]:
        """This case's DMs since the last call, sorted: one tick's order is not fixed."""
        nonlocal seen
        fresh, seen = client.posts[seen:], len(client.posts)
        return sorted(dm_lines([p for p in fresh if f"Case {CASE}:" in p["text"]]))

    # 1. The Data Manager presses Import queued files on their App Home; the runner sends the DMs
    handlers = SlackHandlers(ws, SlackActionsLog(paths))
    handlers.on_import_button(lambda *a, **k: None, {"user": {"id": PRESENTER}, "trigger_id": "T"},
                              FakeHomeClient())  # fmt: skip
    assert runner.pipeline.case_for("DEMO01|DEMO01-101-0001|AE-001") == CASE
    runner.tick(0)
    assert new_dms() == [("documents requested for an adjudication case", "Site user 101",
                          "Upload the documents", "documents")]  # fmt: skip
    # 2. The site user uploads in the app; identifiers are removed; the site user signs in the app
    folder = data / "demo_uploads" / "documents" / "DEMO01-101-0001_AE-001"
    from adjud.documents import upload

    upload(store, CASE, [(f.name, f.read_bytes()) for f in sorted(folder.iterdir())],
           "site101.coord")  # fmt: skip
    runner.tick(1)
    assert store.state(CASE).state == State.AWAITING_SITE_CONFIRMATION
    assert new_dms() == [("redacted documents are ready for your review", "Site user 101",
                          "Review the redacted pages and sign", "documents")]  # fmt: skip
    submit(store, CASE, "site101.coord", "demo", paths.config)
    runner.tick(2)  # handoff to Flow 2
    assert new_dms() == [
        ("documents received, ready for QC", "Safety Specialist",
         "Nothing more for you on this case now.", "qc"),  # the round is being prepared
        ("submission received", "Site user 101",
         "Nothing more for you on this case now.", "documents"),
    ]  # fmt: skip
    runner.tick(3)  # the Quality Check round, agents in replay
    assert store.state(CASE).state == State.QC_REVIEW
    assert new_dms() == [("a quality check needs your review", "Safety Specialist",
                          "Review the Quality Check and sign · suggested: pass", "qc")]  # fmt: skip
    # 3. The Safety Specialist signs the Quality Check in the app
    draft = next(e for e in store.events(CASE) if e["type"] == "narrative.drafted")
    text = store.get_file(CASE, draft["data"]["draft"]["path"]).decode()
    runner.flow2.sign_qc_pass(CASE, "ss.anna", "demo", text)
    # 4. The runner writes the Flow 3 package; the Data Manager is asked to assign (P-65)
    runner.tick(4)
    assert store.state(CASE).state == State.READY_FOR_ADJUDICATION
    assert new_dms() == [
        ("a case is ready: assign its adjudicators", "Data Manager",
         "Assign the adjudicators", "assignments"),
        ("case ready for adjudication", "Safety Specialist",
         "Nothing more for you on this case now.", "record"),
    ]  # fmt: skip
    # 5. The Data Manager chooses Adjudicators A and B in the app and starts the reviews;
    # the next pass DMs them
    runner.flow3.add_adjudicators(CASE, "dm.dana", ["adj.okafor", "adj.lindqvist"])
    runner.flow3.start_reviews(CASE, "dm.dana")
    runner.tick(5)
    assert store.state(CASE).state == State.ADJ_REVIEW  # the end of the demo
    assert new_dms() == [
        ("an adjudication review is assigned to you", "Adjudicator A",
         "Your independent review (round 1)", "adjudicate"),
        ("an adjudication review is assigned to you", "Adjudicator B",
         "Your independent review (round 1)", "adjudicate"),
    ]  # fmt: skip

    assert not phi_in(client.posts)  # ADR 0005: Clinical Content may go to Slack, PHI never


def notices_in_channels(posts: list[dict]) -> list[tuple[str, str]]:
    """(character channel, task) for each of this case's notices, sorted."""
    out = []
    for p in posts:
        found = re.search(rf"Case {CASE}: (.+?)\*", p["blocks"][0]["text"]["text"])
        if found:
            out.append((p["channel"], found.group(1)))
    return sorted(out)


def test_the_demo_case_runs_through_all_four_flows(tmp_path, monkeypatch):
    """P-60: DEMO01-0001 from the import to CLOSED and through a re-adjudication, as the
    presenter runs it: each character's notice reaches their own channel, Adjudicator 3,
    the CEC Coordinator and the pharmacovigilance mailbox included, and the answer sets of
    `scripts/slack-demo.sh answers` sign the reviews in the demo's own folder."""
    from adjud.documents import upload
    from adjud.flow3 import current_round
    from adjud.slack_app.core import Workspace as Ws
    from tools import make_flow3_fixtures as fx

    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    monkeypatch.setenv("NOTIFY_CHANNELS", "outbox,slack")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test-secret-token")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    client = FakeClient()
    monkeypatch.setattr(SlackSettings, "client", lambda self: client)
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))  # as scripts/slack-demo.sh exports it
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    ws: Ws = Workspace(paths)
    names = sorted(set(ws.people.character_channels.values()))
    ws.people.save_channel_ids({n: f"C-{n}" for n in names})  # as the Slack app makes them
    runner = Runner(paths)
    store, f3, f4 = runner.pipeline.store, runner.flow3, runner.flow4
    seen = 0
    now = 0

    def step() -> list[tuple[str, str]]:
        """One runner pass (10 s in the demo); this case's notices it sent."""
        nonlocal seen, now
        runner.tick(now)
        now += 1
        fresh, seen = client.posts[seen:], len(client.posts)
        return notices_in_channels(fresh)

    def task(person_id: str) -> str | None:
        found = [t.words for t in ws.tasks(ws.people.by_id[person_id]) if t.case_id == CASE]
        return found[0] if found else None

    # Flows 1 and 2, as test_the_slack_demo_runs_from_the_import_to_the_assignment
    runner.import_inbox()
    step()
    folder = data / "demo_uploads" / "documents" / "DEMO01-101-0001_AE-001"
    upload(store, CASE, [(f.name, f.read_bytes()) for f in sorted(folder.iterdir())],
           "site101.coord")  # fmt: skip
    step()
    submit(store, CASE, "site101.coord", "demo", paths.config)
    step()
    step()
    draft = next(e for e in store.events(CASE) if e["type"] == "narrative.drafted")
    text = store.get_file(CASE, draft["data"]["draft"]["path"]).decode()
    runner.flow2.sign_qc_pass(CASE, "ss.anna", "demo", text)
    assert ("C-data-manager", "a case is ready: assign its adjudicators") in step()
    assert task("dm.dana") == "Assign the adjudicators"
    f3.add_adjudicators(CASE, "dm.dana", ["adj.okafor", "adj.lindqvist"])  # in the app (P-65)
    f3.start_reviews(CASE, "dm.dana")
    assert task("dm.dana") is None
    assert step() == [
        ("C-adjudicator-1", "an adjudication review is assigned to you"),
        ("C-adjudicator-2", "an adjudication review is assigned to you"),
    ]

    # Flow 3: the reviews disagree, Adjudicator 3 settles one field, the committee the other
    assert fx.apply(CASE, "disputed") == ["Adjudicator 1: Adjudicator A",
                                          "Adjudicator 2: Adjudicator B"]  # fmt: skip
    assert step() == [("C-adjudicator-3", "disputed fields of an adjudication need your review")]
    assert task("adj.reyes") == "Review the disputed questions as Adjudicator 3"
    assert fx.apply(CASE, "disputed") == ["Adjudicator 3: Adjudicator C"]
    assert step() == [("C-cec-coordinator", "a case needs the adjudication committee")]
    assert store.state(CASE).state == State.CEC_MEETING
    note = next(json.loads(p.read_text()) for p in paths.outbox.glob("*committee_needed*"))
    assert note["link"].startswith("/committee?")  # straight to the page that records it
    assert task("cec.sofia") == "Record the committee meeting"
    f3.record_meeting(CASE, "cec.sofia", held_on="2026-11-05",
                      attendees=["adj.okafor", "adj.lindqvist", "adj.reyes"],
                      summary="The committee reviewed the dossier.",
                      decisions={"related_to_study_drug": "not_related"})  # fmt: skip
    assert task("cec.sofia") is None  # recorded: the Chair signs next
    assert task("adj.okafor") == "Sign the committee's consensus"
    assert step() == [("C-adjudicator-1", "a committee consensus needs your signature")]
    f3.sign_consensus(CASE, "adj.okafor", "demo",
                      shown=current_round(store, CASE).meeting["data"]["meeting"])  # fmt: skip

    # Flow 4: the Chair signs the outcome off (P-65), then outcome, export, the mock EDC's
    # acknowledgement, close
    assert step() == [("C-adjudicator-1", "an adjudication outcome needs your sign-off")]
    assert store.state(CASE).state == State.OUTCOME  # nothing is exported before it
    assert task("adj.okafor") == "Sign off the outcome"
    f4.sign_off(CASE, "adj.okafor", "demo", shown=f4.proposed(CASE)[1])
    sent = step() + step() + step()
    assert store.state(CASE).state == State.CLOSED
    assert ("C-cec-coordinator", "adjudication complete") in sent
    assert ("C-safety-specialist", "adjudication complete") in sent
    assert (data / "exports" / "edc" / f"{CASE}_round1.csv").exists()

    # Re-adjudication: round 2 with the same adjudicators, related → pharmacovigilance
    f4.start_readjudication(CASE, "cec.sofia", "demo", "The sponsor found a later ECG")
    assert step() == [  # the runner assigns the new round in the same pass
        ("C-adjudicator-1", "an adjudication review is assigned to you"),
        ("C-adjudicator-2", "an adjudication review is assigned to you"),
        ("C-safety-specialist", "re-adjudication started"),
    ]
    assert len(fx.apply(CASE, "related")) == 2
    sent = step()  # compared: the reviews agree; the outcome waits for the Chair
    f4.sign_off(CASE, "adj.okafor", "demo", shown=f4.proposed(CASE)[1])
    sent += step() + step() + step()
    assert store.state(CASE).state == State.CLOSED
    assert ("C-pharmacovigilance",
            "an adjudication outcome needs pharmacovigilance attention") in sent  # fmt: skip
    assert (data / "exports" / "edc" / f"{CASE}_round2.csv").exists()

    assert not phi_in(client.posts)  # ADR 0005: no PHI in Slack on the way
    from adjud.integrity import rebuild_all, verify_all

    assert all(r.ok for r in verify_all(paths))
    assert not any(r.changed for r in rebuild_all(paths, write=False))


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


def test_rahul_is_told_in_slack_when_ae_records_wait_and_imports_from_the_dm(tmp_path, monkeypatch):
    """P-57: a queued AE file is a notice to the data manager, once per file, as a DM with
    an Import queued files button (the import runs in Slack) and as an e-mail."""
    monkeypatch.setenv("NOTIFY_CHANNELS", "outbox,slack")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test-secret-token")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    client = FakeClient()
    monkeypatch.setattr(SlackSettings, "client", lambda self: client)
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    (data / "flow1-testkit").symlink_to(KIT)
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    ws = Workspace(paths)
    ws.people.act_as(PRESENTER, "dm.dana")
    runner = Runner(paths)
    runner.tick(0)
    runner.tick(1)  # still waiting: no second notice
    (dm,) = client.posts
    body = json.dumps(dm["blocks"])
    assert dm["text"] == "[DEMO01] AE records are waiting to be imported"
    assert "For: Data Manager" in body and "Case -" not in body
    buttons = [e for b in dm["blocks"] if b["type"] == "actions" for e in b["elements"]]
    assert buttons[0]["action_id"] == "import_queued"  # done here, in Slack
    assert buttons[1]["url"] == "http://localhost:8501/import?role=data_manager"
    assert not store_cases(runner)  # nothing imported until the Data Manager clicks

    handlers = SlackHandlers(ws, SlackActionsLog(paths))
    replies: list[dict] = []
    handlers.on_import_button(lambda *a, **k: None,
                              {"user": {"id": PRESENTER}, "response_url": "https://x"},
                              FakeHomeClient(), lambda **k: replies.append(k))  # fmt: skip
    assert store_cases(runner) == ["DEMO01-0001", "DEMO01-0002", "DEMO01-0003"]
    assert "3 new cases" in replies[0]["text"]
    (paths.inbox / "02_more.csv").write_text((paths.processed / "01_initial.csv").read_text())
    runner.tick(2)  # a new file: a new notice
    assert [p["text"] for p in client.posts].count(dm["text"]) == 2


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
    """data/demo (scripts/slack-demo.sh) has no kit of its own: the de-identification
    check and the PHI gate both fall back to the repository's kit, so the final check of
    every redacted file still searches for the subject's seeded identifiers."""
    from adjud.documents import DocumentProcessor
    from adjud.slack_app.phi_gate import PhiGate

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
