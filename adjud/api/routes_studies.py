"""Studies (P-67): the person's studies with their counts, choosing one, and for a study's
Database Programmer its details, who is a member, and its audit trail. People (P-74): for
the Admin, everyone's profile and their role in every study. Every change is an entry in
the hash-chained study register."""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from adjud import roles, wording
from adjud.ae_form import KIND_WORDS
from adjud.api.access import platform, signed_in
from adjud.api.routes_core import ink, session_json
from adjud.api.services import Platform
from adjud.form_store import FormStore
from adjud.studies import (
    MIGRATION,
    PROFILE_FIELDS,
    STATUS_WORDS,
    Record,
    entry_study,
    identities,
)
from adjud.workflow import state_words

router = APIRouter(prefix="/api")


class NewStudy(BaseModel):
    id: str
    name: str
    protocol_number: str
    sponsor: str
    settings_from: str


class StudyEdit(BaseModel):
    name: str | None = None
    protocol_number: str | None = None
    sponsor: str | None = None
    status: str | None = None


class Member(BaseModel):
    user: str
    role: str
    site: str | None = None
    chair: bool = False


class Role(BaseModel):
    role: str
    site: str | None = None
    chair: bool = False


class ProfileEdit(BaseModel):
    name: str | None = None
    email: str | None = None


def _counts(plat: Platform, study: str, user_id: str) -> dict[str, Any]:
    """The study's cases by status as this person sees them: their own cases (a site's,
    an adjudicator's assigned ones) in their role's words. The set-up roles see no case,
    only how many there are in each status."""
    svc = plat.services(study)
    me = svc.user(user_id) or {}
    role = me.get("role", "")
    cases = svc.ws.cases(me) if roles.sees_cases(role) else svc.store.list_case_states()
    by = Counter(state_words(cs.state, role) for cs in cases)
    first = {}
    for cs in cases:
        first.setdefault(state_words(cs.state, role), ink(cs.state, role))
    counts = [{"state": w, "n": n, "ink": first[w]} for w, n in by.most_common()]
    tasks = len(svc.ws.tasks(me)) if me else 0
    return {"cases": len(cases), "counts": counts, "tasks": tasks}


