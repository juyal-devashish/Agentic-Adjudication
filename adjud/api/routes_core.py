"""Sign-in, the person's tasks, their cases, one case's header and its audit trail."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from adjud import wording
from adjud.api.access import CaseId, Me, SessionPerson, Svc, public
from adjud.api.services import Services
from adjud.documents import documents_of
from adjud.integrity import verify_case_log
from adjud.review import submission_status
from adjud.signatures import check_password
from adjud.timeline import event_words, rejected_reason, visible_events, who
from adjud.workflow import SITE_BLINDED, State, state_words

router = APIRouter(prefix="/api")

# wording.next_page names a Streamlit page; the web app opens the same step as a tab.
PAGE_TAB = {
    wording.DOCUMENTS_PAGE: "documents",
    wording.QC_PAGE: "qc",
    wording.ADJ_PAGE: "review",
    wording.COMMITTEE_PAGE: "committee",
    wording.ASSIGN_PAGE: "assignments",
}
# A Slack or e-mail Task names its app page (Workspace.link); the same step's tab.
TASK_TAB = {"documents": "documents", "qc": "qc", "adjudicate": "review",
            "committee": "committee", "assignments": "assignments"}  # fmt: skip


# -- sign-in --------------------------------------------------------------------------------


class SignIn(BaseModel):
    user_id: str
    password: str


@router.get("/session/people")
def demo_people(svc: Svc) -> dict[str, Any]:
    """The synthetic people a demo sign-in can choose from (users.yaml), in role order."""
    order = list(wording.ROLE_NAMES)
    people = sorted(svc.users(), key=lambda u: (order.index(u["role"]), u["name"]))
    return {"people": [public(u, svc) for u in people], "study": svc.study,
            "organisation": svc.study_config().get("organisation", "")}  # fmt: skip


@router.post("/session")
def sign_in(body: SignIn, request: Request, svc: Svc) -> dict[str, Any]:
    u = svc.user(body.user_id)
    if u is None or not check_password(u, body.password):
        raise HTTPException(401, "That password does not match. The demo password is demo.")
    request.session.clear()
    request.session["user"] = u["id"]
    return me(u, svc)


@router.delete("/session")
def sign_out(request: Request) -> dict[str, str]:
    request.session.clear()
    return {"signed_out": "yes"}


@router.get("/session")
def me(me: Me, svc: Svc) -> dict[str, Any]:
    return {"person": public(me, svc), "study": svc.study,
            "organisation": svc.study_config().get("organisation", ""),
            "pages": wording.ROLE_PAGES.get(me["role"], [])}  # fmt: skip


# -- tasks and cases ------------------------------------------------------------------------


def _task_json(t: Any) -> dict[str, Any]:
    tab = TASK_TAB.get(t.page)
    return {"case_id": t.case_id, "words": t.words.replace(" · suggested:", ". Suggested:"),
            "page": t.page, "tab": tab}  # fmt: skip


@router.get("/tasks")
def tasks(me: Me, svc: Svc) -> dict:
    return {"tasks": [_task_json(t) for t in svc.ws.tasks(me)]}


def rail(state: State, role: str) -> dict[str, Any]:
    """The lifecycle rail: its steps and which one the case is on. A site's rail stops at
    'Adjudication' for every Flows 3–4 state, as its state words do (ACC-04)."""
    order = [s for s, _ in wording.LIFECYCLE]
    step = wording.RAIL_STEP.get(state, state)
    if role == "site" and state in SITE_BLINDED:
        step = State.ADJ_REVIEW
    now = order.index(step) if step in order else -1
    return {"steps": [label for _, label in wording.LIFECYCLE], "now": now,
            "withdrawn": state == State.WITHDRAWN}  # fmt: skip


def ink(state: State, role: str) -> str | None:
    if role == "site" and state in SITE_BLINDED:
        return None
    return wording.STATE_INK.get(state)


def summary(cs: Any, me: SessionPerson, svc: Services) -> dict[str, Any]:
    task = svc.ws._task(me, cs)  # noqa: SLF001 - the same Task as Slack's App Home
    site = cs.subject.split("-")[1] if cs.subject and cs.subject.count("-") >= 2 else None
    return {
        "id": cs.case_id,
        "subject": cs.subject,
        "ae_id": cs.ae_id,
        "site_name": svc.site_name(site),
        "state": state_words(cs.state, me["role"]),
        "ink": ink(cs.state, me["role"]),
        "step": rail(cs.state, me["role"])["now"],
        "since": cs.state_since,
        "flags": wording.flag_words(cs.flags) if cs.flags else "",
        "task": _task_json(task) if task else None,
    }


@router.get("/cases")
def cases(me: Me, svc: Svc) -> dict:
    found = sorted(svc.ws.cases(me), key=lambda cs: cs.case_id)
    return {"cases": [summary(cs, me, svc) for cs in found],
            "steps": [label for _, label in wording.LIFECYCLE]}  # fmt: skip


def my_review(svc: Services, me: SessionPerson, cid: str) -> str | None:
    if me["role"] != "adjudicator":
        return None
    from adjud.flow3 import current_round

    slot = svc.flow3.slot_of(cid, me["id"])
    if slot is None:
        return None
    return "signed" if slot in current_round(svc.store, cid).signed else "open"


def tabs_for(me: SessionPerson, state: State, svc: Services, cid: str) -> list[dict[str, str]]:
    """The case's tabs this person may open, their own work first."""
    from adjud.flow3 import current_round

    role = me["role"]
    rnd = current_round(svc.store, cid)
    out: list[tuple[str, str]] = []
    if role == "site":
        out = [("documents", "Documents")]
    elif role == "safety_specialist":
        out = [("qc", "Quality check"), ("documents", "Documents")]
    elif role == "data_manager":
        out = [("documents", "Documents")]
    elif role == "cec_coordinator":
        out = [("assignments", "Assignments")]
        if rnd and (state == State.CEC_MEETING or rnd.meeting):
            out.append(("committee", "Committee"))
        out.append(("outcome", "Outcome"))
    elif role == "adjudicator":
        if svc.flow3.slot_of(cid, me["id"]) or (rnd and rnd.signed):
            out = [("review", "My review")]
        if me.get("chair") and rnd and (state == State.CEC_MEETING or rnd.meeting):
            out.append(("committee", "Committee"))
        out.append(("outcome", "Outcome"))
    out.append(("record", "Case record"))
    return [{"key": k, "label": label} for k, label in out]


