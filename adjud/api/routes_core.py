"""Sign-in, the person's tasks, their cases, one case's header and its audit trail."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from adjud import wording
from adjud.api.access import CaseId, Me, SessionPerson, Svc, platform, public, signed_in
from adjud.api.services import Platform, Services
from adjud.documents import documents_of
from adjud.integrity import verify_case_log
from adjud.review import submission_status
from adjud.signatures import check_password
from adjud.timeline import event_words, rejected_reason, visible_events, who
from adjud.workflow import SITE_BLINDED, State, state_words

router = APIRouter(prefix="/api")

# wording.next_page names a page by its old file name; the web app opens the step as a tab.
PAGE_TAB = {
    wording.DOCUMENTS_PAGE: "documents",
    wording.QC_PAGE: "qc",
    wording.ADJ_PAGE: "review",
    wording.COMMITTEE_PAGE: "committee",
    wording.ASSIGN_PAGE: "assignments",
    wording.OUTCOME_PAGE: "outcome",
}
# A Task names its app page (Workspace.link), as e-mail and Teams links do; the same step's tab.
TASK_TAB = {"documents": "documents", "qc": "qc", "adjudicate": "review",
            "committee": "committee", "assignments": "assignments",
            "outcome": "outcome"}  # fmt: skip


# -- sign-in --------------------------------------------------------------------------------


class SignIn(BaseModel):
    user_id: str
    password: str


def _first_role(plat: Platform, user_id: str) -> tuple[Services | None, dict[str, Any]]:
    """A person in their first study (the sign-in list shows that role), else in none."""
    mine = plat.studies.memberships(user_id)
    if mine:
        svc = plat.services(mine[0][0].id)
        found = svc.user(user_id)
        if found is not None:
            return svc, found
    return None, plat.identity(user_id) or {"id": user_id, "name": user_id}


@router.get("/session/people")
def demo_people(request: Request) -> dict[str, Any]:
    """The synthetic people a demo sign-in can choose from (users.yaml), in role order,
    each with their role in their first study and how many studies they are in."""
    from adjud.studies import identities

    plat = platform(request)
    order = list(wording.WEB_ROLE_NAMES)
    out = []
    for u in identities(plat.paths.config):
        svc, found = _first_role(plat, u["id"])
        out.append({**public(found, svc), "studies": len(plat.studies.memberships(u["id"]))})
    out.sort(key=lambda p: (order.index(p["role"]) if p["role"] in order else len(order),
                            p["name"]))  # fmt: skip
    org = next((plat.services(s).study_config().get("organisation", "")
                for s in plat.studies.studies()), "")  # fmt: skip
    return {"people": out, "organisation": org}


@router.post("/session")
def sign_in(body: SignIn, request: Request) -> dict[str, Any]:
    u = platform(request).identity(body.user_id)
    if u is None or not check_password(u, body.password):
        raise HTTPException(401, "That password does not match. The demo password is demo.")
    request.session.clear()
    request.session["user"] = u["id"]
    return session_json(request, u["id"])


@router.delete("/session")
def sign_out(request: Request) -> dict[str, str]:
    request.session.clear()
    return {"signed_out": "yes"}


@router.get("/session")
def me(request: Request) -> dict[str, Any]:
    return session_json(request, signed_in(request))


def session_json(request: Request, user_id: str) -> dict[str, Any]:
    """Who is signed in, the study they are in (their first, until they choose another)
    in their role there, and every study they belong to (P-67)."""
    plat = platform(request)
    mine = plat.studies.memberships(user_id)
    ids = [s.id for s, _ in mine]
    if request.session.get("study") not in ids:
        request.session["study"] = ids[0] if ids else None
    study = request.session["study"]
    words = wording.WEB_ROLE_NAMES
    studies = [{"id": s.id, "name": s.name, "role_words": words.get(m.role, m.role)}
               for s, m in mine]  # fmt: skip
    base = {
        "studies": studies,
        "may_create_study": plat.studies.may_create(user_id),
        "admin": plat.studies.is_admin(user_id),
    }  # manages people (P-74)
    if study is None:
        return {**base, "person": public(plat.identity(user_id) or {}, None), "study": None,
                "study_name": None, "organisation": "", "pages": []}  # fmt: skip
    svc = plat.services(study)
    found = svc.user(user_id) or {}
    return {**base, "person": public(found, svc), "study": study,
            "study_name": plat.studies.study(study).name,
            "organisation": svc.study_config().get("organisation", ""),
            "pages": wording.ROLE_PAGES.get(found.get("role", ""), [])}  # fmt: skip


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
    task = svc.ws._task(me, cs)  # noqa: SLF001 - the same Task as the Agent's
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
        out = [("qc", "Quality check"), ("documents", "Documents"), ("ae_form", "AE form"),
               ("outcome", "Outcome")]  # fmt: skip
        if svc.flow3.required_check(cid) is not None:  # "adjudication required?" was checked
            out.insert(1, ("required", "Adjudication needed?"))
    elif role == "data_manager":
        out = [("ae_form", "AE form"), ("documents", "Documents"), ("outcome", "Outcome")]
    elif role == "cec_coordinator":
        out = [("assignments", "Assignments"), ("ae_form", "AE form")]
        if rnd and (state == State.CEC_MEETING or rnd.meeting):
            out.append(("committee", "Committee"))
        out.append(("outcome", "Outcome"))
    elif role == "adjudicator":
        if svc.flow3.slot_of(cid, me["id"]) or (rnd and rnd.signed):
            out = [("review", "My review")]
        if me.get("chair") and rnd and (state == State.CEC_MEETING or rnd.meeting):
            out.append(("committee", "Committee"))
        out.append(("outcome", "Outcome"))
    if role in svc.flow3.assigners(cid) and (rnd or state == State.READY_FOR_ADJUDICATION):
        # P-65: the Data Manager assigns the adjudicators; the tab stays in one place so
        # starting the reviews does not move it (their task opens it directly)
        out.append(("assignments", "Assignments"))
    out.append(("record", "Case record"))
    return [{"key": k, "label": label} for k, label in out]


@router.get("/cases/{case_id}")
def case(cid: CaseId, me: Me, svc: Svc) -> dict[str, Any]:
    cs = svc.store.state(cid)
    snap = svc.pipe.latest_snapshot(cid)
    role = me["role"]
    review = my_review(svc, me, cid)
    assigns = (role in svc.flow3.assigners(cid) and svc.flow3.waits_for_assignment(cid)
               and svc.flow3.by_hand(cid))  # fmt: skip
    signs_off = me["id"] == svc.flow3.chair() and svc.flow4.waits_for_sign_off(cid)
    sentence = wording.next_step(
        role,
        cs.state,
        site=svc.site_name(snap["site_id"]),
        requested=[svc.doc_label(r) for r in svc.study_config().get("requested_documents", [])],
        ready=submission_status(svc.store, cid).ready,
        has_files=bool(documents_of(svc.store, cid).files),
        review=review,
        assigns=assigns,
        signs_off=signs_off,
    )
    target = wording.next_page(role, cs.state, review=review, assigns=assigns, signs_off=signs_off)
    tabs = tabs_for(me, cs.state, svc, cid)
    if target and PAGE_TAB[target[0]] not in {t["key"] for t in tabs}:
        target = None  # e.g. the Committee for an adjudicator who is not its Chair (D-01)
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
        "study": svc.study,
        "title": snap["ae_term"],
        "facts": facts,
        "rail": rail(cs.state, role),
        "next": sentence,
        "action": {"tab": PAGE_TAB[target[0]], "label": target[1]} if target else None,
        "tabs": tabs,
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


# -- source data and notifications ------------------------------------------------------------


def rules_json(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Eligibility as met / not met rules in words, without rule codes (theme.rules_html)."""
    labels = dict(wording.AE_FIELDS)
    out: list[dict[str, Any]] = []
    for r in results:
        label = r.get("description") or r.get("id") or ""
        if "group" in r:
            out.append({"passed": r["passed"], "label": label,
                        "kind": "all of" if r["group"] == "all" else "any of",
                        "children": rules_json(r["children"])})  # fmt: skip
        else:
            field = labels.get(r["field"], r["field"].replace("_", " ").capitalize())
            value = wording.plain_value(str(r["actual"] if r["actual"] is not None else ""))
            out.append({"passed": r["passed"], "label": label, "field": field, "value": value})
    return out


