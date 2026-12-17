"""Study setup (P-69): the EDC settings (synthetic adapter, field mapping, connection
names, schedule, webhook), the go-live check, and the configuration API with its audit
trail. Offline: TestClient, the mock EDC, AI off, no Slack."""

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


def publish(paths: DataPaths, study: str = "DEMO01", reason: str = "test", **sections) -> int:
    store = ConfigStore(paths, study)
    for section, body in sections.items():
        store.save_section(DBP, section, body)
    return store.publish(DBP, reason, []).version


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


def test_every_member_reads_the_setup_only_the_set_up_roles_change_it(demo):  # noqa: F811
    site = client(demo, "site101.coord")
    body = site.get("/api/study-config").json()
    assert body["may_edit"] is False and body["in_force"] is None
    assert body["draft"]["assignment"]["strategy"] == "manual"
    put = site.put("/api/study-config/assignment", json={"body": {"strategy": "round_robin"}})
    assert put.status_code == 403
    assert site.post("/api/study-config/publish", json={"reason": "x"}).status_code == 403

    dbp = client(demo, DBP)
    bad = dbp.put("/api/study-config/ai", json={"body": {"enabled": True,
                                                        "study_calls_per_month": -1}})  # fmt: skip
    assert bad.status_code == 409 and "0 or more" in bad.json()["detail"]
    ok = dbp.put("/api/study-config/assignment", json={"body": {"strategy": "round_robin"}})
    assert ok.status_code == 200 and ok.json()["draft_changed"]
    blocked = dbp.post("/api/study-config/publish", json={"reason": "Automatic assignment"})
    assert blocked.status_code == 409 and "Publish an AE form" in blocked.json()["detail"]

    publish_generic(demo)
    assert dbp.post("/api/study-config/publish", json={"reason": " "}).status_code == 409
    done = dbp.post("/api/study-config/publish", json={"reason": "Automatic assignment"})
    assert done.status_code == 200 and done.json()["in_force"]["version"] == 1
    assert "Version 1 is in force" in done.json()["message"]

    trail = site.get("/api/study-config/audit").json()["entries"]
    by = "Database Programmer"
    assert [(e["what"], e["by"]) for e in trail] == [("Version published", by), ("Draft saved", by)]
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
