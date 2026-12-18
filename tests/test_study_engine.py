"""The engine follows the study's published configuration (P-69): qualification rules on
intake, the version a case pins, and the check that a case has the study's AE form fields
whatever its source. Offline: no AI, no Slack."""

from __future__ import annotations

import csv
import io

import pytest

from adjud.intake import IntakePipeline
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.store import FileCaseStore
from adjud.study_config import ConfigStore
from tests.committed_config import copy_config
from tests.test_ae_forms import publish_generic
from tests.test_ui import ROOT
from tools.reset_demo import DEMO_AES, reset

DBP = "dbp.omar"
KIT_FILE = ROOT / "data/flow1-testkit/inbox_scenarios/01_initial.csv"


@pytest.fixture
def waiting(tmp_path, monkeypatch) -> DataPaths:
    """The short demo with its AE file waiting in the inbox, not imported yet, in a folder
    with its own copy of the config."""
    data = tmp_path / "data"
    copy_config(data / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    return paths


def publish(paths: DataPaths, reason: str = "Set up in the app", **sections) -> int:
    store = ConfigStore(paths, "DEMO01")
    for section, body in sections.items():
        store.save_section(DBP, section, body)
    return store.publish(DBP, reason, [], approver="admin.lena").version


def cases(paths: DataPaths) -> list:
    return FileCaseStore(paths, study="DEMO01").list_case_states()


def test_without_a_published_configuration_intake_is_as_before(waiting):
    Runner(waiting).run_once()
    assert len(cases(waiting)) == 3  # eligibility_rules.yaml: 3 of the 4 records
    for cs in cases(waiting):
        created = FileCaseStore(waiting).events(cs.case_id)[0]
        assert "config_version" not in created["data"]  # nothing pinned, no change


def test_the_published_qualification_rules_decide_which_records_become_cases(waiting):
    version = publish(waiting, qualification={"match": "all", "rules": [
        {"id": "Q1", "description": "Serious", "field": "serious", "equals": "Y"},
        {"id": "Q2", "description": "Site 101 only", "field": "site_id", "equals": "101"},
    ]})  # fmt: skip
    Runner(waiting).run_once()
    made = sorted(cs.ae_id for cs in cases(waiting))
    assert made == ["AE-001", "AE-006"]  # 4 in: AE-005 is site 102, AE-008 not serious
    store = FileCaseStore(waiting)
    for cs in cases(waiting):  # each case pins the version it was created under
        assert store.events(cs.case_id)[0]["data"]["config_version"] == version
    log = {r["key"].split("|")[2]: r for r in store.intake_log().records()}
    assert log["AE-005"]["outcome"] == "not_eligible"
    assert log["AE-005"]["rule_set"] == "DEMO01-QUAL" and log["AE-005"]["rule_version"] == 1
    assert log["AE-005"]["failed_rules"] == ["Q2"]


def kit_rows(*ae_ids: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(KIT_FILE.open(encoding="utf-8"))
    return list(reader.fieldnames or []), [r for r in reader if r["ae_id"] in ae_ids]


def write_csv(path, header: list[str], rows: list[dict[str, str]]) -> None:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=header, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def pipeline(paths: DataPaths) -> IntakePipeline:
    return IntakePipeline(paths.root, paths.config, paths.edc_mock, "DEMO01")


def flags_of(paths: DataPaths, case_id: str) -> list[dict]:
    return [e["data"] for e in FileCaseStore(paths).events(case_id)
            if e["type"] == "case.flagged" and e["data"]["flag"] == "source_fields"]  # fmt: skip


def test_a_case_from_any_source_is_checked_against_the_ae_form(waiting, tmp_path):
    Runner(waiting).run_once()
    publish_generic(waiting)  # the study's AE form: its fields name their source columns
    header, [row] = kit_rows("AE-002")
    pipe = pipeline(waiting)

    # a file without the investigator's relatedness column, with a column nobody knows
    odd = [c for c in header if c != "relatedness_investigator"] + ["aeacn"]
    write_csv(tmp_path / "odd.csv", odd, [{**row, "aeacn": "DOSE NOT CHANGED"}])
    [out] = pipe.import_file(tmp_path / "odd.csv").outcomes
    assert out["outcome"] == "created" and "source_fields" in out["flags"]
    [flag] = flags_of(waiting, out["case_id"])
    assert [m["column"] for m in flag["missing"]] == ["relatedness_investigator"]
    assert flag["missing"][0]["why"] == "absent" and flag["extra"] == ["aeacn"]
    assert flag["form"] == "ae_main v1" and flag["origin"] == "odd.csv"

    # the same check for a record typed in by the Data Manager
    _, [typed] = kit_rows("AE-003")
    typed = {k: v for k, v in typed.items() if k != "relatedness_investigator"}
    [out] = pipe.manual_entry(typed, "Phoned in by the site", "dm.dana").outcomes
    [flag] = flags_of(waiting, out["case_id"])
    assert [m["column"] for m in flag["missing"]] == ["relatedness_investigator"]
    assert flag["extra"] == [] and flag["origin"] == "manual"


def test_a_complete_record_is_not_flagged(waiting, tmp_path):
    Runner(waiting).run_once()
    publish_generic(waiting)
    header, [row] = kit_rows("AE-002")
    write_csv(tmp_path / "ok.csv", header, [row])
    [out] = pipeline(waiting).import_file(tmp_path / "ok.csv").outcomes
    assert out["outcome"] == "created" and flags_of(waiting, out["case_id"]) == []
