"""The Reports tab (plan P-75; docs/reports.md), against the UAT rules: each report an
.xlsx named `<Study>_<Report Name>_yyyy-MM-dd.xlsx`, its headers exactly as specified and
in order, labels and never codes, one date format and an empty date left empty, never
"Participant"; each role gets only its reports and only the rows it may see; every download
is in a hash-chained log. Offline: one synthetic case adjudicated, closed, re-adjudicated
and closed again, with the app in-process and a fixed clock.

The expected headers are typed here from the brief, never read from adjud/reports.py."""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime

import pytest
from openpyxl import load_workbook

from adjud.integrity import verify_all
from adjud.workflow import State
from tests.test_api import client
from tests.test_flow3 import (  # noqa: F401 - the fixtures
    COORD,
    answers,
    assigned,
    finish,
    holders,
    uploaded,
)

NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
STAGES = ("Document submission", "Quality check", "Adjudicator assignment", "Adjudication 1",
          "Adjudication 2", "Adjudication 3", "Committee review", "Outcome sign-off")  # fmt: skip
OUTCOME = ["Site ID", "Subject Number", "Event Name", "Event ID", "Event Status",
           "Task/Review Name", "Date of Adjudication", "AE Number", "Adverse Event Term",
           "Adjudicated Adverse Event Term"]  # fmt: skip
EXPECTED: dict[str, tuple[str, list[str]]] = {
    "master_tracker": ("Master Tracker", [
        "Site Number", "Site Name", "Subject Number", "Subject Status", "Visit/Event Name",
        "Visit/Event Date", "Visit/Event Status", "Is this the last event?", "Review Status",
        "AE Term", "QC Pass Date", "QC Fail Date", "Requirement Name", "Requirement Type",
        "Upload User", "Upload Date", "Override Reason", "Override Comment", "Override User",
        "Override Timestamp", "Comments", "Comment User", "Comment Date"]),
    "task_assignment": ("Task Assignment", [
        "Site Number", "Subject Number", "Visit/Event Name", "Review Name",
        "Review Complete Date", "Task Status", "Assignee", "Assignee Status"]),
    "visit_event_workflow": ("Visit Event Workflow", [
        "Site Number", "Subject Number", "Internal Subject ID", "Visit/Event Name",
        "Visit/Event ID", "Visit/Event Status", "Open Query", "Event Create Date",
        "Submission Date",
        *(f"{s} {c}" for s in STAGES for c in ("Assignee", "Task Create Date",
                                                "Task Complete Date", "Turnaround Time")),
        "Complete Turnaround Time"]),
    "workflow_summary": ("Workflow Summary", [
        "Site", "Subject", "Visit/Event Name", "Visit/Event Date", "Review Name",
        "Review Available Date", "Review Complete Date", "Review Status"]),
    "submission_details": ("Submission Details", [
        "Site", "Subject", "Visit/Event Name", "Visit/Event Date", "Requirement Name",
        "Upload Type", "Upload Date", "Override Reason", "Override Comment",
        "Override Timestamp"]),
    "latest_adjudication_outcome": ("Latest Adjudication Outcome", OUTCOME),
    "overall_adjudication_outcome": ("Overall Adjudication Outcome", OUTCOME),
    "latest_readjudication_outcome": ("Latest Re-adjudication Outcome", OUTCOME),
    "overall_readjudication_outcome": ("Overall Re-adjudication Outcome", OUTCOME),
    "audit_log": ("Audit Log", [
        "Timestamp (UTC)", "User", "Action Type", "Description", "Site", "Subject", "Event",
        "Task", "Target User", "Old Value", "New Value", "Reason", "Signature"]),
    "user_roles": ("User Roles", ["User Name", "Site", "Permission/Role", "Creation Date"]),
    "queries": ("Queries", [
        "Site Number", "Subject Number", "Visit/Event Name", "Query ID", "Query Status",
        "Query Source", "Raised By", "Raised Date", "Response Date"]),
    "query_details": ("Query Details", [
        "Site Number", "Subject Number", "Visit/Event Name", "Query ID", "Reason",
        "Query Text", "Raised By", "Raised Date"]),
}  # fmt: skip
MONTH = "(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
DATE = re.compile(rf"^\d{{2}}-{MONTH}-\d{{4}}( \d{{2}}:\d{{2}} UTC)?$")
CODES = {*(s.value for s in State), "data_manager", "safety_specialist", "cec_coordinator",
         "database_programmer", "study_admin", "study_manager", "editor", "viewer",
         "not_related", "type_1", "type_2", "insufficient_data", "unable_to_assess",
         "documents.uploaded", "submission.signed", "report.downloaded"}  # fmt: skip