@router.get("/cases/{case_id}")
def case(cid: CaseId, me: Me, svc: Svc) -> dict[str, Any]:
    cs = svc.store.state(cid)
    snap = svc.pipe.latest_snapshot(cid)
    role = me["role"]
    review = my_review(svc, me, cid)
    sentence = wording.next_step(
        role,
        cs.state,
        site=svc.site_name(snap["site_id"]),
        requested=[svc.doc_label(r) for r in svc.study_config().get("requested_documents", [])],
        ready=submission_status(svc.store, cid).ready,
        has_files=bool(documents_of(svc.store, cid).files),
        review=review,
    )
    target = wording.next_page(role, cs.state, review=review)
    facts = [
        {"label": "Status", "value": state_words(cs.state, role), "ink": ink(cs.state, role),
         "since": cs.state_since},
        {"label": "Onset", "value": wording.date_words(snap["onset_date"])},
        {"label": "Subject", "value": snap["subject_id"]},
        {"label": "Site", "value": svc.site_name(snap["site_id"])},
        {"label": "AE", "value": snap["ae_id"]},
    ]  # fmt: skip
    if cs.flags:
        facts.append({"label": "Flags", "value": wording.flag_words(cs.flags), "ink": "bad"})
    return {
        "id": cid,
        "title": snap["ae_term"],
        "facts": facts,
        "rail": rail(cs.state, role),
        "next": sentence,
        "action": {"tab": PAGE_TAB[target[0]], "label": target[1]} if target else None,
        "tabs": tabs_for(me, cs.state, svc, cid),
    }


@router.get("/cases/{case_id}/timeline")
def timeline(cid: CaseId, me: Me, svc: Svc) -> dict[str, Any]:
    """The audit trail as this person may see it, and whether the record is intact. The seal
    check covers every entry, including the ones not shown."""
    report = verify_case_log(svc.store.case_dir(cid))
    names = {u["id"]: u["name"] for u in svc.users()}
    shown = visible_events(svc.store.events(cid), me)
    return {
        "intact": report.ok,
        "records": report.records,
        "problems": list(report.problems),
        "entries": [
            {
                "at": e["at"],
                "who": who(e["actor"], names),
                "by_person": not e["actor"].startswith(("system:", "agent:")),
                "what": event_words(e),
                "reason": e.get("reason") or rejected_reason(e),
            }
            for e in shown
        ],
    }
