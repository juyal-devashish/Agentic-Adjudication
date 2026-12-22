"""Flow 1 through the web app's API (P-61): the data manager's import, the site's upload,
the redacted pages it reviews, and Sign and submit. Offline, AI off."""

from __future__ import annotations

import pytest

from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.workflow import State
from tests.committed_config import ROOT
from tests.test_api import CID, client
from tests.test_flow3 import pdf
from tools.reset_demo import DEMO_AES, reset


@pytest.fixture
def queued(tmp_path, monkeypatch) -> DataPaths:
    """The short demo with its AE file waiting in the import queue."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    return paths


def test_the_data_manager_imports_and_sees_why_a_record_is_not_a_case(queued):
    dm = client(queued, "dm.dana")
    assert dm.get("/api/import").json()["waiting"] == ["01_initial.csv"]
    assert [t["words"] for t in dm.get("/api/tasks").json()["tasks"]] == [
        "1 AE file waiting to be imported"
    ]
    messages = dm.post("/api/import/queued").json()["messages"]
    assert messages == [{"ok": True, "text": "Imported 01_initial.csv: 4 records, 3 new cases, "
                                             "1 not eligible."}]  # fmt: skip
    report = dm.get("/api/import/reports/01_initial.csv").json()
    no = next(o for o in report["outcomes"] if o["Result"] == "Not eligible")
    why = dm.get(f"/api/import/reports/01_initial.csv/why/{no['index']}").json()
    assert why["eligible"] is False and any(not r["passed"] for r in why["rules"])

    site = client(queued, "site101.coord")
    assert site.get("/api/import").status_code == 403


def test_the_site_uploads_reviews_redacted_pages_and_signs(queued):
    runner = Runner(queued)
    runner.run_once()
    site = client(queued, "site101.coord")
    files = [("files", ("summary.pdf", pdf("DISCHARGE SUMMARY\nPatient: Rupert Pemberton"),
                        "application/pdf"))]  # fmt: skip
    assert site.post(f"/api/cases/{CID}/documents", files=files).json() == {
        "added": ["summary.pdf"]
    }
    assert site.get(f"/api/cases/{CID}/documents").json()["deidentifying"] is True
    runner.run_once()  # the runner removes the identifiers, as in the demo

    docs = site.get(f"/api/cases/{CID}/documents").json()
    assert docs["sign"] == "ready" and docs["files"][0]["status"] == "Verified"
    review = site.get(f"/api/cases/{CID}/documents/summary.pdf/review").json()
    assert review["pages"] == 1 and any(f["kind"] == "Patient name" for f in review["findings"])
    png = site.get(f"/api/cases/{CID}/documents/summary.pdf/page/1")
    assert png.headers["content-type"] == "image/png" and png.content[:4] == b"\x89PNG"

    wrong = site.post(f"/api/cases/{CID}/submit", json={"password": "nope"})
    assert wrong.status_code == 403 and "Nothing was signed" in wrong.json()["detail"]
    assert site.post(f"/api/cases/{CID}/submit", json={"password": "demo"}).status_code == 200
    assert runner.pipeline.store.state(CID).state == State.SUBMITTED
    again = site.post(f"/api/cases/{CID}/submit", json={"password": "demo"})
    assert again.status_code == 409


def test_only_the_site_changes_its_documents_and_the_committee_never_opens_them(queued):
    Runner(queued).run_once()
    ss = client(queued, "ss.anna")
    assert ss.get(f"/api/cases/{CID}/documents").json()["is_site"] is False
    files = [("files", ("x.pdf", pdf("ECG REPORT"), "application/pdf"))]
    assert ss.post(f"/api/cases/{CID}/documents", files=files).status_code == 403
    assert ss.post(f"/api/cases/{CID}/submit", json={"password": "demo"}).status_code == 403
    cec = client(queued, "cec.sofia")
    assert cec.get(f"/api/cases/{CID}/documents").status_code == 403
