"""Who is signed in, in which study, and what they may open.

The session holds the person and the study they chose (P-67). Every route works on that
study's Services, whose store holds only that study's cases, and sees the person in their
role in that study; someone who is not a member gets nothing from it. A route about a case
works in the case's own study, if the person is a member of it (a link from a notice).

One gate for every case route: a case outside `Workspace.cases(person)` does not exist for
that person (404), the same rule the Agent's tools use (P-58), so a site sees only its
own cases and an adjudicator only the cases assigned to them (ACC-02). Shown, not enforced
against a determined user: the demo's roles are simulated (sign-in picks a person).

One gate for every change (P-75): `writes_allowed`, on every router, refuses anything but
reading to a person whose access level is viewer, whichever route it is."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request

from adjud import roles
from adjud.api.services import Platform, Services
from adjud.studies import STUDY_ID_RE, study_of
from adjud.wording import WEB_ROLE_NAMES as ROLE_NAMES

SessionPerson = dict[str, Any]
CHOOSE = "Choose a study first."
READ_ONLY = "You have read-only access (Viewer): you can open and download, not change."
READS = frozenset({"GET", "HEAD", "OPTIONS"})
# Changes a viewer may still make: signing in and out, and choosing which study to look at
VIEWER_MAY = ("/api/session", "/api/studies/{sid}/open")


def platform(request: Request) -> Platform:
    return request.app.state.platform


def signed_in(request: Request) -> str:
    """The signed-in person's id; 401 when no one is (or they are no longer in users.yaml)."""
    user_id = request.session.get("user")
    if not user_id or platform(request).identity(user_id) is None:
        request.session.clear()
        raise HTTPException(401, "Sign in to continue.")
    return user_id


def writes_allowed(request: Request) -> None:
    """A dependency of every router: a viewer reads only (P-75). Someone not signed in
    passes here; the route itself asks them to sign in."""
    if request.method in READS:
        return
    route = request.scope.get("route")
    if getattr(route, "path", None) in VIEWER_MAY:
        return
    user_id = request.session.get("user")
    who = platform(request).identity(user_id) if user_id else None
    if who is not None and not roles.is_tool_admin(who) and not roles.may_change(who):
        raise HTTPException(403, READ_ONLY)


def services(request: Request) -> Services:
    """The Services of the study this request is about: the case's study for a case route
    (and the session follows it), else the study chosen in the session."""
    plat, user_id = platform(request), signed_in(request)
    case = request.path_params.get("case_id")
    if case and "-" in case and STUDY_ID_RE.match(study_of(case)):
        study = study_of(case)
        if study != request.session.get("study") and plat.services_if_member(study, user_id):
            request.session["study"] = study
    study = request.session.get("study")
    if not study or study not in plat.studies.studies():
        if not plat.studies.memberships(user_id):  # the Admin, or someone not yet added
            raise HTTPException(403, "You are not a member of any study.")
        raise HTTPException(409, CHOOSE)
    return plat.services(study)


Svc = Annotated[Services, Depends(services)]


def person(request: Request, svc: Svc) -> SessionPerson:
    """The signed-in person as the session's study knows them."""
    found = svc.user(signed_in(request))
    if found is None:
        raise HTTPException(403, f"You are not a member of study {svc.study}. Choose another "
                                 "study.")  # fmt: skip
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


def public(u: dict[str, Any], svc: Services | None) -> dict[str, Any]:
    """A person as the app shows them, in their role in a study (none: no role): no
    password hash, no chat ids."""
    role = u.get("role") if svc is not None else None
    return {
        "id": u["id"],
        "name": u["name"],
        "role": role or "",
        "role_words": ROLE_NAMES.get(role, role or "") if role else "",
        "site": u.get("site") if role else None,
        "site_name": svc.site_name(u["site"]) if (svc and role and u.get("site")) else None,
        "chair": bool(u.get("chair")) if role else False,
        "permissions": roles.permissions(role) if role else [],
        "access": roles.access_of(u),
        "access_words": roles.ACCESS_WORDS[roles.access_of(u)],
        "tool_admin": roles.is_tool_admin(u),
    }


CaseId = Annotated[str, Depends(case_id)]
