"""Forms in a real browser (Nirav, 16 Dec 2026 review). One click on *Open the AE form*
shows the form: the case cover is tall, so the form opens below the fold and the page must
bring it into view. Local only, as test_web_smoke; skipped when web/dist is not built or
Playwright's Chromium is not installed."""

from __future__ import annotations

import pytest

from adjud.api.app import WEB_DIST
from tests.test_ae_forms import demo, publish_generic  # noqa: F401 - fixture
from tests.test_web_smoke import serving

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist not built")

CID = "DEMO01-0001"
LAPTOP = {"width": 1280, "height": 650}  # a laptop browser window, as in the review
STILL = "reduce"  # scroll at once (the app honours reduced motion), so the test needs no wait

IN_VIEW = """el => { const r = el.getBoundingClientRect();
                     return r.top >= 0 && r.bottom <= window.innerHeight; }"""


@pytest.fixture
def browser():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - no browser installed here
            pytest.skip(f"Chromium not available: {exc}")
        yield b
        b.close()


def sign_in(page, url: str, user: str) -> None:
    page.goto(f"{url}/signin?user={user}")
    page.get_by_label("Password").fill("demo")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_load_state("networkidle")


def test_one_click_on_open_the_ae_form_shows_the_form(demo, browser):  # noqa: F811
    publish_generic(demo)
    with serving(demo) as url:
        page = browser.new_page(viewport=LAPTOP, reduced_motion=STILL)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dm.dana")
        page.goto(f"{url}/cases/{CID}")
        heading = page.get_by_role("tabpanel").get_by_role("heading", name="Adverse event", level=2)
        heading.wait_for()
        assert not heading.evaluate(IN_VIEW), "the form should start below the case cover"

        page.get_by_role("button", name="Open the AE form").click()  # once

        page.wait_for_url(f"**/cases/{CID}/ae_form")
        assert heading.evaluate(IN_VIEW)
        assert page.get_by_role("textbox", name="Event term (as reported)").first.evaluate(IN_VIEW)
        assert errors == []

