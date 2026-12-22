"""The site's review of each proposed redaction (P-64): the site sees every identifier's
text, type and place and decides to keep it redacted or show it; the decisions are in the
audit trail without the text; no other role can get the text. Offline: TestClient, AI off,
no Slack; synthetic kit documents only."""

from __future__ import annotations

import json

import pytest

from adjud.integrity import verify_all
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.store import FileCaseStore
from adjud.workflow import State
from tests.committed_config import ROOT
from tests.test_api import client, demo  # noqa: F401 - fixture

CID = "DEMO01-0001"  # site 101
KIT = ROOT / "data" / "flow1-testkit"
FILES = KIT / "documents" / "DEMO01-101-0001_AE-001"
LETTER = "discharge_summary.pdf"
NOT_SITE = ("ss.anna", "dm.dana", "cec.sofia", "adj.okafor", "admin.lena")


def ground_truth(file: str) -> list[dict]:
    """The kit's seeded identifiers in one of DEMO01-0001's documents."""
    for p in sorted((KIT / "ground_truth").glob("D*.json")):
        d = json.loads(p.read_text())
        if d["file"] == f"documents/DEMO01-101-0001_AE-001/{file}":
            return d["items"]
    raise AssertionError(f"no ground truth for {file}")


@pytest.fixture
def review(demo: DataPaths) -> DataPaths:  # noqa: F811
    """DEMO01-0001 with the site's three documents uploaded and de-identified."""
    site = client(demo, "site101.coord")
    files = [("files", (p.name, p.read_bytes())) for p in sorted(FILES.iterdir())]
    assert site.post(f"/api/cases/{CID}/documents", files=files).status_code == 200
    Runner(demo).run_once()
    assert FileCaseStore(demo).state(CID).state == State.AWAITING_SITE_CONFIRMATION
    return demo


def items(paths: DataPaths, name: str = LETTER) -> dict:
    r = client(paths, "site101.coord").get(f"/api/cases/{CID}/documents/{name}/redactions")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_site_sees_each_identifiers_text_type_and_place(review):
    got = items(review)
    texts = {i["text"] for i in got["items"]}
    assert None not in texts  # every finding of this run can be shown
    name = next(i for i in ground_truth(LETTER) if i["category"] == "PATIENT_NAME")
    hit = next(i for i in got["items"] if i["text"] == name["value"])
    assert hit["kind"] and hit["masked"] != hit["text"]
    place = hit["places"][0]
    assert place["page"] >= 1 and place["line"] >= 1 and place["boxes"]
    assert all(0 <= v <= 1 for box in place["boxes"] for v in box)  # fractions of the page
    assert hit["where"].startswith(f"page {place['page']}, line ")
    sheet = items(review, "troponin_results.xlsx")
    assert any(i["where"].startswith("sheet ") and i["text"] for i in sheet["items"])
    assert got["can_decide"] is True


def test_no_other_role_can_get_the_original_text(review):
    site_texts = {i["text"] for i in items(review)["items"] if len(i["text"]) >= 5}
    seeded = {i["value"] for i in ground_truth(LETTER) if i["requirement"] == "must_redact"}
    secrets = site_texts | seeded
    assert secrets
    url = f"/api/cases/{CID}/documents/{LETTER}/redactions"
    for user in NOT_SITE:
        c = client(review, user)
        assert c.get(url).status_code in (403, 404), user  # refused, or no such case
        assert c.post(url, json={"decisions": {}}).status_code in (403, 404, 422), user
        for path in ("", "/documents", f"/documents/{LETTER}/review", "/timeline"):
            body = c.get(f"/api/cases/{CID}{path}").text
            leaked = [s for s in secrets if s in body]
            assert not leaked, (user, path, leaked)
    assert client(review, "site102.coord").get(url).status_code == 404  # another site
    assert client(review).get(url).status_code == 401  # signed out