@router.get("/cases/{case_id}/source")
def source(cid: CaseId, svc: Svc) -> dict[str, Any]:
    """The AE as the EDC holds it, why it became a case, the related data pulled and earlier
    similar events. No name, date of birth or address is pulled from the EDC."""
    snap = svc.pipe.latest_snapshot(cid)
    ae = [{"label": label,
           "value": svc.site_name(snap.get(field)) if field == "site_id"
           else wording.plain_value(str(snap.get(field, "")))}
          for field, label in wording.AE_FIELDS if field not in wording.AE_CODES]  # fmt: skip
    elig = svc.store.get_json(cid, "source/eligibility_v1.json")
    related = svc.store.get_json(cid, "source/related_data.json")
    demo = related["demographics"]
    tables = []
    for key, title in (("medical_history", "Medical history"),
                       ("conmeds", "Medication ongoing at onset"),
                       ("labs", "Lab results within 30 days of onset")):  # fmt: skip
        rows = [{k.replace("_", " ").capitalize(): v for k, v in r.items() if k != "subject_id"}
                for r in related.get(key, [])]  # fmt: skip
        tables.append({"title": title, "rows": rows})
    match = {"PT": "Same preferred term", "SOC": "Same organ class"}
    prior = [{"AE": e["ae_id"], "Term": e["ae_term"],
              "Onset": wording.date_words(e["onset_date"]),
              "Days before this event": e["days_before"],
              "Matched on": match.get(e["match"], e["match"])}
             for e in svc.store.get_json(cid, "source/prior_events.json") or []]  # fmt: skip
    return {
        "ae": ae,
        "eligible": elig["eligible"],
        "rules": rules_json(elig["results"]),
        "demographics": (
            f"Sex {demo.get('sex') or 'not recorded'}, age {demo.get('age') or 'not recorded'}, "
            f"first dose {wording.date_words(demo.get('first_dose_date') or '') or 'not recorded'}."
        ),
        "related": tables,
        "prior": prior,
    }


