"""Forms in a real browser (Nirav, 16 Dec 2026 review). One click on *Open the AE form*
shows the form: the case cover is tall, so the form opens below the fold and the page must
bring it into view. And every form is laid out as forms usually are: each question on the
left, its answer on the right, one row each; long text takes the whole width; on a narrow
screen the rows stack. Local only, as test_web_smoke; skipped when web/dist is not built or
Playwright's Chromium is not installed."""

from __future__ import annotations

import pytest

from adjud.api.app import WEB_DIST
from adjud.flow3 import current_round
from adjud.workflow import State
from tests.test_ae_forms import demo, publish_generic  # noqa: F401 - fixture
from tests.test_flow3 import answers
from tests.test_ui_flow3 import reviewing  # noqa: F401 - fixture
from tests.test_web_smoke import serving

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist not built")

CID = "DEMO01-0001"
LAPTOP = {"width": 1280, "height": 650}  # a laptop browser window, as in the review
STILL = "reduce"  # scroll at once (the app honours reduced motion), so the test needs no wait

PHONE = {"width": 390, "height": 800}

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


@pytest.mark.parametrize("start", ["", "/documents"])  # the AE form open already; a short tab
def test_one_click_on_open_the_ae_form_shows_the_form(demo, browser, start):  # noqa: F811
    publish_generic(demo)
    with serving(demo) as url:
        page = browser.new_page(viewport=LAPTOP, reduced_motion=STILL)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "dm.dana")
        page.goto(f"{url}/cases/{CID}{start}")
        page.get_by_role("button", name="Open the AE form").wait_for()
        assert page.evaluate("scrollY") == 0  # the case opens at its cover

        page.get_by_role("button", name="Open the AE form").click()  # once

        page.wait_for_url(f"**/cases/{CID}/ae_form")
        heading = page.get_by_role("tabpanel").get_by_role("heading", name="Adverse event", level=2)
        heading.wait_for()
        # the scroll follows the new tab's render: within moments, not on a second click
        page.wait_for_function(f"() => ({IN_VIEW})(document.querySelector('[role=tabpanel] h2'))",
                               timeout=2_000)  # fmt: skip
        assert page.get_by_role("textbox", name="Event term (as reported)").first.evaluate(IN_VIEW)
        assert errors == []


# Each question row of the form: where its label and its answer sit, by the browser's layout.
ROWS = """() => [...document.querySelectorAll('[role=tabpanel] .qa')].map(row => {
  const label = row.querySelector(':scope > label, :scope > .qa-label').getBoundingClientRect();
  const answer = [...row.children].find(c => !c.matches('.qa-label, .qa-help, .qa-error'))
                   .getBoundingClientRect();
  return {name: row.querySelector('.qa-label').textContent.trim(), wide: row.matches('.qa-wide'),
          labelRight: label.right, labelTop: label.top, labelBottom: label.bottom,
          answerLeft: answer.left, answerTop: answer.top};
})"""


def rows_of(browser, url: str, user: str, path: str, viewport: dict) -> list[dict]:
    page = browser.new_page(viewport=viewport)
    sign_in(page, url, user)
    page.goto(url + path)
    page.locator("[role=tabpanel] .qa").first.wait_for()
    rows = page.evaluate(ROWS)
    page.close()
    return rows


def assert_questions_left_answers_right(rows: list[dict]) -> None:
    side_by_side = [r for r in rows if not r["wide"]]
    assert side_by_side, "no question rows"
    for r in side_by_side:
        assert r["labelRight"] <= r["answerLeft"], f"{r['name']}: the answer is not right of it"
        assert abs(r["labelTop"] - r["answerTop"]) < 16, f"{r['name']}: not on one row"
    for r in rows:
        if r["wide"]:  # long text: label above, the answer across the width
            assert r["answerTop"] >= r["labelBottom"], r["name"]


def assert_stacked(rows: list[dict]) -> None:
    for r in rows:
        assert r["answerTop"] >= r["labelBottom"], f"{r['name']}: not stacked on a phone"


def test_the_ae_form_has_questions_left_and_answers_right(demo, browser):  # noqa: F811
    publish_generic(demo)
    with serving(demo) as url:
        path = f"/cases/{CID}/ae_form"
        rows = rows_of(browser, url, "dm.dana", path, LAPTOP)
        assert {"Event term (as reported)", "Serious?", "Seriousness criteria"} <= {
            r["name"].split(" from the EDC")[0].rstrip(" *") for r in rows
        }
        assert_questions_left_answers_right(rows)
        assert_stacked(rows_of(browser, url, "dm.dana", path, PHONE))


def test_the_adjudication_form_has_questions_left_and_answers_right(reviewing, browser):  # noqa: F811
    runner, _store, cid = reviewing
    with serving(runner.paths) as url:
        path = f"/cases/{cid}/review"
        assert_questions_left_answers_right(rows_of(browser, url, "adj.lindqvist", path, LAPTOP))
        assert_stacked(rows_of(browser, url, "adj.lindqvist", path, PHONE))


def test_the_committee_form_has_questions_left_and_answers_right(reviewing, browser):  # noqa: F811
    runner, store, cid = reviewing
    f3 = runner.flow3
    f3.sign_review(cid, current_round(store, cid).holders["1"], "demo", answers(mi_type="type_1"))
    f3.sign_review(cid, current_round(store, cid).holders["2"], "demo", answers(mi_type="type_2"))
    runner.run_case_steps()
    f3.sign_review(cid, current_round(store, cid).holders["3"], "demo", {"mi_type": "type_4"})
    runner.run_case_steps()
    assert store.state(cid).state == State.CEC_MEETING
    with serving(runner.paths) as url:
        path = f"/cases/{cid}/committee"
        rows = rows_of(browser, url, "cec.sofia", path, LAPTOP)
        names = [r["name"] for r in rows]
        assert any(n.startswith("Meeting date") for n in names), names
        assert any(n.startswith("Decision") for n in names), names
        assert_questions_left_answers_right(rows)
        assert_stacked(rows_of(browser, url, "cec.sofia", path, PHONE))