@pytest.fixture
def closed_twice(assigned):  # noqa: F811
    """DEMO01-0001 adjudicated, closed, re-adjudicated and closed again; the other two demo
    cases still wait for their documents."""
    runner, store, cid = assigned
    for rnd in (1, 2):
        for a in holders(store, cid):
            runner.flow3.sign_review(cid, a, "demo", answers(mi_type=f"type_{rnd}"))
        runner.run_case_steps()
        finish(runner)
        assert store.state(cid).state == State.CLOSED
        if rnd == 1:
            runner.flow4.start_readjudication(cid, COORD, "demo", "A later ECG was found")
            runner.run_case_steps()
    return store.paths, cid, store


def download(c, report: str, **params):
    r = c.get(f"/api/reports/{report}", params=params)
    assert r.status_code == 200, (report, r.text)
    name = re.fullmatch(r'attachment; filename="(.+)"', r.headers["content-disposition"])[1]
    sheet = load_workbook(io.BytesIO(r.content)).active
    rows = [[("" if v is None else v) for v in row] for row in sheet.iter_rows(values_only=True)]
    return name, sheet.title, rows[0], rows[1:]


def app(paths, user):
    return client(paths, user, clock=lambda: NOW)


def test_every_report_is_an_xlsx_named_by_study_and_date_with_its_exact_headers(closed_twice):
    paths, cid, store = closed_twice
    dm = app(paths, "dm.dana")
    first = next(e for e in store.events(cid) if e["type"] == "adjudication.assigned")
    form = store.get_json(cid, first["data"]["form"]["path"])
    questions = [f["label"] for f in form["fields"]]  # the form's order
    listed = [r["id"] for r in dm.get("/api/reports").json()["reports"]]
    assert listed == list(EXPECTED)
    for rid, (name, headers) in EXPECTED.items():
        file, title, head, rows = download(dm, rid)
        assert file == f"DEMO01_{name}_2026-12-30.xlsx", rid
        assert title == name[:31]
        assert head == (headers + questions if headers is OUTCOME else headers), rid
    # an outcome holds each question's label, never its code
    _, _, head, rows = download(dm, "latest_readjudication_outcome")
    assert [r[head.index("Task/Review Name")] for r in rows] == [
        "Re-adjudication 1", "Re-adjudication 2"]  # fmt: skip
    mi = next(f for f in form["fields"] if f["id"] == "mi_type")
    assert {r[head.index(mi["label"])] for r in rows} == {dict(mi["options"])["type_2"]}
    _, _, head, rows = download(dm, "overall_adjudication_outcome")
    assert len(rows) == 1 and rows[0][head.index(mi["label"])] == dict(mi["options"])["type_1"]


def test_no_cell_holds_a_code_a_participant_or_an_epoch_date(closed_twice):
    paths, _, _ = closed_twice
    for user in ("dm.dana", "ss.anna", "cec.sofia", "site101.coord", "adj.okafor",
                 "dbp.omar", "admin.lena"):  # fmt: skip
        c = app(paths, user)
        for r in c.get("/api/reports").json()["reports"]:
            _, _, head, rows = download(c, r["id"])
            assert not any("Participant" in h for h in head)
            for row in rows:
                for h, v in zip(head, row, strict=True):
                    text = str(v)
                    assert text not in CODES and "Participant" not in text, (r["id"], h, v)
                    assert "1969" not in text and "1970" not in text, (r["id"], h, v)
                    if ("Date" in h or "Timestamp" in h) and text:
                        assert DATE.match(text), (r["id"], h, v)
                    if "Turnaround" in h:
                        assert v == "" or isinstance(v, (int, float)), (r["id"], h, v)


