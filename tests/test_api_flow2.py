"""Flow 2 through the web app's API (P-61): the Safety Specialist's Quality check, one
stop and one signature (P-39), or a signed Site Query (ADR 0001). Offline, AI off."""

from __future__ import annotations

import pytest

from adjud.documents import upload
from adjud.paths import DataPaths
from adjud.runner import Runner
from adjud.workflow import State
from tests.committed_config import ROOT
from tests.test_api import CID, client
from tests.test_flow3 import SITE, pdf
from tools.reset_demo import DEMO_AES, reset


@pytest.fixture
def at_qc(tmp_path, monkeypatch) -> tuple[DataPaths, Runner, str]:
    """DEMO01-0001 signed by the site, its QC round and narrative draft ready, and the
    narrative completed from the template as the Safety Specialist would sign it."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    runner = Runner(paths)
    runner.run_once()
    store = runner.pipeline.store
    upload(store, CID, [("summary.pdf", pdf("DISCHARGE SUMMARY\nChest pain.")),
                        ("ecg.pdf", pdf("ECG REPORT\nST elevation."))], SITE)  # fmt: skip
    from tests.test_flow3 import to_qc_review

    return paths, runner, to_qc_review(runner, store, CID)


def test_the_quality_check_shows_checks_dossier_and_a_draft_to_review(at_qc):
    paths, _, _ = at_qc
    ss = client(paths, "ss.anna")
    qc = ss.get(f"/api/cases/{CID}/qc").json()
    assert qc["round"]["number"] == 1 and qc["checks"]
    assert all(c["result"] in ("Passed", "Failed", "Not sure") for c in qc["checks"])
    assert qc["suggestion"] is not None and qc["suggestion"]["ok"] is False  # AI is off
    review = qc["review"]
    assert review["narrative"] and review["options"] == ["pass", "query"]
    assert [c["value"] for c in review["codes"]] == [
        "missing_document", "wrong_patient", "wrong_event", "unreadable", "identifiers_left",
        "other"]  # fmt: skip
    assert qc["dossier"]["pages"] >= 3
    png = ss.get(f"/api/cases/{CID}/qc/dossier/page/1")
    assert png.headers["content-type"] == "image/png" and png.content[:4] == b"\x89PNG"
    assert ss.get(f"/api/cases/{CID}/qc/documents/0/page/1").content[:4] == b"\x89PNG"
    assert ss.get(f"/api/cases/{CID}/qc/dossier/page/99").status_code == 404


def test_only_the_safety_specialist_opens_or_signs_the_quality_check(at_qc):
    paths, _, _ = at_qc
    for user in ("site101.coord", "dm.dana", "cec.sofia"):
        c = client(paths, user)
        assert c.get(f"/api/cases/{CID}/qc").status_code in (403, 404), user
        assert c.get(f"/api/cases/{CID}/qc/dossier/page/1").status_code in (403, 404), user
        body = {"password": "demo", "narrative": "x"}
        assert c.post(f"/api/cases/{CID}/qc/pass", json=body).status_code in (403, 404), user


def test_an_edit_is_kept_unsigned_and_one_signature_covers_the_pass_and_narrative(at_qc):
    paths, runner, completed = at_qc
    store = runner.pipeline.store
    ss = client(paths, "ss.anna")
    assert ss.get(f"/api/cases/{CID}/qc").json()["review"]["blocked"] is False
    edited = completed + "\nNo further events."
    assert ss.post(f"/api/cases/{CID}/qc/narrative-draft", json={"text": edited}).status_code == 200
    again = ss.get(f"/api/cases/{CID}/qc").json()["review"]
    assert again["narrative"].strip() == edited.strip()  # a refresh starts from the edit
    assert store.state(CID).state == State.QC_REVIEW  # a draft never moves the case

    body = {"password": "nope", "narrative": edited, "reason": None}
    wrong = ss.post(f"/api/cases/{CID}/qc/pass", json=body)
    assert wrong.status_code == 403 and "Nothing was signed" in wrong.json()["detail"]
    body["password"] = "demo"
    ok = ss.post(f"/api/cases/{CID}/qc/pass", json=body)
    assert ok.status_code == 200, ok.text
    signed = [e for e in store.events(CID) if e["type"] == "quality_check.signed"]
    assert len(signed) == 1 and signed[0]["data"]["edited"] is True
    after = ss.get(f"/api/cases/{CID}/qc").json()
    assert after["review"] is None and after["narrative"]["kind"] == "signed"
    assert "No further events." in after["narrative"]["text"]


def test_a_site_query_goes_out_only_when_signed(at_qc):
    paths, runner, _ = at_qc
    store = runner.pipeline.store
    ss = client(paths, "ss.anna")
    draft = {"codes": ["missing_document"], "text": "Please send the angiography report."}
    assert ss.post(f"/api/cases/{CID}/qc/query-draft", json=draft).status_code == 200
    review = ss.get(f"/api/cases/{CID}/qc").json()["review"]
    assert review["preselect"] == "query" and review["query_codes"] == ["missing_document"]
    assert store.state(CID).state == State.QC_REVIEW  # an unsigned draft reaches nobody

    empty = ss.post(f"/api/cases/{CID}/qc/query", json={"password": "demo", "codes": [],
                                                        "text": "x"})  # fmt: skip
    assert empty.status_code == 409 and "reason" in empty.json()["detail"]
    sent = ss.post(f"/api/cases/{CID}/qc/query", json={"password": "demo", **draft})
    assert sent.status_code == 200 and store.state(CID).state == State.QUERY_OPEN
    qc = ss.get(f"/api/cases/{CID}/qc").json()
    assert qc["queries"][0]["text"] == draft["text"] and qc["narrative"]["kind"] == "kept"
    site = client(paths, "site101.coord").get(f"/api/cases/{CID}/documents").json()
    assert site["query"]["text"] == draft["text"]
