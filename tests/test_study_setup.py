"""Study setup (P-69): the EDC settings (synthetic adapter, field mapping, connection
names, schedule, webhook), the go-live check, and the configuration API with its audit
trail. Offline: TestClient, the mock EDC, AI off, no Teams."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from adjud.edc_pull import EdcRefused, pull
from adjud.intake import IntakePipeline
from adjud.integrity import verify_all
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.store import FileCaseStore
from adjud.study_config import ConfigStore, EdcIntegration
from adjud.study_setup import blocking, check
from tests.conftest import FakeClock
from tests.test_ae_forms import publish_generic
from tests.test_api import client
from tests.test_studies import NEW, demo, second_study  # noqa: F401 - fixture

DBP = "dbp.omar"
ADMIN = "admin.lena"
SECOND_DBP = "dbp.tomas"  # approves the first one's version (CFG-02, P-75)


def publish(paths: DataPaths, study: str = "DEMO01", reason: str = "test", **sections) -> int:
    store = ConfigStore(paths, study)
    for section, body in sections.items():
        store.save_section(DBP, section, body)
    return store.publish(DBP, reason, [], approver=ADMIN).version


def pipe(paths: DataPaths, study: str = "DEMO01", clock=None) -> IntakePipeline:
    kw = {"clock": clock} if clock else {}
    return IntakePipeline(paths.root, paths.config, paths.edc_mock, study, **kw)


def cases(paths: DataPaths, study: str) -> list[str]:
    return sorted(FileCaseStore(paths, study=study).list_cases())


# -- the EDC ---------------------------------------------------------------------------------


def test_a_new_study_pulls_its_own_synthetic_subjects_into_its_own_inbox(demo):  # noqa: F811
    second_study(demo)
    before = sorted(p.name for p in demo.processed.glob("*"))
    results = pull(pipe(demo, NEW), "dbp.omar")
    assert [r.status for r in results] == ["ACCEPTED"]
    new = cases(demo, NEW)
    assert new and all(c.startswith(f"{NEW}-") for c in new)
    assert len(new) == len(cases(demo, "DEMO01"))  # the same synthetic AEs, its own code
    assert list((demo.processed / NEW).glob("edc_pull_*.csv"))  # its own queue
    assert sorted(p.name for p in demo.processed.glob("*")) == [*before, NEW]
    ae = (demo.edc_mock / "ae.csv").read_text()
    assert f"{NEW},101,{NEW}-101-0001,AE-001" in ae
    pull(pipe(demo, NEW), "dbp.omar")  # again: the subjects are not copied twice
    assert (demo.edc_mock / "ae.csv").read_text() == ae


def test_a_process_that_built_its_pipeline_earlier_sees_the_new_subjects(demo):  # noqa: F811
    """The runner and the web app each keep a pipeline: a pull in one that gives a new
    study its synthetic subjects must not leave the other rejecting them."""
    second_study(demo)
    web, runner = pipe(demo, NEW), pipe(demo, NEW)  # both built before any subject exists
    assert runner.edc.subject(f"{NEW}-101-0001") is None
    pull(web, "dbp.omar")
    assert runner.edc.subject(f"{NEW}-101-0001") is not None
    created = len(cases(demo, NEW))
    results = pull(runner, "dbp.omar")  # the other process: no UNKNOWN_SUBJECT
    assert [r.status for r in results] == ["ACCEPTED"] and len(cases(demo, NEW)) == created


def test_the_field_mapping_renames_the_edcs_fields_to_the_ae_forms(demo):  # noqa: F811
    publish_generic(demo)
    mock = demo.edc_mock / "ae.csv"
    mock.write_text(mock.read_text().replace(",ae_term,", ",EVENT_TERM,", 1))
    [r] = pull(pipe(demo), DBP)
    assert r.status != "ACCEPTED"  # the EDC's own name: the import cannot read the term

    publish(demo, edc={"field_map": {"EVENT_TERM": "AETERM"}})
    [r] = pull(pipe(demo), DBP)
    assert r.status == "ACCEPTED", r


def test_the_connection_is_named_never_shown_and_file_only_never_pulls(demo):  # noqa: F811
    publish(demo, edc={"system": "file_only"})
    with pytest.raises(EdcRefused, match="arrive by file upload"):
        pull(pipe(demo), DBP)
    publish(demo, edc={"system": "medidata_rave", "url_env": "RAVE_URL",
                       "user_env": "RAVE_USER", "secret_env": "RAVE_SECRET"})  # fmt: skip
    with pytest.raises(EdcRefused, match="set RAVE_URL, RAVE_USER, RAVE_SECRET in the env"):
        pull(pipe(demo), DBP, env={})
    env = {"RAVE_URL": "https://rave.invalid", "RAVE_USER": "u", "RAVE_SECRET": "s3cret"}
    assert pull(pipe(demo), DBP, env=env)  # the stub: the synthetic EDC answers
    log = (demo.root / "studies" / "DEMO01" / "config.jsonl").read_text()
    assert "RAVE_SECRET" in log and "s3cret" not in log
    with pytest.raises(ValueError, match="not an environment variable name"):
        EdcIntegration(system="other_api", secret_env="my secret")


def test_the_runner_pulls_every_n_minutes_or_once_a_day(demo):  # noqa: F811
    clock = FakeClock(datetime(2026, 12, 17, 5, 0, tzinfo=UTC))
    runner = Runner(demo, clock=clock)
    assert not runner.scheduled_pull(0)  # nothing published: only on demand, as before

    publish(demo, edc={"frequency": "minutes", "every_minutes": 30})
    assert runner.scheduled_pull(0)  # at once
    assert not runner.scheduled_pull(29 * 60)
    assert runner.scheduled_pull(30 * 60)

    publish(demo, edc={"frequency": "daily", "daily_at": "06:00"})
    assert not runner.scheduled_pull(10**6)  # 05:00 UTC: not yet
    clock.now = datetime(2026, 12, 17, 6, 0, tzinfo=UTC)
    assert runner.scheduled_pull(10**6)
    assert not runner.scheduled_pull(10**6 + 3600)  # once that day
    clock.now = datetime(2026, 12, 18, 6, 30, tzinfo=UTC)
    assert runner.scheduled_pull(10**6 + 90000)
    pulls = [p for p in demo.processed.glob("edc_pull_*.csv")]
    assert len(pulls) == 4


def test_the_webhook_pulls_with_the_token_from_the_environment(demo, monkeypatch):  # noqa: F811
    c = client(demo)
    url = "/api/edc/DEMO01/webhook"
    assert c.post(url, headers={"X-Webhook-Token": "x"}).status_code == 503
    monkeypatch.setenv("ADJUD_EDC_WEBHOOK_TOKEN", "test-token-not-real")
    assert c.post(url, headers={"X-Webhook-Token": "wrong"}).status_code == 401
    assert c.post(url).status_code == 401
    r = c.post(url, headers={"X-Webhook-Token": "test-token-not-real"})
    assert r.status_code == 409 and "webhook" in r.json()["detail"]
    publish(demo, edc={"frequency": "webhook"})
    r = c.post(url, headers={"X-Webhook-Token": "test-token-not-real"})
    assert r.status_code == 200 and r.json()["files"] == 1
    token = {"X-Webhook-Token": "test-token-not-real"}
    assert c.post("/api/edc/NOPE/webhook", headers=token).status_code == 404


# -- the go-live check ------------------------------------------------------------------------


def test_the_go_live_check_names_what_blocks_and_what_only_warns(demo):  # noqa: F811
    cfg, _ = ConfigStore(demo, "DEMO01").draft()
    texts = {f.text: f.blocking for f in check(demo, "DEMO01", cfg, env={})}
    assert texts == {
        "Publish an AE form: every case's fields come from it.": True,
        "AI is off: every AI step is done by hand.": False,
    }
    cfg.assignment.strategy = "by_site"
    uk = {"name": "UK", "sites": ["101"], "adjudicators": ["adj.okafor", "dm.dana"]}
    cfg.assignment.pools = [uk]
    cfg = type(cfg).model_validate(cfg.model_dump())
    findings = check(demo, "DEMO01", cfg, env={})
    assert "Pool UK: dm.dana is not an adjudicator in this study." in blocking(findings)
    assert any(f.text.startswith("Site 102 is in no pool") and not f.blocking for f in findings)

    second_study(demo)  # CARD02: no adjudicator, no Chair, no AE form
    cfg, _ = ConfigStore(demo, NEW).draft()
    problems = blocking(check(demo, NEW, cfg, env={}))
    assert "The study has 0 adjudicator(s); each case needs 2. Add them under Studies." in problems
    assert any("no adjudicator in the study is the Chair" in p for p in problems)


# -- the API ---------------------------------------------------------------------------------


def test_only_the_database_programmer_opens_the_setup_and_a_second_one_approves(
    demo,  # noqa: F811
):
    """P-75: Study configuration is the Database Programmer's only, reading it included:
    every other role, the Data Manager and the Admin among them, is refused by the API."""
    for who in ("site101.coord", "dm.dana", "ss.anna", "cec.sofia", "adj.okafor", ADMIN):
        c = client(demo, who)
        assert c.get("/api/study-config").status_code == 403, who
        assert c.get("/api/study-config/audit").status_code == 403, who
        put = c.put("/api/study-config/assignment", json={"body": {"strategy": "round_robin"}})
        assert put.status_code == 403, who
        assert c.post("/api/study-config/submit", json={"reason": "x"}).status_code == 403
        assert c.post("/api/study-config/approve", json={}).status_code == 403, who

    dbp = client(demo, DBP)
    bad = dbp.put("/api/study-config/ai", json={"body": {"enabled": True,
                                                        "study_calls_per_month": -1}})  # fmt: skip
    assert bad.status_code == 409 and "0 or more" in bad.json()["detail"]
    ok = dbp.put("/api/study-config/assignment", json={"body": {"strategy": "round_robin"}})
    assert ok.status_code == 200 and ok.json()["draft_changed"]
    blocked = dbp.post("/api/study-config/submit", json={"reason": "Automatic assignment"})
    assert blocked.status_code == 409 and "Publish an AE form" in blocked.json()["detail"]

    publish_generic(demo)
    assert dbp.post("/api/study-config/submit", json={"reason": " "}).status_code == 409
    sent = dbp.post("/api/study-config/submit", json={"reason": "Automatic assignment"})
    assert sent.status_code == 200 and sent.json()["in_force"] is None
    assert sent.json()["pending"]["mine"] and sent.json()["approvers"] == 2
    assert dbp.post("/api/study-config/approve", json={}).status_code == 409  # not their own
    second = client(demo, SECOND_DBP)
    seen = second.get("/api/study-config").json()
    assert seen["pending"]["mine"] is False and (seen["may_edit"], seen["may_approve"]) == (
        True, True)  # fmt: skip
    done = second.post("/api/study-config/approve", json={})
    assert done.status_code == 200 and done.json()["in_force"]["version"] == 1
    assert "Version 1 approved: in force now." in done.json()["message"]
    [v1] = done.json()["versions"]
    assert (v1["by"], v1["approved_by"], v1["in_force"]) == (
        "Database Programmer", "Database Programmer 2", True)  # fmt: skip

    trail = dbp.get("/api/study-config/audit").json()["entries"]
    by, ok = "Database Programmer", "Database Programmer 2"
    assert [(e["what"], e["by"]) for e in trail] == [
        ("Version approved", ok),
        ("Version submitted for approval", by),
        ("Draft saved", by),
    ]
    assert {"setting": "assignment.strategy", "old": "manual", "new": "round_robin"} in (
        trail[0]["changes"])  # fmt: skip
    assert trail[0]["reason"] == "Automatic assignment"
    assert all(rep.ok for rep in verify_all(demo))


def test_the_database_programmer_moves_a_case_to_another_version(demo):  # noqa: F811
    publish(demo, assignment={"strategy": "round_robin"})  # after the import: cases pin none
    dbp = client(demo, DBP)
    listed = dbp.get("/api/study-config/cases").json()["cases"]
    assert listed and {c["version"] for c in listed} == {None}
    cid = listed[0]["case_id"]
    no_reason = dbp.post("/api/study-config/migrate", json={"case_id": cid, "to": 1,
                                                           "reason": ""})  # fmt: skip
    assert no_reason.status_code == 409
    r = dbp.post("/api/study-config/migrate", json={"case_id": cid, "to": 1,
                                                   "reason": "Sponsor approved"})  # fmt: skip
    assert r.status_code == 200, r.text
    assert next(c for c in r.json()["cases"] if c["case_id"] == cid)["version"] == 1
    gone = {"case_id": "DEMO01-9999", "to": 1, "reason": "x"}
    assert dbp.post("/api/study-config/migrate", json=gone).status_code == 404
    assert client(demo, "dm.dana").get("/api/study-config/cases").status_code == 403


# -- from scratch, as the Database Programmer -------------------------------------------------


def test_a_database_programmer_builds_a_study_from_scratch_and_a_case_follows_it(demo, clock):  # noqa: F811
    """Done-when of P-69: a new synthetic study created, staffed, given forms and a
    configuration in the app, then a case through it as configured."""
    from adjud.documents import upload
    from adjud.flow3 import current_round
    from adjud.workflow import State
    from tests.test_flow3 import SS, pdf, to_qc_review

    dbp = client(demo, DBP)
    details = {"name": "Renal Events Study", "protocol_number": "RE-2027-04",
               "sponsor": "Synthetic Renal plc", "settings_from": "DEMO01"}  # fmt: skip
    assert dbp.post("/api/studies", json={"id": "RENAL04", **details}).status_code == 200
    for m in ({"user": "dm.dana", "role": "data_manager"},
              {"user": SS, "role": "safety_specialist"},
              {"user": "site101.coord", "role": "site", "site": "101"},
              {"user": "adj.okafor", "role": "adjudicator", "chair": True},
              {"user": "adj.lindqvist", "role": "adjudicator"},
              {"user": "adj.reyes", "role": "adjudicator"},
              {"user": SECOND_DBP, "role": "database_programmer"}):  # CFG-02  # fmt: skip
        assert dbp.post("/api/studies/RENAL04/members", json=m).status_code == 200
    assert dbp.post("/api/studies/RENAL04/open").status_code == 200
    for form_id, template in (("ae", "ae_generic"), ("adjudication", "adjudication_generic")):
        r = dbp.post("/api/forms", json={"form_id": form_id, "template": template})
        assert r.status_code == 200, r.text
        r = dbp.post(f"/api/forms/{form_id}/publish", json={"reason": "From the library"})
        assert r.status_code == 200, r.text

    sections = {
        "qualification": {"match": "all", "rules": [
            {"id": "Q1", "description": "Serious", "field": "serious", "equals": "Y"},
            {"id": "Q2", "description": "Site 101", "field": "site_id", "equals": "101"}]},
        "flow": {"steps": [{"key": "safety_assessment"},
                           {"key": "adjudication_required", "on": False},
                           {"key": "adjudication", "form_id": "adjudication"},
                           {"key": "chair_signature", "on": False}]},
        "assignment": {"strategy": "least_loaded"},
        "ai": {"enabled": False},
        "edc": {"system": "synthetic", "frequency": "minutes", "every_minutes": 10},
    }  # fmt: skip
    for section, body in sections.items():
        r = dbp.put(f"/api/study-config/{section}", json={"body": body})
        assert r.status_code in (200, 409), r.text  # 409: already so ("Nothing has changed")
    setup = dbp.get("/api/study-config").json()
    assert setup["ready"], setup["check"]
    r = dbp.post("/api/study-config/submit", json={"reason": "Go live"})
    assert r.status_code == 200, r.text
    second = client(demo, SECOND_DBP)
    assert second.post("/api/studies/RENAL04/open").status_code == 200
    r = second.post("/api/study-config/approve", json={})
    assert r.status_code == 200, r.text

    runner = Runner(demo, "RENAL04", clock)
    assert runner.scheduled_pull(0)  # the configured schedule: the synthetic EDC, at once
    store = runner.pipeline.store
    ids = sorted(store.list_cases())
    assert ids == ["RENAL04-0001", "RENAL04-0002"]  # serious and at site 101 only
    cid = runner.pipeline.case_for("RENAL04|RENAL04-101-0001|AE-001")
    assert store.events(cid)[0]["data"]["config_version"] == 1
    files = [("summary.pdf", pdf("DISCHARGE SUMMARY\nChest pain.")),
             ("ecg.pdf", pdf("ECG REPORT\nST elevation."))]  # fmt: skip
    upload(store, cid, files, "site101.coord")
    text = to_qc_review(runner, store, cid)
    runner.flow2.sign_qc_pass(cid, SS, "demo", text, "Documents present")
    runner.run_case_steps()
    runner.run_case_steps()
    assert store.state(cid).state == State.ADJ_REVIEW  # assigned by the system
    rnd = current_round(store, cid)
    assert rnd.form["id"] == "adjudication" and len(rnd.holders) == 2


@pytest.mark.parametrize("reader", ["site101.coord", "adj.reyes"])
def test_a_site_or_adjudicator_never_reads_who_adjudicates(demo, reader):  # noqa: F811
    pool = {"name": "Larkfield", "sites": ["101"], "adjudicators": ["adj.okafor", "adj.lindqvist"]}
    publish(demo, assignment={"strategy": "by_site", "pools": [pool]})
    configs = ConfigStore(demo, "DEMO01")
    configs.save_section(DBP, "assignment", {"strategy": "manual"})  # a draft, unpublished
    client(demo, DBP).post("/api/study-config/migrate",
                           json={"case_id": "DEMO01-0001", "to": 1, "reason": "Pilot"})  # fmt: skip
    c = client(demo, reader)  # P-75: no Study configuration at all, so nothing to read
    body, audit = c.get("/api/study-config"), c.get("/api/study-config/audit")
    assert (body.status_code, audit.status_code) == (403, 403)
    text = body.text + audit.text
    assert "okafor" not in text and "lindqvist" not in text and "DEMO01-0001" not in text
    dbp = client(demo, DBP).get("/api/study-config").json()  # the Database Programmer's
    assert dbp["draft"]["assignment"]["strategy"] == "manual"  # their draft
    assert dbp["in_force"]["config"]["assignment"]["pools"][0]["adjudicators"] == [
        "adj.okafor", "adj.lindqvist"]  # fmt: skip
