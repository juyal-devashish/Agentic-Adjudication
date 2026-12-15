"""Who is signed in, and what they may open. One gate for every case route: a case outside
`Workspace.cases(person)` does not exist for that person (404), the same rule the Slack
Agent's tools use (P-58), so a site sees only its own cases and an adjudicator only the
cases assigned to them (ACC-02). Shown, not enforced against a determined user: the demo's
roles are simulated (sign-in picks a person)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request

from adjud import roles
from adjud.api.services import Services
from adjud.wording import WEB_ROLE_NAMES as ROLE_NAMES

SessionPerson = dict[str, Any]


def services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(services)]


def person(request: Request, svc: Svc) -> SessionPerson:
    user_id = request.session.get("user")
    found = svc.user(user_id) if user_id else None
    if found is None:
        request.session.clear()
        raise HTTPException(401, "Sign in to continue.")
    return found


Me = Annotated[SessionPerson, Depends(person)]


def case_id(case_id: str, me: Me, svc: Svc) -> str:
    if case_id not in {cs.case_id for cs in svc.ws.cases(me)}:
        raise HTTPException(404, f"There is no case {case_id} among your cases.")
    return case_id


def role(*allowed: str) -> Callable[..., SessionPerson]:
    """A dependency: the signed-in person, refused unless they hold one of these roles."""

    def check(me: Me) -> SessionPerson:
        if me["role"] not in allowed:
            who = " or ".join(ROLE_NAMES.get(r, r) for r in allowed)
            raise HTTPException(403, f"This step is for the {who}.")
        return me

    return check


def permission(name: str) -> Callable[..., SessionPerson]:
    """A dependency: the signed-in person, refused unless their role has this permission
    (adjud/roles.py, P-65)."""

    def check(me: Me) -> SessionPerson:
        if not roles.may(me["role"], name):
            who = " or ".join(ROLE_NAMES.get(r, r) for r in roles.PERMISSIONS
                              if roles.may(r, name))  # fmt: skip
            raise HTTPException(403, f"This step is for the {who}.")
        return me

    return check


def public(u: dict[str, Any], svc: Services) -> dict[str, Any]:
    """A person as the app shows them: no password hash, no Slack ids."""
    return {
        "id": u["id"],
        "name": u["name"],
        "role": u["role"],
        "role_words": ROLE_NAMES.get(u["role"], u["role"]),
        "site": u.get("site"),
        "site_name": svc.site_name(u["site"]) if u.get("site") else None,
        "chair": bool(u.get("chair")),
        "permissions": roles.permissions(u["role"]),
    }


CaseId = Annotated[str, Depends(case_id)]
