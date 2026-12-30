"""The AE form builder (plan P-62, docs/form-builder.md): the form's checks, filling from a
case's data, versions that never change, the audit log, a case bound to its version, and
who may do what. Offline: TestClient, AI off, no Teams."""

from __future__ import annotations

from datetime import date

import pytest
import yaml

from adjud import roles
from adjud.ae_form import AeFormDef, fill, origins
from adjud.form_store import FormRefused, FormStore, library
from adjud.integrity import verify_all
from adjud.paths import DataPaths
from adjud.runner import Runner
from tests.committed_config import ROOT, copy_config
from tests.test_api import client
from tools.reset_demo import DEMO_AES, reset

CID = "DEMO01-0001"  # AE-001, the clean MI case at site 101
TODAY = date(2026, 12, 11)
ADMIN = "admin.test"
BUILDER = "dbp.omar"  # builds the study forms (P-74)
SOURCES = {"ae.ae_term", "ae.onset_date", "ae.serious", "ae.outcome",
           "ae.relatedness_investigator", "ae.seriousness_criteria",
           "demographics.age"}  # fmt: skip


@pytest.fixture
def demo(tmp_path, monkeypatch) -> DataPaths:
    """The short demo, imported (three cases), with an Admin in its own copy of the
    config."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    Runner(paths).run_once()
    (data / "config").unlink()
    copy_config(data / "config")
    users = yaml.safe_load((data / "config" / "users.yaml").read_text())
    if not any(u["role"] == "study_admin" for u in users["users"]):
        hash_ = users["users"][0]["password_hash"]  # every demo password is "demo"
        users["users"].append({"id": ADMIN, "name": "Test Admin", "role": "study_admin",
                               "email": "admin@example.test", "password_hash": hash_})  # fmt: skip
        (data / "config" / "users.yaml").write_text(yaml.safe_dump(users))
    return paths


def admin_id(paths: DataPaths) -> str:
    users = yaml.safe_load((paths.config / "users.yaml").read_text())["users"]
    return next(u["id"] for u in users if u["role"] == "study_admin")


def field(**kw) -> dict:
    return {"id": "X1", "label": "Field", "type": "text", **kw}


def form(*fields: dict, form_id: str = "f1") -> AeFormDef:
    return AeFormDef(
        form_id=form_id, title="Form", sections=[{"title": "S", "fields": list(fields)}]
    )


# -- the form's own checks ---------------------------------------------------------------------


def test_variable_names_must_be_valid_and_unique():
    ok = form(field(id="AETERM"), field(id="AE_2", label="Second"))
    assert ok.problems(SOURCES) == []
    for bad in ("1ABC", "has space", "dash-ed", "", "A" * 33):
        assert any("variable name must start with a letter" in p
                   for p in form(field(id=bad)).problems(SOURCES)), bad  # fmt: skip
    dup = form(field(id="AETERM", label="One"), field(id="aeterm", label="Two")).problems(SOURCES)
    assert any("already used by 'One'" in p for p in dup)


def test_choices_codelists_limits_and_sources_are_checked():
    problems = form(
        field(id="A", type="enum"),
        field(id="B", type="enum", options=[["Y", "Yes"], ["Y", "Again"]]),
        field(id="C", type="number", validation={"min": 5, "max": 1}),
        field(id="D", source="ae.not_a_column"),
    ).problems(SOURCES)
    text = " ".join(problems)
    assert "add at least one choice" in text and "two choices have the same value" in text
    assert "lowest value is above the highest" in text
    assert "'ae.not_a_column' does not exist" in text


def test_a_submission_is_checked_field_by_field():
    f = form(
        field(id="TERM", required=True, validation={"max_length": 5}),
        field(id="N", type="number", validation={"min": 0, "max": 10, "integer": True}),
        field(id="D", type="date", validation={"not_in_future": True}),
        field(id="E", type="enum", options=[["Y", "Yes"], ["N", "No"]]),
        field(id="M", type="multi_enum", options=[["A", "a"], ["B", "b"]]),
    )
    values, errors = f.check(
        {"TERM": "", "N": "2.5", "D": "2099-01-01", "E": "X", "M": ["B", "Z"]}, TODAY
    )
    assert errors == {"TERM": "Required.", "N": "Enter a whole number.",
                      "D": "The date cannot be in the future.",
                      "E": "'X' is not one of the choices.",
                      "M": "'Z' is not one of the choices."}  # fmt: skip
    values, errors = f.check({"TERM": " MI ", "N": "7", "D": "2026-03-14", "E": "Y", "M": "B;A",
                              "NOT_A_FIELD": "dropped"}, TODAY)  # fmt: skip
    assert errors == {}
    assert values == {"TERM": "MI", "N": 7, "D": "2026-03-14", "E": "Y", "M": ["A", "B"]}


# -- filling from the case's data ---------------------------------------------------------------


def test_fields_fill_from_their_source_and_say_what_could_not_be_used():
    f = form(
        field(id="ZZ_TERM", source="ae.ae_term"),  # variable names that appear in no template:
        field(id="QQ_ON", type="date", source="ae.onset_date"),  # nothing is hard-coded
        field(
            id="REL",
            type="enum",
            options=[["RELATED", "Related"]],
            source="ae.relatedness_investigator",
        ),
        field(
            id="CRIT",
            type="multi_enum",
            options=[["DEATH", "Death"], ["HOSPITALISATION", "Hosp"]],
            source="ae.seriousness_criteria",
        ),
        field(id="AGE", type="number", source="demographics.age"),
        field(id="FREE"),
    )
    data = {"ae.ae_term": "Myocardial infarction", "ae.onset_date": "2026-03-14",
            "ae.relatedness_investigator": "UNLIKELY", "ae.seriousness_criteria": "HOSPITALISATION",
            "demographics.age": "70"}  # fmt: skip
    values, notes = fill(f, data)
    assert values == {"ZZ_TERM": "Myocardial infarction", "QQ_ON": "2026-03-14",
                      "CRIT": ["HOSPITALISATION"], "AGE": 70}  # fmt: skip
    assert notes == ["Field: the EDC value UNLIKELY is not in this field's codelist."]
    made = origins({**values, "ZZ_TERM": "Acute MI", "FREE": None}, values)
    assert made["QQ_ON"] == "edc" and made["ZZ_TERM"] == "entered" and made["FREE"] is None


def test_the_library_loads_and_its_codelists_take_the_kits_codes():
    every = {t.form_id: t for t in library(DataPaths(ROOT / "data"))}
    templates = {t.form_id: t for t in library(DataPaths(ROOT / "data"), "ae")}
    assert set(templates) == {"ae_generic", "cv_event", "device_event"}
    assert {k: t.kind for k, t in every.items() if k not in templates} == {
        "adjudication_generic": "adjudication", "mi_adjudication": "adjudication",
        "safety_assessment_generic": "safety_assessment"}  # P-66  # fmt: skip
    catalogue = SOURCES | {f"ae.{c}" for c in ("pt_code", "end_date", "severity")}
    for t in every.values():
        assert t.problems(catalogue) == [], t.form_id
    generic = templates["ae_generic"]
    kit = {"ae.relatedness_investigator": "UNLIKELY", "ae.seriousness_criteria": "DEATH",
           "ae.outcome": "FATAL", "ae.severity": "MODERATE", "ae.serious": "Y"}  # fmt: skip
    values, notes = fill(generic, kit)
    assert notes == [] and values["AEREL"] == "UNLIKELY" and values["AESCRIT"] == ["DEATH"]


# -- the study's forms: drafts, versions, audit ---------------------------------------------------


def test_a_template_is_copied_published_and_a_change_makes_a_new_version(demo):
    fs = FormStore(demo, "DEMO01")
    fs.create(ADMIN, "ae_main", "AE form for DEMO01", template_id="ae_generic")
    assert library(demo)[0].form_id == "ae_generic"  # the template is unchanged
    with pytest.raises(FormRefused, match="reason"):
        fs.publish(ADMIN, "ae_main", " ", SOURCES | {"ae.pt_code", "ae.end_date", "ae.severity"})
    every = {f"ae.{c}" for c in ("ae_term", "pt_code", "onset_date", "end_date", "serious",
                                 "seriousness_criteria", "severity", "outcome",
                                 "relatedness_investigator")}  # fmt: skip
    v1 = fs.publish(ADMIN, "ae_main", "First version for the study", every)
    v1_bytes = (fs.root / v1.path).read_bytes()
    with pytest.raises(FormRefused, match="Nothing has changed"):
        fs.publish(ADMIN, "ae_main", "Again", every)

    body = fs.draft("ae_main").model_dump()
    body["sections"][0]["fields"].append(field(id="AELOC", label="Location of the event"))
    fs.save_draft(ADMIN, "ae_main", body)
    assert fs.in_use()[0].version == 1  # a draft changes nothing in use
    v2 = fs.publish(ADMIN, "ae_main", "Add the event's location", every)
    assert (v2.version, fs.in_use()[0].version) == (2, 2)
    assert (fs.root / v1.path).read_bytes() == v1_bytes  # version 1 never changes

    bad = fs.draft("ae_main").model_dump()
    bad["sections"][0]["fields"].append(field(id="AETERM", label="Duplicate"))
    fs.save_draft(ADMIN, "ae_main", bad)  # a draft may have problems
    with pytest.raises(FormRefused, match="already used"):
        fs.publish(ADMIN, "ae_main", "Broken", every)


def test_every_change_is_in_the_hash_chained_log_and_tampering_is_found(demo):
    fs = FormStore(demo, "DEMO01")
    fs.create(ADMIN, "scratch", "Built from scratch")
    fs.save_draft(
        ADMIN, "scratch", form(field(id="TERM", label="Term"), form_id="scratch").model_dump()
    )
    fs.publish(ADMIN, "scratch", "First version", SOURCES)
    # the demo reset's own forms (P-66) come first in the study's log
    entries = [e for e in fs.entries() if e["data"]["form_id"] == "scratch"]
    assert [e["type"] for e in entries] == ["form.created", "form.draft_saved", "form.published"]
    assert all(e["actor"] == ADMIN and e["at"] and e["hash"] for e in entries)
    assert entries[0]["data"]["based_on"] is None and entries[2]["reason"] == "First version"
    report = next(r for r in verify_all(demo) if r.log == fs.log.path)
    assert report.ok, report.problems

    version_file = fs.root / entries[2]["data"]["file"]["path"]
    version_file.write_text(version_file.read_text().replace("Term", "Changed"))
    report = next(r for r in verify_all(demo) if r.log == fs.log.path)
    assert any("referenced file changed" in p for p in report.problems)


# -- the case side, through the API -----------------------------------------------------------


def publish_generic(paths: DataPaths) -> None:
    admin = client(paths, BUILDER)
    assert (
        admin.post("/api/forms", json={"form_id": "ae_main", "template": "ae_generic"}).status_code
        == 200
    )
    r = admin.post("/api/forms/ae_main/publish", json={"reason": "First version"})
    assert r.status_code == 200, r.text


def test_a_case_shows_the_form_filled_from_its_data_and_keeps_its_version(demo):
    publish_generic(demo)
    dm = client(demo, "dm.dana")
    page = dm.get(f"/api/cases/{CID}/ae-form").json()
    assert page["available"] and (page["form_id"], page["version"], page["bound"]) == (
        "ae_main",
        1,
        False,
    )
    v = page["values"]
    assert (v["AETERM"], v["AESTDTC"], v["AESER"], v["AESCRIT"], v["AEREL"]) == (
        "Myocardial infarction",
        "2026-03-14",
        "Y",
        ["HOSPITALISATION"],
        "NOT_RELATED",
    )
    assert v["AEACN"] is None and page["origins"]["AETERM"] == "edc"

    shown = {"form_id": "ae_main", "version": 1}
    missing = dm.post(f"/api/cases/{CID}/ae-form", json={"answers": v, **shown})
    assert missing.status_code == 422 and "AEACN" in missing.json()["detail"]["errors"]
    answers = {**v, "AEACN": "DOSE_NOT_CHANGED", "AETERM": "Acute myocardial infarction"}
    ok = dm.post(f"/api/cases/{CID}/ae-form", json={"answers": answers, **shown})
    assert ok.status_code == 200, ok.text
    again = dm.post(f"/api/cases/{CID}/ae-form", json={"answers": answers, **shown})
    assert again.status_code == 409 and "reason" in again.json()["detail"]

    # Version 2: the submitted case keeps version 1; a case not yet submitted shows v2.
    admin = client(demo, BUILDER)
    body = admin.get("/api/forms/ae_main").json()["draft"]
    body["sections"][0]["fields"].append({"id": "AELOC", "label": "Location", "type": "text"})
    assert admin.put("/api/forms/ae_main/draft", json={"form": body}).status_code == 200
    assert admin.post("/api/forms/ae_main/publish", json={"reason": "Location"}).status_code == 200
    mine = dm.get(f"/api/cases/{CID}/ae-form").json()
    assert (mine["version"], mine["bound"]) == (1, True) and "AELOC" not in mine["values"]
    assert mine["values"]["AETERM"] == "Acute myocardial infarction"
    assert mine["origins"]["AETERM"] == "entered" and mine["origins"]["AESTDTC"] == "edc"
    other = dm.get("/api/cases/DEMO01-0003/ae-form").json()
    assert (other["version"], other["bound"]) == (2, False) and "AELOC" in other["values"]
    stale = dm.post("/api/cases/DEMO01-0003/ae-form", json={"answers": other["values"], **shown})
    assert stale.status_code == 409 and "Reload" in stale.json()["detail"]

    events = [
        e
        for e in dm.app.state.platform.services("DEMO01").store.events(CID)
        if e["type"] == "ae_form.submitted"
    ]
    assert len(events) == 1 and events[0]["actor"] == "dm.dana" and events[0]["signature"] is None
    assert events[0]["data"]["form"]["path"] == "forms/ae_form_ae_main_v1.json"
    report = next(r for r in verify_all(demo) if r.log.parent.name == CID)
    assert report.ok, report.problems
    words = [e["what"] for e in dm.get(f"/api/cases/{CID}/timeline").json()["entries"]]
    assert "AE form submitted" in words


def test_only_the_database_programmer_builds_and_only_the_data_manager_submits(demo):
    publish_generic(demo)
    for who in ("dm.dana", "ss.anna", "site101.coord", "adj.okafor", admin_id(demo)):
        assert client(demo, who).get("/api/forms").status_code == 403, who
    admin = client(demo, admin_id(demo))
    assert admin.get("/api/cases").json()["cases"] == []  # no clinical content
    assert admin.get(f"/api/cases/{CID}").status_code == 404
    assert admin.get(f"/api/cases/{CID}/ae-form").status_code == 404
    assert client(demo, "ss.anna").get(f"/api/cases/{CID}/ae-form").json()["can_submit"] is False
    reader = client(demo, "ss.anna").post(f"/api/cases/{CID}/ae-form",
                                          json={"answers": {}, "form_id": "ae_main",
                                                "version": 1})  # fmt: skip
    assert reader.status_code == 403
    assert client(demo, "site101.coord").get(f"/api/cases/{CID}/ae-form").status_code == 403
    tabs = [t["key"] for t in client(demo, "dm.dana").get(f"/api/cases/{CID}").json()["tabs"]]
    assert tabs[0] == "ae_form"
    site_tabs = [
        t["key"] for t in client(demo, "site101.coord").get(f"/api/cases/{CID}").json()["tabs"]
    ]
    assert "ae_form" not in site_tabs


def test_the_admin_and_the_database_programmer_split_the_set_up_work(demo):
    """P-74 (Nirav Darji, 30 Dec 2026; replaces P-65's shared access): the Admin manages
    people and their roles; the Database Programmer manages the study and builds its forms.
    Both approve a configuration version (CFG-02). One mapping holds both."""
    dbp = client(demo, BUILDER)
    person = dbp.get("/api/session").json()["person"]
    setup = ["approve_config", "build_forms", "manage_study"]
    assert (person["role_words"], person["permissions"]) == ("Database Programmer", setup)
    admin = client(demo, admin_id(demo)).get("/api/session").json()
    assert (admin["person"]["role_words"], admin["person"]["permissions"]) == (
        "Admin", ["approve_config", "manage_people"])  # fmt: skip
    assert admin["admin"] is True and admin["may_create_study"] is False
    assert not roles.may("study_admin", roles.BUILD_FORMS)
    # builds and publishes a form
    assert (
        dbp.post("/api/forms", json={"form_id": "ae_dbp", "template": "ae_generic"}).status_code
        == 200
    )
    r = dbp.post("/api/forms/ae_dbp/publish", json={"reason": "First version"})
    assert r.status_code == 200, r.text
    assert "ae_dbp" in str(dbp.get("/api/forms").json())
    # and, like it, sees no case
    assert dbp.get("/api/cases").json()["cases"] == []
    assert dbp.get(f"/api/cases/{CID}").status_code == 404
    assert dbp.get("/api/tasks").json()["tasks"] == []
    # every other role is still refused the builder
    for who in ("dm.dana", "ss.anna", "cec.sofia", "site101.coord", "adj.okafor"):
        assert client(demo, who).post("/api/forms", json={"form_id": "x", "template": "ae_generic"}
                                      ).status_code == 403, who  # fmt: skip