def test_decisions_are_recorded_without_the_text_and_applied(review):
    site = client(review, "site101.coord")
    url = f"/api/cases/{CID}/documents/{LETTER}/redactions"
    found = items(review)["items"]
    facility = next(i for i in found if i["category"] == "FACILITY")
    person = next(i for i in found if i["category"] == "PATIENT_NAME")
    decide = {facility["id"]: "remove", person["id"]: "keep"}
    refused = site.post(url, json={"decisions": decide})
    assert refused.status_code == 409 and "say why" in refused.json()["detail"].lower()
    ok = site.post(url, json={"decisions": decide, "reason": "The hospital is the study site."})
    assert ok.status_code == 200, ok.text
    store = FileCaseStore(review)
    events = store.events(CID)
    reviewed = next(e for e in events if e["type"] == "redactions.reviewed")
    rows = {d["id"]: d for d in reviewed["data"]["decisions"]}
    assert rows[facility["id"]]["decision"] == "remove"
    assert rows[person["id"]] == {
        "id": person["id"], "masked": person["masked"], "category": "PATIENT_NAME",
        "where": person["where"], "decision": "keep",
    }  # fmt: skip
    assert events[-1]["type"] == "redactions.changed"  # the removal itself, as before
    log = (store.case_dir(CID) / "events.jsonl").read_text()
    assert facility["text"] not in log and person["text"] not in log
    assert store.state(CID).state == State.DEIDENTIFYING

    Runner(review).run_once()  # the runner removes the identifiers again
    after = items(review)
    assert facility["id"] not in {i["id"] for i in after["items"]}
    shown = {s["id"]: s for s in after["shown"]}
    assert shown[facility["id"]]["text"] == facility["text"]
    assert shown[facility["id"]]["reason"] == "The hospital is the study site."

    again = site.post(url, json={"decisions": {facility["id"]: "redact"}})
    assert again.status_code == 200, again.text
    Runner(review).run_once()
    assert facility["id"] not in {s["id"] for s in items(review)["shown"]}
    assert all(r.ok for r in verify_all(review))


def test_the_text_is_read_on_request_and_never_stored(review):
    """The text comes from the original in the quarantine each time; no report, event or
    other stored record gains it (reports keep masked text only)."""
    shown = [i["text"] for i in items(review)["items"] if len(i["text"]) >= 5]
    stored = [
        p for p in FileCaseStore(review).case_dir(CID).rglob("*")
        if p.is_file() and p.suffix in (".json", ".jsonl")
    ]  # fmt: skip
    blob = "\n".join(p.read_text() for p in stored)
    assert shown and not [t for t in shown if t in blob]


def test_a_scanned_page_shows_its_text_through_the_same_ocr(demo):  # noqa: F811
    """A rotated scan has no text layer: its text comes from the OCR the de-identification
    step used, checked against each finding's id, with boxes on the page as sent."""
    scan = KIT / "documents" / "DEMO01-101-0005_AE-006" / "angiography_report_rotated.pdf"
    site = client(demo, "site101.coord")
    files = [("files", (scan.name, scan.read_bytes()))]
    assert site.post("/api/cases/DEMO01-0003/documents", files=files).status_code == 200
    Runner(demo).run_once()
    r = site.get(f"/api/cases/DEMO01-0003/documents/{scan.name}/redactions")
    assert r.status_code == 200, r.text
    got = r.json()["items"]
    with_text = [i for i in got if i["text"]]
    assert len(with_text) >= len(got) * 0.8  # nearly all; any other shows masked only
    hit = with_text[0]
    assert hit["places"][0]["page"] == 1 and hit["places"][0]["boxes"]


def test_a_finding_that_is_not_in_the_file_is_refused(review):
    url = f"/api/cases/{CID}/documents/{LETTER}/redactions"
    r = client(review, "site101.coord").post(url, json={"decisions": {"0" * 12: "remove"},
                                                        "reason": "x"})  # fmt: skip
    assert r.status_code == 409
    missing = client(review, "site101.coord").get(f"/api/cases/{CID}/documents/nope.pdf/redactions")
    assert missing.status_code == 404
