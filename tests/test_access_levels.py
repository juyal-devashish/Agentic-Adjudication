"""Access levels and the tool's Admin (plan P-75; Nirav Darji, 30 Dec 2026).

The Admin gives each person an access level: a study manager creates studies and edits
their details, a study editor works inside a study, a viewer only reads. The level caps
the study role, server-side: a viewer is refused every change by the API, whichever route,
and gets no acting tool from the Agent. Offline: the app in-process, synthetic people."""

from __future__ import annotations

from adjud.agent.tools import WRITES, agent_toolbox
from adjud.agent.workspace import Workspace
from adjud.api.access import READ_ONLY
from adjud.studies import LEGACY_STUDY, StudyStore
from tests.test_api import client
from tests.test_studies import DETAILS, NEW, demo  # noqa: F401 - the fixture

ADMIN, DBP, SECOND_DBP, DM, VIEWER = (
    "admin.lena", "dbp.omar", "dbp.tomas", "dm.dana", "dm.viewer")  # fmt: skip


def test_a_viewer_reads_but_every_change_is_refused_by_the_api(demo):  # noqa: F811
    viewer = client(demo, VIEWER)
    me = viewer.get("/api/session").json()
    assert (me["person"]["role"], me["person"]["access_words"]) == ("data_manager", "Viewer")
    # reads what the role reads
    assert viewer.get("/api/cases").status_code == 200
    assert viewer.get("/api/import").status_code == 200
    assert viewer.get("/api/dashboard").status_code == 200
    # every change is refused, whichever route: the gate is on every router
    for method, url, kw in (
        ("post", "/api/import/file", {"files": {"file": ("a.csv", b"x", "text/csv")}}),
        ("post", "/api/import/queued", {}),
        ("post", "/api/import/pull", {}),
        ("post", f"/api/cases/{LEGACY_STUDY}-0001/ae-form", {"json": {"answers": {}}}),
        ("patch", f"/api/studies/{LEGACY_STUDY}", {"json": {"status": "closed"}}),
        ("post", "/api/forms", {"json": {"form_id": "x", "template": "ae_generic"}}),
        ("put", "/api/study-config/ai", {"json": {"body": {"enabled": False}}}),
    ):
        r = getattr(viewer, method)(url, **kw)
        assert r.status_code == 403 and r.json()["detail"] == READ_ONLY, (url, r.text)
    # choosing a study and signing out are not changes
    assert viewer.post(f"/api/studies/{LEGACY_STUDY}/open").status_code == 200
    assert viewer.delete("/api/session").status_code == 200
    # the same Data Manager role as an editor gets past the gate
    assert client(demo, DM).post("/api/import/queued").status_code != 403


def test_a_viewer_gets_no_acting_tool_from_the_agent(demo):  # noqa: F811
    ws = Workspace(demo, LEGACY_STUDY)
    names = ws.people.by_id
    editor = {t.name for t in agent_toolbox(ws, names[DM]).tools}
    viewer = {t.name for t in agent_toolbox(ws, names[VIEWER]).tools}
    assert {"import_waiting_files", "pull_from_edc"} <= editor
    assert viewer == editor - WRITES and "waiting_files" in viewer


def test_creating_or_renaming_a_study_needs_the_study_manager_level(demo):  # noqa: F811
    body = {"id": NEW, **DETAILS, "settings_from": LEGACY_STUDY}
    admin = client(demo, ADMIN)
    # a Database Programmer who is a study editor sets a study up but creates none
    r = admin.patch(f"/api/people/{SECOND_DBP}", json={"access": "editor"})
    assert r.status_code == 200, r.text
    second = client(demo, SECOND_DBP)
    assert second.get("/api/session").json()["may_create_study"] is False
    r = second.post("/api/studies", json=body)
    assert r.status_code == 409 and "study manager" in r.json()["detail"]
    r = second.patch(f"/api/studies/{LEGACY_STUDY}", json={"status": "closed"})
    assert r.status_code == 409 and "study manager" in r.json()["detail"]
    assert second.get(f"/api/studies/{LEGACY_STUDY}/setup").status_code == 200  # members
    # a study manager does both
    dbp = client(demo, DBP)
    assert dbp.get("/api/session").json()["may_create_study"] is True
    assert dbp.post("/api/studies", json=body).status_code == 200
    assert dbp.patch(f"/api/studies/{NEW}", json={"status": "active"}).status_code == 200
    # the level change is in the register, by the Admin
    last = [r for r in StudyStore(demo).entries() if r["type"] == "person.updated"][-1]
    change = {"person": SECOND_DBP, "changes": {"access": ["study_manager", "editor"]}}
    assert (last["actor"], last["data"]) == (ADMIN, change)


def test_the_admin_opens_no_study_and_no_study_configuration(demo):  # noqa: F811
    admin = client(demo, ADMIN)
    assert admin.get("/api/people").status_code == 200
    for url in (
        "/api/study-config",
        "/api/study-config/audit",
        "/api/cases",
        "/api/tasks",
        f"/api/studies/{LEGACY_STUDY}/setup",
        "/api/forms",
        "/api/dashboard",
    ):
        assert admin.get(url).status_code == 403, url
    assert admin.post(f"/api/studies/{LEGACY_STUDY}/open").status_code == 404