@router.get("/studies")
def my_studies(request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    out = []
    for s, m in plat.studies.memberships(user_id):
        svc = plat.services(s.id)
        out.append({
            "id": s.id, "name": s.name, "protocol_number": s.protocol_number,
            "sponsor": s.sponsor, "status": s.status, "status_words": s.status_words,
            "role_words": wording.WEB_ROLE_NAMES.get(m.role, m.role),
            "site_name": svc.site_name(m.site) if m.site else None,
            "current": request.session.get("study") == s.id,
            "manage": roles.may(m.role, roles.MANAGE_STUDY),
            **_counts(plat, s.id, user_id),
        })  # fmt: skip
    return {"studies": out, "may_create_study": plat.studies.may_create(user_id)}


@router.post("/studies/{sid}/open")
def open_study(sid: str, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    if plat.services_if_member(sid, user_id) is None:
        raise HTTPException(404, f"You are not a member of study {sid}.")
    request.session["study"] = sid
    return session_json(request, user_id)


@router.post("/studies")
def create_study(body: NewStudy, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    s = plat.studies.create(user_id, body.id, body.model_dump(exclude={"id", "settings_from"}),
                            body.settings_from)  # fmt: skip
    request.session["study"] = s.id
    return {"id": s.id, "session": session_json(request, user_id)}


def _manager(plat: Platform, sid: str, user_id: str) -> None:
    m = plat.studies.members(sid).get(user_id)
    if m is None or not roles.may(m.role, roles.MANAGE_STUDY):
        raise HTTPException(403, "Study set-up is for the study's Database Programmer.")


def _setup(plat: Platform, sid: str) -> dict[str, Any]:
    store, s = plat.studies, plat.studies.study(sid)
    svc = plat.services(sid)
    cfg = store.settings(sid)
    names = {u["id"]: u["name"] for u in identities(plat.paths.config)}
    members = store.members(sid)
    forms = FormStore(plat.paths, sid)
    in_use = {}
    for kind, words in KIND_WORDS.items():
        current = forms.in_use(kind)  # type: ignore[arg-type]
        in_use[words] = (f"{current[0].form_id}, version {current[0].version}"
                         if current else "none published")  # fmt: skip
    sites = [str(x) for x in cfg.get("sites") or []]
    return {
        "study": {**s.model_dump(), "status_words": s.status_words},
        "statuses": [{"value": k, "label": v} for k, v in STATUS_WORDS.items()],
        "members": [
            {
                "user": u,
                "name": names.get(u, u),
                "role": m.role,
                "role_words": wording.WEB_ROLE_NAMES.get(m.role, m.role),
                "site": m.site,
                "site_name": svc.site_name(m.site) if m.site else None,
                "chair": m.chair,
            }
            for u, m in members.items()
        ],  # fmt: skip
        "people": [{"value": u, "label": n} for u, n in names.items() if u not in members],
        "roles": [{"value": k, "label": v} for k, v in wording.WEB_ROLE_NAMES.items()],
        "sites": [{"value": x, "label": f"{x}: {svc.site_name(x)}"} for x in sites],
        "settings": {
            "copied_from": s.settings_from,
            "folder": f"data/config/{sid}/",
            "sites": [f"{x}: {svc.site_name(x)}" for x in sites],
            "ai_mode": (cfg.get("ai") or {}).get("mode", "off"),
            "forms": in_use,
        },
        "log": [_log_words(rec, names) for rec in reversed(store.entries(sid))],
    }


def _log_words(rec: Record, names: dict[str, str]) -> dict[str, str]:
    """One register entry as the study's audit trail shows it."""
    d, t = rec["data"], rec["type"]
    role = wording.WEB_ROLE_NAMES

    def member(m: Record) -> str:
        extra = [f"site {m['site']}"] if m.get("site") else []
        extra += ["committee Chair"] if m.get("chair") else []
        words = role.get(m["role"], m["role"])
        return f"{words} ({', '.join(extra)})" if extra else words

    if t == "study.created":
        source = d.get("settings_from")
        what = ("Recorded the study that was in the data folder (P-67)" if d.get("migrated")
                else f"Created the study, settings copied from {source}")  # fmt: skip
    elif t == "study.updated":
        what = "Changed " + "; ".join(
            f"{k.replace('_', ' ')} from {STATUS_WORDS.get(a, a)} to {STATUS_WORDS.get(b, b)}"
            for k, (a, b) in d["changes"].items()
        )
    elif t == "member.added":
        m = d["member"]
        what = f"Added {names.get(m['user'], m['user'])} as {member(m)}"
    elif t == "member.changed":
        m = d["member"]
        what = f"Changed {names.get(m['user'], m['user'])} from {member(d['was'])} to {member(m)}"
    elif t == "member.removed":
        what = f"Removed {names.get(d['user'], d['user'])} (was {member(d['was'])})"
    elif t == "person.updated":
        what = f"Changed {names.get(d['person'], d['person'])}'s " + "; ".join(
            f"{'e-mail' if k == 'email' else k} from {d['changes'][k][0]} to {d['changes'][k][1]}"
            for k in PROFILE_FIELDS
            if k in d["changes"]
        )
    else:
        what = t
    who = "System" if rec["actor"] == MIGRATION else names.get(rec["actor"], rec["actor"])
    return {"at": rec["at"], "who": who, "what": what, "study": entry_study(rec)}


@router.get("/studies/{sid}/setup")
def study_setup(sid: str, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    _manager(plat, sid, user_id)
    return _setup(plat, sid)


@router.patch("/studies/{sid}")
def edit_study(sid: str, body: StudyEdit, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    plat.studies.update(user_id, sid, body.model_dump(exclude_none=True))
    return _setup(plat, sid)


@router.post("/studies/{sid}/members")
def add_member(sid: str, body: Member, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    plat.studies.add_member(user_id, sid, body.model_dump())
    return _setup(plat, sid)


@router.delete("/studies/{sid}/members/{uid}")
def remove_member(sid: str, uid: str, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    plat.studies.remove_member(user_id, sid, uid)
    return _setup(plat, sid)


# -- people (the Admin, P-74) -----------------------------------------------------------------


def _admin(plat: Platform, user_id: str) -> None:
    if not plat.studies.is_admin(user_id):
        raise HTTPException(403, "People are managed by the Admin.")


def _people(plat: Platform) -> dict[str, Any]:
    """Everyone in the tool with their profile and their role in each study, the studies
    with their sites, and every change to a profile or a role, newest first."""
    store = plat.studies
    people = identities(plat.paths.config)
    names = {u["id"]: u["name"] for u in people}
    studies = list(store.studies().values())
    members = {s.id: store.members(s.id) for s in studies}
    site_names = {s.id: plat.services(s.id).site_name for s in studies}
    out = []
    for u in people:
        roles_in = []
        for s in studies:
            m = members[s.id].get(u["id"])
            if m is not None:
                roles_in.append({
                    "study": s.id, "study_name": s.name, "role": m.role,
                    "role_words": wording.WEB_ROLE_NAMES.get(m.role, m.role), "site": m.site,
                    "site_name": site_names[s.id](m.site) if m.site else None, "chair": m.chair,
                })  # fmt: skip
        out.append({"id": u["id"], "name": u["name"], "email": u.get("email", ""),
                    "institution": u.get("institution"), "studies": roles_in})  # fmt: skip
    changes = [r for r in store.entries() if r["type"] in ("person.updated", "member.changed")]
    return {
        "people": out,
        "roles": [{"value": k, "label": v} for k, v in wording.WEB_ROLE_NAMES.items()],
        "studies": [
            {
                "id": s.id,
                "name": s.name,
                "sites": [
                    {"value": str(x), "label": f"{x}: {site_names[s.id](str(x))}"}
                    for x in store.settings(s.id).get("sites") or []
                ],
            }
            for s in studies
        ],  # fmt: skip
        "log": [_log_words(r, names) for r in reversed(changes)],
    }


@router.get("/people")
def people_list(request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    _admin(plat, user_id)
    return _people(plat)


@router.patch("/people/{uid}")
def edit_person(uid: str, body: ProfileEdit, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    plat.studies.update_person(user_id, uid, body.model_dump(exclude_none=True))
    return _people(plat)


@router.patch("/people/{uid}/studies/{sid}")
def change_role(uid: str, sid: str, body: Role, request: Request) -> dict[str, Any]:
    plat, user_id = platform(request), signed_in(request)
    plat.studies.change_member(user_id, sid, {**body.model_dump(), "user": uid})
    return _people(plat)
