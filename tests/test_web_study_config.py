"""Study configuration in a real browser (P-69): the Database Programmer changes assignment,
AI and the EDC schedule tab by tab, sees the study ready to go live, publishes a version
with a reason and finds every change in the history; a site user reads the version in
force and cannot change it. Local only, as test_web_smoke; skipped when web/dist is not
built or Playwright's Chromium is not installed."""

from __future__ import annotations

import pytest

from adjud.api.app import WEB_DIST
from adjud.study_config import ConfigStore
from tests.test_ae_forms import demo, publish_generic  # noqa: F401 - fixture
from tests.test_web_forms import browser, sign_in  # noqa: F401 - fixture
from tests.test_web_smoke import serving

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist not built")


def save(page) -> None:
    page.get_by_role("button", name="Save to the draft").click()
    page.get_by_text("Draft saved.").wait_for()


def test_the_database_programmer_sets_up_and_publishes_a_version(demo, browser):  # noqa: F811
    publish_generic(demo)  # the AE form: the go-live check needs one
    with serving(demo) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dbp.omar")
        nav = page.get_by_role("navigation", name="Main")
        nav.get_by_role("link", name="Study configuration").click()
        page.get_by_role("heading", name="Study configuration").wait_for()

        page.get_by_role("tab", name="Qualification rules").click()
        assert page.get_by_label("Description").first.input_value() == "Serious adverse event"

        page.get_by_role("tab", name="Assignment").click()
        page.get_by_label("Automatic: in turn (round-robin)").check()
        save(page)
        page.get_by_role("tab", name="AI governance").click()
        page.get_by_label("Use AI in this study").check()
        page.get_by_label("Calls a month, whole study").fill("100")
        save(page)
        page.get_by_role("tab", name="EDC integration").click()
        page.get_by_label("Every few minutes").check()
        page.get_by_label("Every (minutes)").fill("15")
        save(page)

        page.get_by_role("tab", name="Go-live check").click()
        page.get_by_text("Ready to go live", exact=True).wait_for()
        page.get_by_label("Why this version").fill("Automatic assignment and AI for the pilot")
        page.get_by_role("button", name="Publish version 1").click()
        page.get_by_text("Version 1 is in force for new cases.").wait_for()

        page.get_by_role("tab", name="History").click()
        page.get_by_text(
            "assignment.strategy: manual → round_robin"
        ).first.wait_for()  # saved, published
        assert page.get_by_text("Why: Automatic assignment and AI for the pilot").is_visible()
        assert errors == []

    v1 = ConfigStore(demo, "DEMO01").published(1)
    assert v1 is not None and v1.by == "dbp.omar"
    assert (v1.config.assignment.strategy, v1.config.ai.enabled) == ("round_robin", True)
    assert (v1.config.ai.study_calls_per_month, v1.config.edc.every_minutes) == (100, 15)


def test_other_roles_read_the_version_in_force(demo, browser):  # noqa: F811
    store = ConfigStore(demo, "DEMO01")
    store.save_section("dbp.omar", "assignment", {"strategy": "least_loaded"})
    store.publish("dbp.omar", "Fewest open reviews first", [])
    store.save_section("dbp.omar", "assignment", {"strategy": "round_robin"})  # a draft only
    with serving(demo) as url:
        page = browser.new_page()
        sign_in(page, url, "site101.coord")
        page.get_by_role("navigation", name="Main").get_by_role(
            "link", name="Study configuration"
        ).click()
        page.get_by_text("the version in force (version 1)").wait_for()
        page.get_by_role("tab", name="Assignment").click()
        chosen = page.get_by_label("Automatic: fewest open reviews")
        assert chosen.is_checked() and chosen.is_disabled()  # the version in force, not the draft
        assert page.get_by_role("button", name="Save to the draft").count() == 0
        page.get_by_role("tab", name="Go-live check").click()
        assert page.get_by_role("button", name="Publish version 2").count() == 0
