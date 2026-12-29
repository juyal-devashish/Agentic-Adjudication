"""The web app starts on its defaults when .env leaves ADJUD_WEB_PORT and ADJUD_WEB_HOST empty,
as a .env copied from .env.example does."""

from __future__ import annotations

import sys
import types

import pytest

from adjud.api import app as web


def test_empty_port_and_host_mean_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}
    fake = types.SimpleNamespace(run=lambda app, host, port: seen.update(host=host, port=port))
    monkeypatch.setitem(sys.modules, "uvicorn", fake)
    monkeypatch.setattr(web, "create_app", lambda: object())
    monkeypatch.setenv("ADJUD_WEB_PORT", "")
    monkeypatch.setenv("ADJUD_WEB_HOST", "")
    web.main()
    assert seen == {"host": "0.0.0.0", "port": 8000}  # noqa: S104
