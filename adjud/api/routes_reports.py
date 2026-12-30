"""The Reports tab (P-75; docs/reports.md): the reports this person may download in their
study, and the download itself, an .xlsx holding only what they may see. Every download is
an entry in the hash-chained downloads log. The Admin, who is in no study, picks any study
and gets the set-up reports only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from adjud import roles
from adjud.api.access import person, platform, services, signed_in
from adjud.events import sha256_bytes
from adjud.reports import (
    NOT_BUILT,
    Context,
    ReportRefused,
    available,
    build,
    downloads_log,
    file_name,
    workbook,
)

router = APIRouter(prefix="/api")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def context(request: Request, study: str | None) -> Context:
    """The Admin: any study (the first, if none is named). Everyone else: the study they
    are working in, in their role there."""
    plat, user_id = platform(request), signed_in(request)
    who = plat.identity(user_id) or {}
    if roles.is_tool_admin(who):
        studies = list(plat.studies.studies())
        sid = study or (studies[0] if studies else None)
        if sid not in studies:
            raise HTTPException(404, f"There is no study {sid}.")
        svc = plat.services(sid)
        return Context(plat.paths, sid, {**who, "role": ""}, svc.ws)
    svc = services(request)
    if study and study != svc.study:
        raise HTTPException(403, f"You are working in study {svc.study}: open {study} first.")
    return Context(plat.paths, svc.study, person(request, svc), svc.ws)


@router.get("/reports")
def reports(request: Request, study: str | None = None) -> dict[str, Any]:
    ctx = context(request, study)
    plat = platform(request)
    admin = roles.is_tool_admin(ctx.person)
    return {
        "study": ctx.study,
        "studies": [
            {"value": s.id, "label": f"{s.name} ({s.id})"} for s in plat.studies.studies().values()
        ]
        if admin
        else [],  # fmt: skip
        "reports": [{"id": r.id, "name": r.name, "about": r.about} for r in available(ctx)],
        "not_built": [{"name": k, "why": v} for k, v in NOT_BUILT.items()],
    }


@router.get("/reports/{report_id}")
def download(report_id: str, request: Request, study: str | None = None) -> Response:
    ctx = context(request, study)
    try:
        report, headers, rows = build(ctx, report_id)
    except ReportRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    body = workbook(report, headers, rows)
    log = downloads_log(ctx.paths, request.app.state.clock)
    name = file_name(ctx.study, report, log.clock().date())
    log.append({"type": "report.downloaded", "actor": signed_in(request),
                "data": {"study": ctx.study, "report": report.id, "file": name,
                         "rows": len(rows), "sha256": sha256_bytes(body)}})  # fmt: skip
    return Response(body, media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})  # fmt: skip
