"""Many studies on one platform (plan P-67, docs/study-setup-options.md): the register and
its audit trail, creating a study, roles per study, each person seeing only their studies,
and no case, task, notice or signature crossing from one study to another. Offline:
TestClient, AI off, no Teams."""

from __future__ import annotations

import json
import shutil

import pytest
import yaml

from adjud.delivery import directory, people
from adjud.flow2 import Flow2, _safety_specialist
from adjud.flow3 import Flow3
from adjud.integrity import verify_all
from adjud.paths import DataPaths
from adjud.runner import Runner, StudyRunners
from adjud.signatures import SignatureRefused
from adjud.store import CaseNotFound, FileCaseStore
from adjud.studies import LEGACY_STUDY, StudyRefused, StudyStore
from tests.committed_config import ROOT, copy_config
from tests.test_api import client
from tools.reset_demo import DEMO_AES, reset

NEW = "CARD02"
DETAILS = {"name": "Cardio Outcomes Study", "protocol_number": "CO-2027-01",
           "sponsor": "Synthetic Cardio Ltd"}  # fmt: skip
ADMIN, DBP, DM, SS, SITE = "admin.lena", "dbp.omar", "dm.dana", "ss.anna", "site101.coord"


@pytest.fixture
def demo(tmp_path, monkeypatch) -> DataPaths:
    """The short demo (three Demo Study cases) in a folder with its own copy of the config:
    creating a study writes a settings folder into config/, never the repository's."""
    data = tmp_path / "data"
    copy_config(data / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    Runner(paths).run_once()
    return paths


def second_study(paths: DataPaths) -> None:
    """The Database Programmer creates CARD02 from the Demo Study's settings (P-74) and adds
    the Data Manager as its Safety Specialist, site user 101 as its site and the Admin as
    its Data Manager."""
    dbp = client(paths, DBP)
    r = dbp.post("/api/studies", json={"id": NEW, **DETAILS, "settings_from": LEGACY_STUDY})
    assert r.status_code == 200, r.text
    for member in ({"user": DM, "role": "safety_specialist"},
                   {"user": SITE, "role": "site", "site": "101"},
                   {"user": ADMIN, "role": "data_manager"}):  # fmt: skip
        r = dbp.post(f"/api/studies/{NEW}/members", json=member)
        assert r.status_code == 200, r.text


def subject_in_the_edc(paths: DataPaths, study: str = NEW) -> str:
    """The first Demo Study subject's synthetic EDC rows again, as a subject of `study`
    (the mock EDC knows only the Demo Study's subjects). Returns its AE row as a CSV."""
    old, new = f"{LEGACY_STUDY}-101-0001", f"{study}-101-0001"
    for f in paths.edc_mock.glob("*.csv"):
        lines = f.read_text().splitlines()
        f.write_text("\n".join(lines + [x.replace(old, new).replace(f"{LEGACY_STUDY},", f"{study},")
                                       for x in lines if old in x]) + "\n")  # fmt: skip
    row = (ROOT / "data/flow1-testkit/inbox_scenarios/01_initial.csv").read_text().splitlines()
    return "\n".join([row[0], row[1].replace(LEGACY_STUDY, study)]) + "\n"


def import_one(paths: DataPaths, study: str = NEW) -> str:
    """One serious AE for the study, imported by its Data Manager through the app."""
    csv = subject_in_the_edc(paths, study)
    dm = client(paths, ADMIN)  # CARD02's Data Manager
    assert dm.post(f"/api/studies/{study}/open").status_code == 200
    r = dm.post("/api/import/file", files={"file": ("card02.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    ids = [cs.case_id for cs in FileCaseStore(paths, study=study).list_case_states()]
    assert ids == [f"{study}-0001"]
    return ids[0]


def test_a_folder_from_before_becomes_the_demo_study_without_touching_a_case(tmp_path):
    """Migration: users.yaml's roles become the Demo Study's members; no case log changes;
    once only."""
    data = tmp_path / "data"
    copy_config(data / "config")
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    shutil.rmtree(data / "studies")  # as a data folder written before P-67
    Runner(paths).run_once()
    before = {p: p.read_bytes() for p in (data / "cases").rglob("events.jsonl")}
    store = StudyStore(paths)
    assert not store.exists() and list(store.studies()) == [LEGACY_STUDY]  # read, not written

    assert store.migrate() and not store.migrate()
    users = yaml.safe_load((data / "config" / "users.yaml").read_text())["users"]
    members = store.members(LEGACY_STUDY)
    assert {u["id"]: u["role"] for u in users} == {u: m.role for u, m in members.items()}
    assert members[SITE].site == "101" and members["adj.okafor"].chair
    assert store.study(LEGACY_STUDY).name == "Demo Study"
    assert before == {p: p.read_bytes() for p in (data / "cases").rglob("events.jsonl")}
    assert all(r.ok for r in verify_all(paths))


def test_only_the_database_programmer_creates_a_study_and_its_settings_are_copied(demo):
    body = {"id": NEW, **DETAILS, "settings_from": LEGACY_STUDY}
    for who in (DM, ADMIN):  # P-74: the Admin manages people, not studies
        r = client(demo, who).post("/api/studies", json=body)
        assert r.status_code == 409 and "Database Programmer" in r.json()["detail"], who
    assert client(demo, ADMIN).get("/api/session").json()["may_create_study"] is False
    admin = client(demo, DBP)
    bad = admin.post("/api/studies", json={"id": "CARD-02", **DETAILS,
                                           "settings_from": LEGACY_STUDY})  # fmt: skip
    assert bad.status_code == 409 and "hyphens" in bad.json()["detail"]
    assert (
        admin.post(
            "/api/studies", json={"id": NEW, **DETAILS, "settings_from": LEGACY_STUDY}
        ).status_code
        == 200
    )
    again = admin.post("/api/studies", json={"id": NEW, **DETAILS, "settings_from": LEGACY_STUDY})
    assert again.status_code == 409

    cfg = demo.study_config(NEW)
    assert yaml.safe_load((cfg / "study.yaml").read_text())["study"] == NEW
    assert f"{NEW}-*" in (cfg / "deid_policy.yaml").read_text()  # its case IDs stay readable
    assert not (cfg / "ai_replays").exists()
    # the creator is its Database Programmer, and the session moved into it
    me = admin.get("/api/session").json()
    assert (me["study"], me["study_name"], me["person"]["role"]) == (
        NEW, DETAILS["name"], "database_programmer")  # fmt: skip


def test_a_person_holds_a_different_role_in_each_study(demo):
    second_study(demo)
    dana = client(demo, DM)
    mine = {s["id"]: s["role_words"] for s in dana.get("/api/studies").json()["studies"]}
    assert mine == {LEGACY_STUDY: "Data manager", NEW: "Safety Specialist"}
    assert dana.get("/api/session").json()["person"]["role"] == "data_manager"  # first study
    assert dana.get("/api/import").status_code == 200
    opened = dana.post(f"/api/studies/{NEW}/open").json()
    assert (opened["study"], opened["person"]["role"]) == (NEW, "safety_specialist")
    assert dana.get("/api/import").status_code == 403  # not a Data Manager here

    # the role holds where it matters: at signing, in notices and in the adjudicator pool
    demo_flow, new_flow = (Flow2(FileCaseStore(demo, study=s), demo.config, s)
                           for s in (LEGACY_STUDY, NEW))  # fmt: skip
    with pytest.raises(SignatureRefused):
        _safety_specialist(demo_flow.users(), DM)
    assert _safety_specialist(new_flow.users(), DM)["role"] == "safety_specialist"
    new_people = directory(demo.config, NEW, demo)
    assert [u["id"] for u in people("role:safety_specialist", new_people)] == [DM]
    assert SS not in {u["id"] for u in new_people}  # not a member: never notified
    assert Flow3(FileCaseStore(demo, study=NEW), demo.config, NEW).chair() is None


def test_each_person_sees_only_their_studies(demo):
    second_study(demo)
    anna = client(demo, SS)  # in the Demo Study only
    assert [s["id"] for s in anna.get("/api/studies").json()["studies"]] == [LEGACY_STUDY]
    assert anna.post(f"/api/studies/{NEW}/open").status_code == 404
    assert anna.get(f"/api/studies/{NEW}/setup").status_code == 403
    # the people a sign-in can choose from say how many studies each is in
    people_ = {p["id"]: p for p in anna.get("/api/session/people").json()["people"]}
    assert (people_[DM]["studies"], people_[SS]["studies"]) == (2, 1)

    # a member removed from a study loses it at once; giving and taking access is the
    # Database Programmer's (P-74)
    assert client(demo, ADMIN).delete(f"/api/studies/{NEW}/members/{DM}").status_code == 409
    dbp = client(demo, DBP)
    assert dbp.delete(f"/api/studies/{NEW}/members/{DM}").status_code == 200
    dana = client(demo, DM)
    assert [s["id"] for s in dana.get("/api/studies").json()["studies"]] == [LEGACY_STUDY]
    assert dana.post(f"/api/studies/{NEW}/open").status_code == 404


def test_no_case_crosses_from_one_study_to_another(demo):
    second_study(demo)
    cid = import_one(demo)
    demo_ids = {f"{LEGACY_STUDY}-000{n}" for n in (1, 2, 3)}

    # the Data Manager of the Demo Study only: none of CARD02's cases anywhere
    anna = client(demo, SS)
    assert {c["id"] for c in anna.get("/api/cases").json()["cases"]} == demo_ids
    assert all(t["case_id"] != cid for t in anna.get("/api/tasks").json()["tasks"])
    assert anna.get(f"/api/cases/{cid}").status_code == 404
    assert anna.get(f"/api/cases/{cid}/documents").status_code == 404
    assert anna.get(f"/api/cases/{cid}/events").status_code == 404

    # the site user is in both: each study shows its own cases, a link opens the case's
    site = client(demo, SITE)
    site_101 = {f"{LEGACY_STUDY}-0001", f"{LEGACY_STUDY}-0003"}
    assert {c["id"] for c in site.get("/api/cases").json()["cases"]} == site_101
    assert site.get(f"/api/cases/{cid}").status_code == 200  # a notice's link: its study
    assert site.get("/api/session").json()["study"] == NEW
    assert {c["id"] for c in site.get("/api/cases").json()["cases"]} == {cid}

    # each study's store holds its own cases only, and the import report stays with it
    demo_store = FileCaseStore(demo, study=LEGACY_STUDY)
    assert cid not in demo_store.list_cases()
    with pytest.raises(CaseNotFound):
        demo_store.state(cid)
    dm = client(demo, ADMIN)
    dm.post(f"/api/studies/{NEW}/open")
    assert dm.get("/api/import").json()["reports"] == ["card02.csv"]
    assert "card02.csv" not in client(demo, DM).get("/api/import").json()["reports"]


def test_the_runner_runs_every_study_on_its_own_queue(demo):
    second_study(demo)
    queue = demo.inbox / NEW
    queue.mkdir(parents=True)
    (queue / "card02.csv").write_text(subject_in_the_edc(demo))
    StudyRunners(demo).run_once()  # picks up CARD02 from the register
    assert FileCaseStore(demo, study=NEW).list_cases() == [f"{NEW}-0001"]
    assert (demo.processed / NEW / "card02.csv").exists() and not list(queue.glob("*.csv"))
    # its notices went to its own members only (the new case asks site 101 for documents)
    notes = [json.loads(p.read_text()) for p in demo.outbox.glob("*.json")]
    mine = [n for n in notes if n["case_id"] == f"{NEW}-0001"]
    assert mine and all(n["study"] == NEW for n in mine)
    lines = [json.loads(x) for x in (demo.outbox / "delivery.jsonl").read_text().splitlines()]
    ids = {n["id"] for n in mine}
    assert {u for x in lines if x["id"] in ids for u in x["to"]} <= {DM, SITE, DBP, ADMIN}


def test_every_study_change_is_an_audited_entry_in_a_verified_log(demo):
    second_study(demo)
    dbp, admin = client(demo, DBP), client(demo, ADMIN)
    dbp.patch(f"/api/studies/{NEW}", json={"status": "active"})
    r = admin.patch(f"/api/people/{DM}/studies/{NEW}", json={"role": "cec_coordinator"})
    assert r.status_code == 200, r.text
    dbp.delete(f"/api/studies/{NEW}/members/{SITE}")
    setup = dbp.get(f"/api/studies/{NEW}/setup").json()
    log = [(e["who"], e["what"]) for e in reversed(setup["log"])]
    assert log == [
        ("Database Programmer", "Created the study, settings copied from DEMO01"),
        ("Database Programmer", "Added Database Programmer as Database Programmer"),
        ("Database Programmer", "Added Data Manager as Safety Specialist"),
        ("Database Programmer", "Added Site user 101 as Site user (site 101)"),
        ("Database Programmer", "Added Admin as Data manager"),
        ("Database Programmer", "Changed status from Being set up to Active"),
        ("Admin", "Changed Data Manager from Safety Specialist to CEC Coordinator"),
        ("Database Programmer", "Removed Site user 101 (was Site user (site 101))"),
    ]
    # the study keeps a Database Programmer, and a site user needs one of the study's sites
    last = admin.patch(f"/api/people/{DBP}/studies/{NEW}", json={"role": "site", "site": "101"})
    assert last.status_code == 409 and "at least one" in last.json()["detail"]
    nowhere = dbp.post(f"/api/studies/{NEW}/members", json={"user": SS, "role": "site",
                                                            "site": "999"})  # fmt: skip
    assert nowhere.status_code == 409 and "no site 999" in nowhere.json()["detail"]

    assert all(r.ok for r in verify_all(demo))
    register = demo.root / "studies" / "studies.jsonl"
    lines = register.read_text().splitlines()
    entry = json.loads(lines[-1])
    entry["data"]["was"]["role"] = "study_admin"  # someone edits history
    lines[-1] = json.dumps(entry, separators=(",", ":"), sort_keys=True)
    register.write_text("\n".join(lines) + "\n")
    assert any(r.log == register and not r.ok for r in verify_all(demo))


def test_the_admin_manages_people_and_their_roles_and_no_one_else_does(demo):
    """P-74: the Admin changes a person's name and e-mail and their role in any study, even
    one the Admin is not a member of; the Database Programmer gives and takes access."""
    second_study(demo)
    dbp = client(demo, DBP)
    assert dbp.delete(f"/api/studies/{NEW}/members/{ADMIN}").status_code == 200
    admin = client(demo, ADMIN)  # now a member of the Demo Study only
    people = {p["id"]: p for p in admin.get("/api/people").json()["people"]}
    assert [x["study"] for x in people[DM]["studies"]] == [LEGACY_STUDY, NEW]
    assert admin.get("/api/session").json()["admin"] is True

    for who in (DBP, DM, SS, SITE):
        c = client(demo, who)
        assert c.get("/api/people").status_code == 403, who
        assert c.patch(f"/api/people/{SS}", json={"name": "X"}).status_code == 409, who
        r = c.patch(f"/api/people/{DM}/studies/{NEW}", json={"role": "data_manager"})
        assert r.status_code == 409 and "Admin" in r.json()["detail"], who

    r = admin.patch(
        f"/api/people/{SS}",
        json={"name": "  Anna  Safety ", "email": "anna.safety@techobserver.com"},
    )
    assert r.status_code == 200, r.text
    assert {p["id"]: p for p in r.json()["people"]}[SS]["name"] == "Anna Safety"
    for bad, words in (({"email": "not-an-address"}, "e-mail"), ({"name": " "}, "name"),
                       ({"name": "Anna Safety"}, "Nothing has changed")):  # fmt: skip
        r = admin.patch(f"/api/people/{SS}", json=bad)
        assert r.status_code == 409 and words in r.json()["detail"], bad
    assert admin.patch("/api/people/nobody", json={"name": "X"}).status_code == 409

    # the new name and e-mail are what sign-in, the study and notices use
    shown = {p["id"]: p for p in admin.get("/api/session/people").json()["people"]}
    assert shown[SS]["name"] == "Anna Safety"
    assert {u["id"]: u for u in directory(demo.config, LEGACY_STUDY, demo)}[SS]["email"] == (
        "anna.safety@techobserver.com")  # fmt: skip
    r = admin.patch(f"/api/people/{DM}/studies/{NEW}", json={"role": "cec_coordinator"})
    assert r.status_code == 200, r.text
    assert StudyStore(demo).members(NEW)[DM].role == "cec_coordinator"
    log = admin.get("/api/people").json()["log"]
    assert [(e["who"], e["what"]) for e in log] == [
        ("Admin", "Changed Data Manager from Safety Specialist to CEC Coordinator"),
        (
            "Admin",
            "Changed Anna Safety's name from Safety Specialist to Anna Safety; "
            "e-mail from safety.specialist@techobserver.com to anna.safety@techobserver.com",
        ),
    ]
    # the users.yaml file is never written; the register verifies
    assert "Anna Safety" not in (demo.config / "users.yaml").read_text()
    assert all(r.ok for r in verify_all(demo))


def test_a_demo_reset_removes_the_studies_created_in_the_app(demo):
    second_study(demo)
    assert demo.study_config(NEW).exists()
    runners = StudyRunners(demo)  # a runner going on through the reset
    runners.refresh()
    assert set(runners.runners) == {LEGACY_STUDY, NEW}
    reset(demo, only=DEMO_AES)
    runners.refresh()
    assert set(runners.runners) == {LEGACY_STUDY}
    assert not demo.study_config(NEW).exists() and demo.study_config(LEGACY_STUDY).exists()
    assert list(StudyStore(demo).studies()) == [LEGACY_STUDY]
    with pytest.raises(StudyRefused):
        StudyStore(demo).study(NEW)


def test_a_separate_demo_folder_never_takes_the_studies_created_in_the_repository(
    demo, tmp_path, monkeypatch
):
    """A study created in the repository's own demo writes its settings into data/config/;
    a separate demo folder (P-57) follows the committed config only, without that study."""
    import tools.reset_demo as reset_demo

    second_study(demo)  # the "repository": its config/ now holds the created study
    monkeypatch.setattr(reset_demo, "CONFIG", demo.config)
    target = tmp_path / "separate" / "config"
    reset_demo.sync_config(target)
    assert (target / LEGACY_STUDY / "study.yaml").exists()
    assert not (target / NEW).exists()
