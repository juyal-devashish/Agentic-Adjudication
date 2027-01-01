"""Study configuration in a real browser (P-69): the Database Programmer changes assignment,
AI and the EDC schedule tab by tab, sees the study ready to go live, submits a version
with a reason, the Admin approves it (CFG-02, P-74) and every change is in the
history; a site user reads the version in force and cannot change it. Local only, as
test_web_smoke; skipped when web/dist is not built or Playwright's Chromium is not installed."""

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
        page.get_by_role("button", name="Submit version 1 for approval").click()
        page.get_by_text("Version 1 is waiting for approval").first.wait_for()
        page.get_by_text("A second person with set-up rights approves it: not you").wait_for()
        assert page.get_by_role("button", name="Approve version 1").count() == 0

        second = browser.new_page(viewport={"width": 1280, "height": 900})  # CFG-02, P-75
        second.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(second, url, "dbp.tomas")
        second.get_by_role("navigation", name="Main").get_by_role(
            "link", name="Study configuration"
        ).click()
        second.get_by_role("tab", name="Go-live check").click()
        second.get_by_role("button", name="Approve version 1").click()
        second.get_by_text("Version 1 approved: in force now.").wait_for()

        page.reload()
        page.get_by_role("tab", name="History").click()
        page.get_by_text(
            "assignment.strategy: manual → round_robin"
        ).first.wait_for()  # saved, published
        why = page.get_by_text("Why: Automatic assignment and AI for the pilot")
        assert why.count() == 2  # on the submission and on the approval
        assert errors == []

    v1 = ConfigStore(demo, "DEMO01").published(1)
    assert v1 is not None and (v1.by, v1.approved_by) == ("dbp.omar", "dbp.tomas")
    assert (v1.config.assignment.strategy, v1.config.ai.enabled) == ("round_robin", True)
    assert (v1.config.ai.study_calls_per_month, v1.config.edc.every_minutes) == (100, 15)


@pytest.mark.parametrize("user", ["site101.coord", "dm.dana", "admin.lena"])
def test_only_the_database_programmer_has_study_configuration(demo, browser, user):  # noqa: F811
    """P-75: no Study configuration link for anyone else, and the page itself refuses."""
    with serving(demo) as url:
        page = browser.new_page()
        sign_in(page, url, user)
        nav = page.get_by_role("navigation", name="Main")
        nav.get_by_role("link", name="Reports").wait_for()
        assert nav.get_by_role("link", name="Study configuration").count() == 0
        page.goto(f"{url}/setup")
        if user == "admin.lena":  # in no study: back to the admin area
            page.get_by_role("heading", name="Admin", level=1).wait_for()
        else:
            page.get_by_text("This step is for the Database Programmer.").wait_for()
        assert page.get_by_role("button", name="Save to the draft").count() == 0


def pick(page, label, option: str, nth: int = -1) -> None:
    """Choose an option in a Mantine Select or MultiSelect, found by its label."""
    field = page.get_by_role("textbox", name=label, exact=True).nth(nth)
    wrapper = field.locator("xpath=ancestor::div[contains(@class, 'MultiSelect-input')]")
    (wrapper if wrapper.count() else field).click()  # a MultiSelect takes clicks on its box
    page.get_by_role("option", name=option, exact=True).click()
    page.keyboard.press("Escape")


def test_the_editors_write_rules_steps_pools_and_field_mappings(demo, browser):  # noqa: F811
    publish_generic(demo)  # its variables are what EDC fields map to
    with serving(demo) as url:
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dbp.omar")
        page.goto(f"{url}/setup")
        page.get_by_role("heading", name="Study configuration").wait_for()

        page.get_by_role("tab", name="Qualification rules").click()
        page.get_by_role("button", name="Add a condition").last.click()  # top level
        page.get_by_label("Description").nth(-1).fill("Site 101 only")
        pick(page, "Field", "Site")
        page.get_by_label("Value").nth(-1).fill("101")
        save(page)

        page.get_by_role("tab", name="Flow steps").click()
        page.get_by_label("Chair's signature on the outcome on").uncheck()
        save(page)

        page.get_by_role("tab", name="Assignment").click()
        page.get_by_label("Automatic: by site or country pool").check()
        page.get_by_role("button", name="Add a pool").click()
        pick(page, "Sites", "101")
        pick(page, "Adjudicators", "Adjudicator A")
        pick(page, "Adjudicators", "Adjudicator B")
        save(page)

        page.get_by_role("tab", name="EDC integration").click()
        page.get_by_role("button", name="Map a field").click()
        page.get_by_label("EDC field").fill("EVENT_TERM")
        pick(page, "AE form variable", "AETERM: Event term (as reported)")
        save(page)
        assert errors == []

    draft, changed = ConfigStore(demo, "DEMO01").draft()
    assert changed
    added = draft.qualification.rules[-1]
    assert (added["description"], added["field"], added["equals"]) == (
        "Site 101 only",
        "site_id",
        "101",
    )
    assert draft.flow.step("chair_signature").on is False
    [pool] = draft.assignment.pools
    assert (pool.sites, pool.adjudicators) == (["101"], ["adj.okafor", "adj.lindqvist"])
    assert draft.edc.field_map == {"EVENT_TERM": "AETERM"}


