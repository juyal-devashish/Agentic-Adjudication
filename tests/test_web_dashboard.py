"""The Data Manager's dashboard in a real browser: reached from the Data Manager's menu, its
charts drawn, and a stuck case opened with one click. Other roles have no menu entry and
are told the page is not for them. Local only, as test_web_smoke; skipped when web/dist is
not built or Playwright's Chromium is not installed."""

from __future__ import annotations

import pytest

from adjud.api.app import WEB_DIST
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
