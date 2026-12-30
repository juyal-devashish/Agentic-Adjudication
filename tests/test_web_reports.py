"""The Reports tab in a browser (P-75): every role has it, and a download is the .xlsx the
API names. Skipped where the web app is not built or no browser is installed."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from openpyxl import load_workbook

from adjud.api.app import WEB_DIST
from tests.test_ae_forms import demo  # noqa: F401 - fixture
from tests.test_web_forms import browser, sign_in  # noqa: F401 - fixture
from tests.test_web_smoke import serving

pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web not built")


def test_a_site_downloads_its_master_tracker_from_the_reports_tab(demo, browser):  # noqa: F811
    with serving(demo) as url:
        page = browser.new_page(accept_downloads=True)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, url, "site101.coord")
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Reports").click()
        page.get_by_role("heading", name="Reports", level=1).wait_for()
        row = page.get_by_role("row").filter(has_text="Master Tracker")
        assert page.get_by_role("row").filter(has_text="Audit Log").count() == 0
        with page.expect_download() as got:
            row.get_by_role("link", name="Download .xlsx").click()
        d = got.value
        today = datetime.now(UTC).date().isoformat()
        assert d.suggested_filename == f"DEMO01_Master Tracker_{today}.xlsx"
        sheet = load_workbook(io.BytesIO(open(d.path(), "rb").read())).active  # noqa: SIM115
        rows = list(sheet.iter_rows(values_only=True))
        assert rows[0][0] == "Site Number" and {r[0] for r in rows[1:]} == {"101"}
        page.get_by_text("User Timing: The tool does not record").wait_for()
        assert errors == []
