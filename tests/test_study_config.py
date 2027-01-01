"""Each study's configuration (P-69, docs/study-configuration.md): its defaults from the
configuration folder, a draft saved section by section, published versions that never
change, and an audit trail of every change with who, when and old -> new. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from adjud.integrity import verify_all
from adjud.paths import DataPaths
from adjud.rules import evaluate
from adjud.study_config import ConfigRefused, ConfigStore, StudyConfig, defaults, pinned_version
from tests.committed_config import ROOT
from tests.conftest import FakeClock

DBP = "dbp.omar"
ADMIN = "admin.lena"


@pytest.fixture
def cfg_store(tmp_path, clock) -> ConfigStore:
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")  # read only here
    return ConfigStore(DataPaths(data), "DEMO01", clock=clock)


def test_the_defaults_are_the_study_folder_as_it_runs_today(cfg_store):
    cfg = defaults(cfg_store.paths.config, "DEMO01")
    q = cfg.qualification
    assert [r["id"] for r in q.rules] == ["R1", "R2", "R3"] and q.match == "all"
    record = {"serious": "Y", "pt_code": "90000101", "onset_date": "2026-03-14",
              "first_dose_date": "2026-01-01", "outcome": "RECOVERED"}  # fmt: skip
    # the same rule set as eligibility_rules.yaml, evaluated by the same code
    assert evaluate(q.rule_set("DEMO01", None), record)["eligible"]
    assert not evaluate(q.rule_set("DEMO01", None), {**record, "serious": "N"})["eligible"]
    assert cfg.assignment.strategy == "manual" and cfg.assignment.manual_roles == ["data_manager"]
    assert cfg.ai.enabled is False  # study.yaml: mode off
    assert [s.on for s in cfg.flow.steps] == [True, False, True, True]  # as today
    assert cfg_store.published() is None and cfg_store.current() == cfg


def test_each_saved_change_is_audited_with_old_and_new(cfg_store):
    cfg_store.save_section(DBP, "ai", {"enabled": True, "study_calls_per_month": 100})
    cfg_store.save_section(DBP, "ai", {"enabled": True, "study_calls_per_month": 50,
                                       "user_calls_per_month": 0})  # fmt: skip
    first, second = cfg_store.entries()
    assert (first["type"], first["actor"], first["data"]["section"]) == (
        "config.draft_saved",
        DBP,
        "ai",
    )
    assert {c["setting"]: (c["old"], c["new"]) for c in first["data"]["changes"]} == {
        "ai.enabled": (False, True), "ai.study_calls_per_month": (None, 100)}  # fmt: skip
    assert {c["setting"]: (c["old"], c["new"]) for c in second["data"]["changes"]} == {
        "ai.study_calls_per_month": (100, 50), "ai.user_calls_per_month": (None, 0)}  # fmt: skip
    assert first["at"] < second["at"]
    draft, changed = cfg_store.draft()
    assert changed and draft.ai.study_calls_per_month == 50
    assert cfg_store.published() is None  # a draft changes nothing in force


@pytest.mark.parametrize(("section", "body", "words"), [
    ("ai", {"enabled": True, "user_calls_per_month": -1}, "0 or more"),
    ("assignment", {"strategy": "manual", "adjudicators_per_case": 3}, "2 adjudicators"),
    ("assignment", {"strategy": "by_rule", "pool_rules": [
        {"field": "pt_code", "equals": "1", "pool": "Cardiology"}]}, "does not exist"),
    ("edc", {"system": "medidata_rave", "secret_env": "my secret"}, "environment variable"),
    ("edc", {"frequency": "daily", "daily_at": "25:00"}, "HH:MM"),
    ("flow", {"steps": [{"key": "safety_assessment", "on": False},
                        {"key": "adjudication_required"}, {"key": "adjudication"},
                        {"key": "chair_signature"}]}, "cannot be switched off"),
    ("qualification", {"rules": [{"id": "R1", "field": "serious"}]}, "exactly one operator"),
    ("ai", {"enabled": True, "price": 3}, "Extra inputs"),
])  # fmt: skip
def test_an_invalid_section_is_refused_and_nothing_is_written(cfg_store, section, body, words):
    with pytest.raises(ConfigRefused, match=words):
        cfg_store.save_section(DBP, section, body)
    assert cfg_store.entries() == []


def test_published_versions_never_change_and_say_what_changed(cfg_store):
    with pytest.raises(ConfigRefused, match="reason"):
        cfg_store.publish(DBP, " ", [], approver=ADMIN)
    with pytest.raises(ConfigRefused, match="Fix these first"):
        cfg_store.publish(DBP, "first", ["The adjudication form is not published."],
                          approver=ADMIN)  # fmt: skip
    v1 = cfg_store.publish(DBP, "Configured in the app", [], approver=ADMIN)  # the folder's
    assert v1.version == 1 and cfg_store.current() == v1.config
    assert (v1.by, v1.approved_by) == (DBP, ADMIN)
    with pytest.raises(ConfigRefused, match="nothing to submit"):
        cfg_store.publish(DBP, "again", [], approver=ADMIN)
    cfg_store.save_section(DBP, "edc", {"frequency": "minutes", "every_minutes": 15})
    v2 = cfg_store.publish(DBP, "Pull every 15 minutes", [], approver=ADMIN)
    assert v2.version == 2 and cfg_store.published(1).config.edc.frequency == "manual"
    entry = cfg_store.entries()[-1]
    assert entry["type"] == "config.published" and entry["reason"] == "Pull every 15 minutes"
    assert {c["setting"] for c in entry["data"]["changes"]} == {"edc.frequency",
                                                                "edc.every_minutes"}  # fmt: skip
    assert all(r.ok for r in verify_all(cfg_store.paths))


def test_a_second_person_approves_what_one_submits(cfg_store):
    """CFG-02 (P-70): a version is in force only once someone other than its author approves
    it; until then new cases keep the version before."""
    cfg_store.save_section(DBP, "edc", {"frequency": "minutes", "every_minutes": 15})
    waiting = cfg_store.submit(DBP, "Pull every 15 minutes", [])
    assert cfg_store.pending() == waiting and cfg_store.published() is None
    assert [c["setting"] for c in waiting.changes] == ["edc.every_minutes", "edc.frequency"]
    with pytest.raises(ConfigRefused, match="already waiting"):
        cfg_store.submit(DBP, "again", [])
    with pytest.raises(ConfigRefused, match="second person"):
        cfg_store.approve(DBP, [])
    with pytest.raises(ConfigRefused, match="Fix these first"):
        cfg_store.approve(ADMIN, ["The adjudication form is not published."])
    v1 = cfg_store.approve(ADMIN, [])
    assert v1.version == 1 and cfg_store.published() == v1 and cfg_store.pending() is None
    data = cfg_store.entries()[-1]["data"]
    assert (data["submitted_by"], data["approved_by"], data["submission"]) == (DBP, ADMIN, 1)
    assert "effective_from" not in data  # in force at once
    with pytest.raises(ConfigRefused, match="No version is waiting"):
        cfg_store.approve(ADMIN, [])
    assert all(r.ok for r in verify_all(cfg_store.paths))


def test_a_submission_can_be_rejected_or_withdrawn_and_the_draft_stays(cfg_store):
    cfg_store.save_section(DBP, "edc", {"frequency": "minutes", "every_minutes": 15})
    cfg_store.submit(DBP, "Pull every 15 minutes", [])
    with pytest.raises(ConfigRefused, match="Withdraw your own"):
        cfg_store.reject(DBP, "no")
    with pytest.raises(ConfigRefused, match="why"):
        cfg_store.reject(ADMIN, " ")
    cfg_store.reject(ADMIN, "Daily is enough for this study")
    assert cfg_store.pending() is None and cfg_store.draft()[1]  # still the author's to change
    cfg_store.submit(DBP, "Pull every 15 minutes", [])
    with pytest.raises(ConfigRefused, match="Only the person who submitted"):
        cfg_store.withdraw(ADMIN)
    cfg_store.withdraw(DBP)
    assert cfg_store.pending() is None and cfg_store.versions() == []
    types = [e["type"] for e in cfg_store.entries()]
    assert types == ["config.draft_saved", "config.submitted", "config.rejected",
                     "config.submitted", "config.withdrawn"]  # fmt: skip


def test_an_approved_version_waits_for_its_effective_date(tmp_path):
    clock = FakeClock()
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    store = ConfigStore(DataPaths(data), "DEMO01", clock=clock)
    v1 = store.publish(DBP, "Configured in the app", [], approver=ADMIN)
    store.save_section(DBP, "edc", {"frequency": "minutes", "every_minutes": 15})
    store.submit(DBP, "Pull every 15 minutes", [])
    with pytest.raises(ConfigRefused, match="past"):
        store.approve(ADMIN, [], "2026-11-01T00:00:00Z")
    with pytest.raises(ConfigRefused, match="date and time"):
        store.approve(ADMIN, [], "next week")
    v2 = store.approve(ADMIN, [], "2026-11-06T09:00:00Z")
    assert v2.deferred and v2.effective_from == "2026-11-06T09:00:00Z"
    assert store.published() == v1 and store.latest() == v2  # new cases: still version 1
    assert not store.draft()[1]  # the draft is the newest version: nothing left to submit
    clock.now = datetime(2026, 11, 6, 9, 0, 0, tzinfo=UTC)
    assert store.published() == v2 and store.current() == v2.config


def test_a_changed_version_file_is_detected(cfg_store):
    cfg_store.publish(DBP, "first", [], approver=ADMIN)
    file = cfg_store.root / "config" / "v1.json"
    body = json.loads(file.read_text())
    body["ai"]["enabled"] = True
    file.write_text(json.dumps(body))
    [report] = [r for r in verify_all(cfg_store.paths) if r.log.name == "config.jsonl"]
    assert not report.ok and "changed" in report.problems[0]


def test_a_case_runs_on_the_version_it_pinned_until_migrated():
    created = {"type": "case.created", "data": {"config_version": 1}}
    assert pinned_version([created]) == 1
    assert pinned_version([{"type": "case.created", "data": {}}]) is None
    moved = {"type": "flow.migrated", "data": {"from": 1, "to": 3}}
    assert pinned_version([created, {"type": "x", "data": {}}, moved]) == 3


def test_the_whole_configuration_round_trips():
    cfg = StudyConfig.model_validate(
        {
            "assignment": {
                "strategy": "by_site",
                "site_countries": {"101": "UK"},
                "pools": [{"name": "UK", "countries": ["UK"], "adjudicators": ["adj.okafor"]}],
            }
        }
    )
    assert StudyConfig.model_validate_json(cfg.model_dump_json()) == cfg


def test_the_default_ai_switch_follows_the_mode_the_server_runs(monkeypatch):
    """A demo run with recorded or live AI keeps it when a first version is published."""
    monkeypatch.delenv("ADJUD_AI_MODE", raising=False)
    assert defaults(ROOT / "data" / "config", "DEMO01").ai.enabled is False  # study.yaml: off
    monkeypatch.setenv("ADJUD_AI_MODE", "replay")
    assert defaults(ROOT / "data" / "config", "DEMO01").ai.enabled is True


def test_an_adjudication_required_rule_can_test_a_code_list_of_the_study():
    """The set-up screen offers the qualification's code lists to the "adjudication
    required?" rules, and flow3 evaluates them with those lists, so saving one works (QA F-007)."""
    cfg = StudyConfig.model_validate({
        "qualification": {"lists": {"fatal_pts": ["90000101"]},
                          "rules": [{"id": "q", "field": "serious", "equals": "Y"}]},
        "flow": {"required_rules": [{"id": "r", "field": "pt_code", "in_list": "fatal_pts"}]},
    })  # fmt: skip
    assert cfg.flow.required_rules[0]["in_list"] == "fatal_pts"
    with pytest.raises(ValueError, match="unknown list"):
        StudyConfig.model_validate(
            {"flow": {"required_rules": [{"id": "r", "field": "pt_code", "in_list": "nope"}]}}
        )


def test_a_list_rule_given_codes_instead_of_a_list_name_is_refused_not_a_crash():
    with pytest.raises(ValueError, match="name of a code list"):
        StudyConfig.model_validate(
            {"flow": {"required_rules": [{"id": "r", "field": "pt_code", "in_list": ["1", "2"]}]}}
        )
