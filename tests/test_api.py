"""The web app's API (P-61): demo sign-in, the one case gate, and blinding in the JSON
itself, not only on screen. Offline: TestClient, AI off, no Teams."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from adjud.api.app import PRODUCTION_REFUSED, create_app, refused_words
from adjud.paths import DataPaths
from adjud.review import ReviewRefused
from adjud.runner import Runner
from tests.committed_config import ROOT
from tests.test_flow3 import USERS, reviewing  # noqa: F401 - fixture
from tools.reset_demo import DEMO_AES, reset

CID = "DEMO01-0001"  # site 101


@pytest.fixture
def demo(tmp_path, monkeypatch) -> DataPaths:
    """The short demo, imported: three cases waiting for documents."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config").symlink_to(ROOT / "data" / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    Runner(paths).run_once()
    return paths


def client(paths: DataPaths, user: str | None = None, **kw) -> TestClient:
    c = TestClient(create_app(paths, env={}, **kw))
    if user:
        r = c.post("/api/session", json={"user_id": user, "password": "demo"})
        assert r.status_code == 200, r.text
    return c


def test_demo_sign_in_refuses_to_start_in_production(demo):
    with pytest.raises(RuntimeError, match="APP_ENV=production"):
        create_app(demo, env={"APP_ENV": "production"})
    assert "single sign-on" in PRODUCTION_REFUSED


def test_sign_in_and_sign_out(demo):
    c = client(demo)
    assert c.get("/api/tasks").status_code == 401
    people = c.get("/api/session/people").json()["people"]
    assert {p["role"] for p in people} >= {"site", "data_manager", "adjudicator"}
    assert all("password_hash" not in p and "teams_user_id" not in p for p in people)
    wrong = c.post("/api/session", json={"user_id": "site101.coord", "password": "nope"})
    assert wrong.status_code == 401 and "demo" in wrong.json()["detail"]

    ok = c.post("/api/session", json={"user_id": "site101.coord", "password": "demo"})
    assert ok.json()["person"]["site_name"]
    assert c.get("/api/session").json()["pages"] == ["documents", "record"]
    assert c.delete("/api/session").status_code == 200
    assert c.get("/api/session").status_code == 401


def test_a_site_sees_only_its_own_cases(demo):
    own = client(demo, "site101.coord")
    ids = [c["id"] for c in own.get("/api/cases").json()["cases"]]
    assert CID in ids
    head = own.get(f"/api/cases/{CID}").json()
    assert head["action"] == {"tab": "documents", "label": "Upload documents"}
    assert [t["key"] for t in head["tabs"]] == ["documents", "record"]
    assert [t["words"] for t in own.get("/api/tasks").json()["tasks"] if t["case_id"] == CID] == [
        "Upload the documents"
    ]

    other = client(demo, "site102.coord")
    assert CID not in [c["id"] for c in other.get("/api/cases").json()["cases"]]
    for path in ("", "/timeline"):
        assert other.get(f"/api/cases/{CID}{path}").status_code == 404


def test_the_timeline_reads_in_words_and_checks_the_seal(demo):
    body = client(demo, "dm.dana").get(f"/api/cases/{CID}/timeline").json()
    assert body["intact"] is True and body["records"] >= len(body["entries"]) > 0
    assert body["entries"][0]["what"] == "Case created"
    assert not any(e["what"].startswith(("case.", "notification.")) for e in body["entries"])


def test_flows_3_and_4_are_blinded_in_the_json_a_site_gets(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    site = client(runner.paths, "site101.coord")
    raw = site.get(f"/api/cases/{cid}").text + site.get(f"/api/cases/{cid}/timeline").text
    raw += site.get("/api/cases").text + site.get("/api/tasks").text
    for word in (
        "Adjudicator A",
        "Adjudicator B",
        "Adjudicator C",
        "Reviews assigned",
        "ADJ_REVIEW",
        "Adjudicator",
    ):
        assert word not in raw
    head = site.get(f"/api/cases/{cid}").json()
    assert head["facts"][0]["value"] == "With adjudication"
    assert head["study"] == "DEMO01"
    assert head["rail"]["steps"][head["rail"]["now"]] == "Adjudication"


def test_an_adjudicator_sees_only_assigned_cases_and_no_one_elses_notices(reviewing):  # noqa: F811
    runner, store, cid = reviewing
    from adjud.flow3 import current_round

    holders = current_round(store, cid).holders
    free = next(a for a in ("adj.okafor", "adj.lindqvist", "adj.reyes")
                if a not in holders.values())  # fmt: skip
    outsider = client(runner.paths, free)
    if not USERS[free].get("chair"):  # the Chair also sees committee cases
        assert outsider.get(f"/api/cases/{cid}").status_code == 404

    a1 = client(runner.paths, holders["1"])
    head = a1.get(f"/api/cases/{cid}").json()
    assert head["action"]["tab"] == "review"
    entries = a1.get(f"/api/cases/{cid}/timeline").json()["entries"]
    assert any(e["what"] == "Reviews assigned" for e in entries)


def test_old_links_open_the_web_app(demo, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    c = client(demo, web_dist=dist)
    assert c.get("/documents?role=site&case=DEMO01-0001").text == "<div id=root></div>"
    assert c.get("/assets/app.js").text == "console.log(1)"
    assert c.get("/../pyproject.toml").text == "<div id=root></div>"
    assert c.get("/api/nothing").status_code == 404


def test_a_refusal_that_starts_with_a_file_name_keeps_the_name_as_it_is():
    """The site removes a file by the name the refusal gives (F-010)."""
    assert refused_words(ReviewRefused("ct_head.dcm has not been processed yet")) == (
        "ct_head.dcm has not been processed yet"
    )
    assert refused_words(ReviewRefused("the case has moved on")) == "The case has moved on"
