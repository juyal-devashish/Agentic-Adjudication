"""The Data Manager's dashboard in a real browser: reached from the Data Manager's menu, its
charts drawn, and a stuck case opened with one click. Other roles have no menu entry and
are told the page is not for them. Local only, as test_web_smoke; skipped when web/dist is
not built or Playwright's Chromium is not installed."""

from __future__ import annotations

import pytest

from adjud.api.app import WEB_DIST
from tests.committed_config import copy_config
from tests.test_ae_forms import demo  # noqa: F401 - fixture
from tests.test_web_forms import browser, sign_in  # noqa: F401 - fixture
from tests.test_web_smoke import serving

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist not built")


def test_the_data_manager_opens_a_stuck_case_from_the_dashboard(demo, browser):  # noqa: F811
    with serving(demo) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dm.dana")
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Dashboard").click()
        page.get_by_role("heading", name="Cases by stage").wait_for()
        assert (
            page.locator(".kpi").filter(has_text="Total cases").locator(".kpi-value").inner_text()
            == "3"
        )
        assert page.locator(".recharts-bar-rectangle").count() > 0  # the chart is drawn
        assert page.get_by_text(
            "No open case has been in its stage for more than 7 days"
        ).is_visible()

        page.get_by_label("Stuck after (days)").fill("0")  # every open case counts as stuck
        page.get_by_role("link", name="DEMO01-0002").click()  # one click

        page.wait_for_url("**/cases/DEMO01-0002")
        page.get_by_role("heading", name="DEMO01-0002", level=1).wait_for()
        assert errors == []


@pytest.mark.parametrize("user", ["ss.anna", "admin.lena"])
def test_other_roles_have_no_dashboard(demo, browser, user):  # noqa: F811
    with serving(demo) as url:
        page = browser.new_page()
        sign_in(page, url, user)
        nav = page.get_by_role("navigation", name="Main")
        assert nav.get_by_role("link", name="Dashboard").count() == 0
        page.goto(f"{url}/dashboard")
        page.get_by_text("The dashboard is for the Data Manager.").wait_for()
        assert page.locator(".kpi").count() == 0


@pytest.fixture
def two_studies(tmp_path, monkeypatch):
    """The short demo, and CARD02 with the same Data Manager and one imported case."""

    from adjud.paths import DataPaths
    from adjud.runner import Runner
    from tests.test_studies import DETAILS, NEW, import_one
    from tools.reset_demo import DEMO_AES, reset

    data = tmp_path / "data"
    copy_config(data / "config")
    monkeypatch.setenv("ADJUD_DATA_DIR", str(data))
    paths = DataPaths(data)
    reset(paths, preload=True, only=DEMO_AES)
    Runner(paths).run_once()
    from tests.test_api import client

    dbp = client(paths, "dbp.omar")  # the Database Programmer creates studies (P-74)
    r = dbp.post("/api/studies", json={"id": NEW, **DETAILS, "settings_from": "DEMO01"})
    assert r.status_code == 200, r.text
    for member in ({"user": "dm.dana", "role": "data_manager"},
                   {"user": "admin.lena", "role": "data_manager"}):  # fmt: skip
        assert dbp.post(f"/api/studies/{NEW}/members", json=member).status_code == 200
    import_one(paths)
    return paths


def test_a_stuck_case_of_another_study_opens_in_its_own_study(two_studies, browser):  # noqa: F811
    with serving(two_studies) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dm.dana")
        if page.url.endswith("/studies"):  # in two studies: choose the Demo Study first
            page.get_by_role("button", name="Work in this study").first.click()
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Dashboard").click()
        page.get_by_role("heading", name="Cases by stage").wait_for()
        assert (
            page.locator(".kpi").filter(has_text="Total cases").locator(".kpi-value").inner_text()
            == "4"
        )
        page.get_by_label("Stuck after (days)").fill("0")
        page.get_by_role("link", name="CARD02-0001").click()

        page.wait_for_url("**/cases/CARD02-0001")
        page.get_by_role("heading", name="CARD02-0001", level=1).wait_for()
        top = page.locator(".mantine-AppShell-header")
        assert "Cardio Outcomes Study (CARD02)" in top.inner_text()  # the header names its study
        assert errors == []