def test_each_role_downloads_only_its_reports_and_only_rows_it_may_see(closed_twice):
    paths, cid, _ = closed_twice
    dm = app(paths, "dm.dana")
    _, _, head, all_rows = download(dm, "master_tracker")
    assert {"101", "102"} <= {r[0] for r in all_rows}  # every site's events

    # a site: its own site's events, Flows 1 and 2 only, and none of Flows 3-4's reports
    site = app(paths, "site101.coord")
    assert [r["id"] for r in site.get("/api/reports").json()["reports"]] == [
        "master_tracker",
        "workflow_summary",
        "submission_details",
        "queries",
        "query_details",
    ]
    _, _, head, rows = download(site, "master_tracker")
    assert rows and {r[0] for r in rows} == {"101"}
    _, _, head, rows = download(site, "workflow_summary")
    assert {r[head.index("Review Name")] for r in rows} <= {"Document submission",
                                                             "Quality check"}  # fmt: skip
    assert "Closed" not in {r[head.index("Review Status")] for r in rows}
    for rid in ("task_assignment", "latest_adjudication_outcome", "audit_log", "user_roles"):
        assert site.get(f"/api/reports/{rid}").status_code == 403, rid

    # an adjudicator: their own adjudication tasks only
    adj = app(paths, "adj.okafor")
    assert [r["id"] for r in adj.get("/api/reports").json()["reports"]] == ["task_assignment"]
    _, _, head, rows = download(adj, "task_assignment")
    assert rows and {r[head.index("Assignee")] for r in rows} == {"Adjudicator A"}
    assert adj.get("/api/reports/master_tracker").status_code == 403

    # the Database Programmer: the set-up reports, no case event in the audit log
    dbp = app(paths, "dbp.omar")
    assert [r["id"] for r in dbp.get("/api/reports").json()["reports"]] == [
        "audit_log", "user_roles"]  # fmt: skip
    _, _, head, rows = download(dbp, "audit_log")
    assert rows and all(r[head.index("Subject")] == "" for r in rows)
    assert dbp.get("/api/reports/master_tracker").status_code == 403
    _, _, head, dm_audit = download(dm, "audit_log")
    assert any(r[head.index("Subject")] for r in dm_audit)  # the Data Manager's has them

    # the Admin, in no study: the set-up reports of any study, no case data
    admin = app(paths, "admin.lena")
    listing = admin.get("/api/reports", params={"study": "DEMO01"}).json()
    assert [r["id"] for r in listing["reports"]] == ["audit_log", "user_roles"]
    assert [s["value"] for s in listing["studies"]] == ["DEMO01"]
    file, _, head, rows = download(admin, "user_roles", study="DEMO01")
    assert file == "DEMO01_User Roles_2026-12-30.xlsx"
    roles = {r[0]: r[head.index("Permission/Role")] for r in rows}
    assert roles["Data Manager (read only)"] == "Data Manager; Viewer"
    assert "Admin" not in roles  # in no study
    assert admin.get("/api/reports/master_tracker", params={"study": "DEMO01"}).status_code == 403
    assert admin.get("/api/reports/audit_log", params={"study": "NOPE"}).status_code == 404
    # someone else cannot read another study by naming it
    assert dm.get("/api/reports/audit_log", params={"study": "CARD02"}).status_code == 403

    # a viewer downloads, as reading is all it is
    assert app(paths, "dm.viewer").get("/api/reports/master_tracker").status_code == 200
    assert cid.startswith("DEMO01")


