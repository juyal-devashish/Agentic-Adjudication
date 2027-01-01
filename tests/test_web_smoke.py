"""The built web app in a real browser (P-61): every demo role signs in, sees its tasks,
its cases and a case screen, and signs out, with no script error. Local only: the API runs
in this process on 127.0.0.1; nothing calls the network. Skipped when web/dist is not
built (cd web && npm run build) or Playwright's Chromium is not installed."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import uvicorn

from adjud.api.app import WEB_DIST, create_app
from tests.test_api import CID, demo  # noqa: F401 - fixture

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist not built")

ROLES = [  # (person to choose, words on their case screen)
    ("Data Manager", "Waiting for Larkfield General Hospital to upload documents."),
    ("Site user 101", "Upload the requested documents"),
    ("Safety Specialist", "Waiting for Larkfield General Hospital to upload documents."),
    ("CEC Coordinator", None),
    ("Adjudicator B", None),
]


@contextmanager
def serving(paths) -> Iterator[str]:
    """The web app and its API on a free local port, for a browser test."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = uvicorn.Config(create_app(paths, env={}), host="127.0.0.1", port=port,
                            log_level="warning")  # fmt: skip
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.should_exit = True
        thread.join(5)


@pytest.fixture
def server(demo):  # noqa: F811
    with serving(demo) as url:
        yield url


def test_every_role_signs_in_and_opens_its_screens(server):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - no browser installed here
            pytest.skip(f"Chromium not available: {exc}")
        for person, words in ROLES:
            page = browser.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.goto(f"{server}/documents?role=site&case={CID}")  # an e-mail link, signed out
            page.wait_for_url("**/signin**")
            page.get_by_text(person, exact=True).click()
            page.get_by_label("Password").fill("demo")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_load_state("networkidle")
            assert page.get_by_text("Synthetic data only").first.is_visible()
            if words:  # the link opens the case for those who may see it
                page.get_by_text(words).first.wait_for(timeout=10_000)
            page.goto(f"{server}/tasks")
            page.get_by_role("heading", name="My tasks").wait_for()
            page.get_by_role("link", name="Cases").or_(
                page.get_by_role("link", name="My cases")
            ).click()
            page.wait_for_load_state("networkidle")
            page.get_by_role("button", name="Sign out").click()
            page.wait_for_url("**/signin**")
            assert errors == [], (person, errors)
            page.close()
        browser.close()


def test_after_the_session_expires_one_sign_in_returns_to_the_page(server):
    """Several requests fail with 401 at once when a session ends: the sign-in page must
    keep the page the person was on, not wrap its own address in ?next= (QA F-013)."""
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - no browser installed here
            pytest.skip(f"Chromium not available: {exc}")
        page = browser.new_page()
        page.goto(f"{server}/signin")
        page.get_by_text("Data Manager", exact=True).click()
        page.get_by_label("Password").fill("demo")
        page.get_by_role("button", name="Sign in").click()
        page.wait_for_load_state("networkidle")
        page.goto(f"{server}/cases/{CID}")
        page.wait_for_load_state("networkidle")
        page.context.clear_cookies()  # the session has ended
        case_record = page.get_by_role("tab", name="Case record")
        case_record.or_(page.get_by_role("link", name="Case record")).first.click()
        page.wait_for_url("**/signin**")
        page.wait_for_load_state("networkidle")
        assert "signin" not in page.url.split("next=", 1)[-1], page.url
        page.get_by_text("Data Manager", exact=True).click()
        page.get_by_label("Password").fill("demo")
        page.get_by_role("button", name="Sign in").click()
        page.wait_for_url(f"**/cases/{CID}/record", timeout=10_000)
        browser.close()
