"""The web app's server: the API under /api and the built React app (web/dist) for every
other path, so a link such as /documents?case=DEMO01-0001 from Teams or e-mail opens the
right screen.

    uv run python -m adjud.api            # http://localhost:8000

Demo sign-in (pick a synthetic person, password "demo"): it refuses to start when
APP_ENV=production. The session cookie is signed with ADJUD_SESSION_SECRET, or with a
random key made at start-up (everyone signs in again after a restart)."""

from __future__ import annotations

import logging
import os
import re
import secrets
from collections.abc import Mapping
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from adjud.api.access import writes_allowed
from adjud.api.services import Platform
from adjud.documents import DeidBusy
from adjud.edc_pull import EdcRefused
from adjud.events import Clock, utc_now
from adjud.flow2 import Flow2Refused
from adjud.flow3 import Flow3Refused
from adjud.flow4 import Flow4Refused
from adjud.form_store import FormRefused
from adjud.paths import DataPaths
from adjud.review import ReviewRefused
from adjud.signatures import SignatureRefused
from adjud.studies import StudyRefused
from adjud.study_config import ConfigRefused
from adjud.workflow import TransitionRefused

log = logging.getLogger("adjud.api")

FILE_NAME = re.compile(r"\S+\.[A-Za-z0-9]{1,5}(\s|$)")  # a leading word like "ct_head.dcm"
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
PRODUCTION_REFUSED = (
    "The web app's demo sign-in must not run with APP_ENV=production: it lets anyone pick a "
    "synthetic person. Production needs single sign-on (Entra ID) first."
)

# A refused step says why, in the workflow's own words; the screen shows it as is.
REFUSALS: dict[type[Exception], int] = {
    SignatureRefused: 403,
    Flow2Refused: 409,
    Flow3Refused: 409,
    Flow4Refused: 409,
    ReviewRefused: 409,
    TransitionRefused: 409,
    DeidBusy: 409,
    FormRefused: 409,
    StudyRefused: 409,
    ConfigRefused: 409,
    EdcRefused: 409,
}


def refused_words(exc: Exception) -> str:
    text = str(exc)
    if isinstance(exc, SignatureRefused):
        return {"wrong password": "That password does not match. Nothing was signed.",
                "enter your password": "Enter your password to sign."}.get(text, text)  # fmt: skip
    if isinstance(exc, TransitionRefused):
        return "The case has moved on since this screen opened. Reload to see where it is now."
    if FILE_NAME.match(text):  # "ct_head.dcm has ...": a capital would name another file
        return text
    return text[:1].upper() + text[1:]


def create_app(
    paths: DataPaths | None = None,
    *,
    env: Mapping[str, str] | None = None,
    web_dist: Path | None = WEB_DIST,
    clock: Clock = utc_now,
) -> FastAPI:
    env = os.environ if env is None else env
    if env.get("APP_ENV", "").strip().lower() == "production":
        raise RuntimeError(PRODUCTION_REFUSED)
    paths = paths or DataPaths.from_env()
    base = (env.get("APP_BASE_URL") or "http://localhost:8000").rstrip("/")

    app = FastAPI(title="Adjudication (demo)", docs_url=None, redoc_url=None)
    app.state.platform = Platform(paths, base_url=base)  # every study (P-67)
    app.state.clock = clock  # when a report is downloaded (its file name, P-75)
    secret = env.get("ADJUD_SESSION_SECRET") or secrets.token_urlsafe(32)
    app.add_middleware(SessionMiddleware, secret_key=secret, session_cookie="adjud_session",
                       same_site="lax", https_only=False, max_age=12 * 3600)  # fmt: skip

    for exc_type, status in REFUSALS.items():

        def handler(_req: Request, exc: Exception, status: int = status) -> JSONResponse:
            return JSONResponse({"detail": refused_words(exc)}, status_code=status)

        app.add_exception_handler(exc_type, handler)

    from adjud.api import (
        routes_config,
        routes_core,
        routes_dashboard,
        routes_flow1,
        routes_flow2,
        routes_flow34,
        routes_forms,
        routes_reports,
        routes_studies,
    )

    for module in (routes_core, routes_flow1, routes_flow2, routes_flow34, routes_forms,
                   routes_studies, routes_dashboard, routes_config, routes_reports):  # fmt: skip
        app.include_router(module.router, dependencies=[Depends(writes_allowed)])  # P-75

    @app.get("/api/{rest:path}")
    def no_such_route(rest: str) -> None:
        raise HTTPException(404, f"No such API route: /api/{rest}")

    if web_dist is not None and (web_dist / "index.html").exists():
        index = web_dist / "index.html"

        @app.get("/{rest:path}", include_in_schema=False)
        def spa(rest: str) -> FileResponse:
            """Built files as they are; every other path is a screen of the React app."""
            target = (web_dist / rest).resolve()
            if rest and target.is_file() and target.is_relative_to(web_dist.resolve()):
                return FileResponse(target)
            return FileResponse(index, headers={"Cache-Control": "no-store"})

    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    app = create_app()
    if not (WEB_DIST / "index.html").exists():
        log.warning("web/dist not built: only the API is served (cd web && npm run build)")
    # An empty value, as in a .env copied from .env.example, means the default
    port = int(os.environ.get("ADJUD_WEB_PORT") or "8000")
    uvicorn.run(app, host=os.environ.get("ADJUD_WEB_HOST") or "0.0.0.0", port=port)  # noqa: S104