def test_every_download_is_in_a_hash_chained_log_and_the_audit_log(closed_twice):
    paths, _, _ = closed_twice
    download(app(paths, "site101.coord"), "master_tracker")
    download(app(paths, "admin.lena"), "user_roles", study="DEMO01")
    log = paths.root / "reports" / "downloads.jsonl"
    assert log.exists() and len(log.read_text().splitlines()) == 2
    assert all(r.ok for r in verify_all(paths))
    _, _, head, rows = download(app(paths, "dm.dana"), "audit_log")
    lines = [(r[head.index("User")], r[head.index("Description")]) for r in rows
             if r[head.index("Action Type")] == "Report download"]  # fmt: skip
    assert lines == [("Site user 101", "DEMO01_Master Tracker_2026-12-30.xlsx downloaded"),
                     ("Admin", "DEMO01_User Roles_2026-12-30.xlsx downloaded")]  # fmt: skip
    text = log.read_text()
    log.write_text(text.replace("Master Tracker", "Master Tracke"))  # someone edits history
    assert any(r.log == log and not r.ok for r in verify_all(paths))


def test_text_that_starts_like_a_formula_stays_text():
    """Free text typed by one role (a query, a rationale, a reason, a name) is read by another
    in Excel: "=HYPERLINK(...)" must be the words written, never a live formula (QA F-005)."""
    from adjud.reports import BY_ID, workbook

    typed = ['=HYPERLINK("http://x","y")', "+1", "-1", "@SUM(A1)", "=1+1"]
    data = workbook(BY_ID["query_details"], ["Query Text"], [[t] for t in typed])
    ws = load_workbook(io.BytesIO(data)).active
    cells = [ws.cell(i, 1) for i in range(2, 2 + len(typed))]
    assert [c.value for c in cells] == typed
    assert [c.data_type for c in cells] == ["s"] * len(typed)


def test_a_turnaround_is_shown_in_days_with_one_decimal():
    """docs/reports.md: "A turnaround is a number of days with one decimal"; a same-day
    step read 0 in Excel's General format (QA H-06)."""
    from adjud.reports import BY_ID, workbook

    data = workbook(BY_ID["workflow_summary"], ["Complete Turnaround Time"], [[0.0], [2.5], [""]])
    ws = load_workbook(io.BytesIO(data)).active
    assert [ws.cell(i, 1).number_format for i in (2, 3)] == ["0.0", "0.0"]
    assert ws.cell(2, 1).value == 0 and ws.cell(3, 1).value == 2.5


def test_a_report_reads_the_people_once_not_once_a_row(closed_twice, monkeypatch):
    """The Audit Log names a person on every row; reading users.yaml and the register for
    each took 3.4 s for 200 cases (QA F-006)."""
    import adjud.reports as reports

    paths, _, _ = closed_twice
    calls = []
    real = reports.identities
    monkeypatch.setattr(reports, "identities", lambda d: calls.append(d) or real(d))
    _, _, _, rows = download(app(paths, "dm.dana"), "audit_log")
    assert len(rows) > 20 and len(calls) <= 2


def test_a_study_s_audit_log_has_its_people_s_access_changes_and_no_one_else_s(closed_twice):
    """docs/reports.md: the register's "people and access levels" are in the Data Manager's
    and the Database Programmer's Audit Log, for the study's own people (QA F-011)."""
    paths, _, _ = closed_twice
    admin = app(paths, "admin.lena")
    r = admin.patch("/api/people/dm.viewer", json={"access": "editor"})
    assert r.status_code == 200, r.text
    outsider = {"id": "qa.outsider", "name": "Outside Person", "email": "outside@example.org"}
    r = admin.post("/api/people", json={**outsider, "access": "editor"})
    assert r.status_code == 200, r.text
    for who in ("dm.dana", "dbp.omar"):
        _, _, head, rows = download(app(paths, who), "audit_log")
        targets = [(r[head.index("Target User")], r[head.index("Old Value")],
                    r[head.index("New Value")]) for r in rows]  # fmt: skip
        assert any(t[0] == "Data Manager (read only)" and "Viewer" in t[1] and "editor" in t[2]
                   for t in targets), (who, [t for t in targets if any(t)])  # fmt: skip
        assert not any(t[0] == "Outside Person" for t in targets), who