def test_the_admin_manages_people_and_the_database_programmer_changes_a_role(demo, browser):  # noqa: F811
    """P-75: the Admin lands on the admin area (people with their access levels, every
    study with its members), edits a person and adds one, and changes no role; the
    Database Programmer changes a member's role on the study's members page."""
    from adjud.studies import StudyStore, identities

    with serving(demo) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "admin.lena")
        page.get_by_role("heading", name="Admin", level=1).wait_for()
        nav = page.get_by_role("navigation", name="Main")
        assert [nav.get_by_role("link").nth(i).inner_text() for i in range(2)] == [
            "Admin", "Reports"]  # fmt: skip
        assert nav.get_by_role("link", name="Study configuration").count() == 0
        page.get_by_role("heading", name="Demo Study (DEMO01): Active").wait_for()
        assert page.get_by_role("button", name="Change role").count() == 0

        row = page.get_by_role("row").filter(has_text="cec.sofia")
        row.get_by_role("button", name="Edit").click()
        page.get_by_label("E-mail").fill("not an address")
        page.get_by_role("button", name="Save").click()
        page.get_by_text("Enter an e-mail address such as name@example.com").wait_for()
        page.get_by_label("Name").fill("Sofia CEC")
        page.get_by_label("E-mail").fill("sofia.cec@techobserver.com")
        page.get_by_role("dialog").get_by_label("Access level").click()
        page.get_by_role("option", name="Viewer").click()
        page.get_by_role("button", name="Save").click()
        page.get_by_text("Saved.").wait_for()

        page.get_by_role("button", name="Add a person").click()
        page.get_by_label("User ID").fill("dm.kim")
        page.get_by_label("Name").fill("Kim Data")
        page.get_by_label("E-mail").fill("kim.data@techobserver.com")
        page.get_by_role("button", name="Add person").click()
        page.get_by_text("Kim Data added.").wait_for()
        page.get_by_text("Added Kim Data (dm.kim) to the tool with Study editor access").wait_for()

        dbp = browser.new_page(viewport={"width": 1280, "height": 900})
        dbp.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(dbp, url, "dbp.omar")
        dbp.get_by_role("navigation", name="Main").get_by_role("link", name="Study members").click()
        row = dbp.get_by_role("row").filter(has_text="ss.anna")
        row.get_by_role("button", name="Change role").click()
        dbp.get_by_role("dialog").get_by_label("Role in this study").click()
        dbp.get_by_role("option", name="CEC Coordinator").click()
        dbp.get_by_role("dialog").get_by_role("button", name="Change role").click()
        dbp.get_by_text("Role changed.").wait_for()
        dbp.get_by_text(
            "Changed Safety Specialist from Safety Specialist to CEC Coordinator"
        ).wait_for()
        assert errors == []

    sofia = next(u for u in identities(demo.config) if u["id"] == "cec.sofia")
    assert (sofia["name"], sofia["email"], sofia["access"]) == (
        "Sofia CEC", "sofia.cec@techobserver.com", "viewer")  # fmt: skip
    assert StudyStore(demo).members("DEMO01")["ss.anna"].role == "cec_coordinator"


def test_a_double_clicked_save_in_the_admin_writes_one_change(demo, browser):  # noqa: F811
    """D-19: Save is ignored while the first click is still being saved."""
    from adjud.studies import StudyStore

    with serving(demo) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        sign_in(page, url, "admin.lena")
        sent: list[str] = []
        page.on("request", lambda r: sent.append(r.url) if r.method == "PATCH" else None)
        row = page.get_by_role("row").filter(has_text="ss.anna")
        row.get_by_role("button", name="Edit").click()
        page.get_by_label("Name").fill("Anna Doppelklick")
        page.get_by_role("button", name="Save").dblclick()
        page.get_by_text("Saved.").wait_for()
        page.wait_for_timeout(500)  # the second request, if one was sent, has landed
        assert page.get_by_role("dialog").count() == 0
        assert len(sent) == 1, sent
    updates = [r for r in StudyStore(demo).entries() if r["type"] == "person.updated"]
    assert len(updates) == 1, updates


def test_a_form_builder_link_opened_by_another_role_says_whose_it_is(demo, browser):  # noqa: F811
    """D-03: the builder refused by the API showed "Loading the form" for ever."""
    with serving(demo) as url:
        page = browser.new_page()
        sign_in(page, url, "dm.dana")
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Reports").wait_for()
        page.goto(f"{url}/forms/adverse_event_demo01")
        page.get_by_text("This step is for the Database Programmer.").wait_for(timeout=10_000)
