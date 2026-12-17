"""The Data Manager's dashboard (adjud/dashboard.py): only for the Data Manager, over the
studies where the person is the Data Manager, one of them or all. Anyone else gets 403,
the study set-up roles included. Case IDs and counts only; no clinical content (RPT-03:
stamped with the time and the person)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from adjud import dashboard
from adjud.api.access import platform, signed_in
from adjud.events import utc_now
from adjud.store import FileCaseStore
from adjud.studies import people

router = APIRouter(prefix="/api")
ROLE = "data_manager"
ALL = "all"


@router.get("/dashboard")
def data_manager_dashboard(request: Request, study: str = ALL,
                           stuck_days: int = 7) -> dict[str, Any]:  # fmt: skip
    plat, user_id = platform(request), signed_in(request)
    mine = [s for s, m in plat.studies.memberships(user_id) if m.role == ROLE]
    if not mine:
        raise HTTPException(403, "The dashboard is for the Data Manager.")
    if study != ALL and study not in {s.id for s in mine}:
        raise HTTPException(403, f"You are not the Data Manager of study {study}.")
    if not 0 <= stuck_days <= 365:
        raise HTTPException(422, "Choose between 0 and 365 days.")
    shown = [s for s in mine if study in (ALL, s.id)]
    adjudicators = {
        u: p["name"]
        for s in shown
        for u, p in people(plat.paths, plat.paths.config, s.id).items()
        if p["role"] == "adjudicator"
    }
    now = getattr(request.app.state, "clock", utc_now)()
    stores = [FileCaseStore(plat.paths, study=s.id) for s in shown]  # each study's own cases
    body = dashboard.build(stores, adjudicators, now, stuck_days)
    return {
        "studies": [{"value": s.id, "label": f"{s.id}: {s.name}"} for s in mine],
        "study": study,
        "stuck_days": stuck_days,
        "as_of": now.isoformat(),
        "by": user_id,
        **body,
    }