def recipient(to: str, svc: Services) -> str:
    kind, _, value = to.partition(":")
    if kind == "site":
        return svc.site_name(value)
    if kind == "user":
        found = svc.user(value)
        return found["name"] if found else value
    if kind == "mailbox":
        return "Pharmacovigilance team" if value == "pharmacovigilance" else value
    return (
        wording.WEB_ROLE_NAMES.get(value, value.replace("_", " ").title()) if kind == "role" else to
    )


@router.get("/cases/{case_id}/notifications")
def notifications(cid: CaseId, me: Me, svc: Svc) -> dict[str, Any]:
    """The case's e-mail and Teams notices this person may see (timeline.visible_note).
    They carry no clinical content: the case number, the task and a link."""
    import json

    from adjud.timeline import visible_note

    outbox = svc.paths.outbox
    notes = [json.loads(f.read_text()) for f in sorted(outbox.glob("*.json"))]
    status: dict[tuple[str, str], str] = {}
    delivery = outbox / "delivery.jsonl"
    if delivery.exists():
        for line in delivery.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                status[(d.get("channel") or "email", d["id"])] = d["status"]
    words = {"sent": "Sent", "failed": "Failed"}
    return {"notes": [
        {"at": n["created_at"], "to": recipient(n["to"], svc), "subject": n["subject"],
         "email": words.get(status.get(("email", n["id"]), ""), "Not sent"),
         "teams": words.get(status.get(("teams", n["id"]), ""), "Not posted")}
        for n in notes if n.get("case_id") == cid and visible_note(n, me)
    ]}  # fmt: skip
