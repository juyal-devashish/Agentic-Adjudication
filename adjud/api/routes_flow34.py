"""Flows 3 and 4 in the web app: the Coordinator's assignments and re-adjudication, the
adjudicator's blind review, the committee, and the outcome. Each route calls adjud.flow3
and adjud.flow4. No AI takes part (P-49).

Blinding is decided here, in the JSON: an adjudicator never gets another review's answers
while the reviews are open (ACC-02), Adjudicator 3 gets no earlier answer, not even the
agreed ones (they only decide which of the disputed questions are shown), and a site gets
nothing from these routes (ACC-04)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Annotated, Any

import pymupdf
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from adjud import wording
from adjud.ae_form import AeFormDef
from adjud.api.access import CaseId, Me, SessionPerson, Svc, role
from adjud.flow3 import REQUIRED, Round, current_round
from adjud.flow4 import outcomes
from adjud.forms import Form, FormField
from adjud.handoff import read_manifest
from adjud.workflow import State, state_words

router = APIRouter(prefix="/api")

Coordinator = Annotated[SessionPerson, Depends(role("cec_coordinator"))]


def _assigner(case_id: str, me: Me, svc: Svc) -> SessionPerson:
    """Who assigns a first round's adjudicators (P-65): the roles the case's configuration
    names (P-69), by default the Data Manager."""
    if me["role"] not in svc.flow3.assigners(case_id):
        who = " or the ".join(wording.ROLE_NAMES.get(r, r) for r in svc.flow3.assigners(case_id))
        raise HTTPException(403, f"Adjudicators are assigned by the {who}.")
    return me


def _assignments_reader(case_id: str, me: Me, svc: Svc) -> SessionPerson:
    allowed = tuple(dict.fromkeys((*svc.flow3.assigners(case_id), "cec_coordinator")))
    if me["role"] in allowed:
        return me
    who = " or the ".join(wording.ROLE_NAMES.get(r, r) for r in allowed)
    raise HTTPException(403, f"This step is for the {who}.")


Assigner = Annotated[SessionPerson, Depends(_assigner)]
AssignmentsReader = Annotated[SessionPerson, Depends(_assignments_reader)]
Adjudicator = Annotated[SessionPerson, Depends(role("adjudicator"))]
# Who reads the Flow 3 package: the adjudicators assigned (the case gate) and the Coordinator.
PackageReader = Annotated[SessionPerson, Depends(role("adjudicator", "cec_coordinator"))]
# Everyone but the site may see how the case was adjudicated (ACC-04).
NotSite = Annotated[SessionPerson, Depends(role("data_manager", "safety_specialist",
                                                "cec_coordinator", "adjudicator"))]  # fmt: skip

REVIEWING = {State.ADJ_REVIEW, State.ADJ3_REVIEW, State.MORE_DATA, State.QUERY_OPEN,
             State.CEC_MEETING}  # fmt: skip
HOW = {"agreed": "Both reviews agree", "adjudicator_3": "Adjudicator 3 matched a review",
       "committee": "Committee consensus"}  # fmt: skip


def _names(svc: Svc) -> dict[str, str]:
    return {u["id"]: u["name"] for u in svc.users()}


def _round(svc: Svc, cid: str) -> Round:
    rnd = current_round(svc.store, cid)
    if rnd is None:
        raise HTTPException(409, "No review has been assigned on this case yet.")
    return rnd


def _when(iso: str) -> str:
    return f"{wording.date_words(iso)} at {iso[11:16]} UTC"


def _field_json(f: FormField, context: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """A form field for the screen. Conditions on `context` (values this person does not
    answer, e.g. the agreed ones for Adjudicator 3) are settled here and left out, so those
    values never reach the browser; None when the field is hidden by them."""
    show_if = dict(f.show_if or {})
    for key in [k for k in show_if if context is not None and k in context]:
        if context[key] != show_if.pop(key):
            return None
    return {"id": f.id, "label": f.label, "help": f.help, "type": f.type, "required": f.required,
            "options": [{"value": v, "label": label} for v, label in f.options],
            "show_if": show_if or None}  # fmt: skip


def _answer_rows(form: Form, answers: dict[str, Any]) -> list[dict[str, str]]:
    return [{"Question": f.label, "Answer": f.words(answers[f.id])}
            for f in form.fields if f.id in answers]  # fmt: skip


# -- the Flow 3 package: dossier and narrative ------------------------------------------------


def _package(svc: Svc, cid: str, rnd: Round) -> dict[str, Any]:
    package = svc.store.get_json(cid, rnd.manifest["path"])
    dossier = package["dossier"]
    with pymupdf.open(stream=svc.store.get_file(cid, dossier["path"]), filetype="pdf") as doc:
        pages = doc.page_count
    narrative = svc.store.get_file(cid, package["narrative"]["path"]).decode()
    return {"round": rnd.number, "passes": rnd.passes, "dossier_version": dossier["version"],
            "dossier_pages": pages, "narrative": narrative}  # fmt: skip


@router.get("/cases/{case_id}/package/dossier/{n}")
def dossier_page(cid: CaseId, n: int, _me: PackageReader, svc: Svc) -> Response:
    """One page of the dossier locked at the Quality Check: the only document the committee
    reviews from (never the site's files)."""
    rnd = _round(svc, cid)
    dossier = svc.store.get_json(cid, rnd.manifest["path"])["dossier"]
    with pymupdf.open(stream=svc.store.get_file(cid, dossier["path"]), filetype="pdf") as doc:
        if not 1 <= n <= doc.page_count:
            raise HTTPException(404, f"The dossier has {doc.page_count} pages.")
        png = doc[n - 1].get_pixmap(dpi=110).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


# -- my review (adjudicator) ------------------------------------------------------------------


def _ae_form_view(svc: Svc, cid: str, rnd: Round) -> dict[str, Any]:
    """The case's AE form, read-only, as it stood when this pass's reviews opened (P-66):
    each field's label and value, nothing about who entered what."""
    ref = rnd.ae_form
    if ref is None:
        return {"available": False,
                "text": "The Data Manager had not submitted this case's AE form when the "
                        "reviews opened."}  # fmt: skip
    form = AeFormDef(**svc.store.get_json(cid, ref["form"]["path"])["form"])
    values = svc.store.get_json(cid, ref["values"]["path"])["values"]
    return {"available": True, "title": form.title, "version": ref["version"],
            "submitted_at": ref["submitted_at"],
            "sections": [{"title": s.title,
                          "rows": [{"label": f.label, "value": f.words(values.get(f.id))}
                                   for f in s.fields]}
                         for s in form.sections]}  # fmt: skip


@router.get("/cases/{case_id}/review")
def review(cid: CaseId, me: Adjudicator, svc: Svc) -> dict[str, Any]:
    rnd = current_round(svc.store, cid)
    if rnd is None:
        return {"mode": "none", "text": "No review has been assigned on this case yet."}
    flow3 = svc.flow3
    form = flow3.form(cid)
    slot = flow3.slot_of(cid, me["id"])
    out: dict[str, Any] = {"title": form.title, "form": {"id": form.form_id,
                           "version": form.version}, "package": _package(svc, cid, rnd),
                           "ae_form": _ae_form_view(svc, cid, rnd)}  # fmt: skip
    if slot is None or slot in rnd.signed:
        mine = next((e for s, e in rnd.signed.items()
                     if e["actor"] == me["id"] and (slot is None or s == slot)), None) or next(
            (e for e in reversed(svc.store.events(cid))
             if e["type"] in ("adjudication.signed", "adj3.signed") and e["actor"] == me["id"]),
            None)  # fmt: skip
        if mine is None:
            return {**out, "mode": "none", "text": "You have no open review on this case."}
        answers = svc.store.get_json(cid, mine["data"]["answers"]["path"])
        return {**out, "mode": "signed",
                "text": f"You signed your review on {_when(mine['at'])}. It cannot be changed. "
                        "The other reviews are not shown to you.",
                "answers": _answer_rows(form, answers)}  # fmt: skip
    context = dict(rnd.agreed) if slot == "3" else {}
    fields = [j for i in flow3.fields_for(cid, slot)
              if (j := _field_json(form.field(i), context)) is not None]  # fmt: skip
    intro = (
        "The two independent reviews disagree on the questions below. Answer them from the "
        "dossier; the earlier answers are not shown to you (blinded)."
        if slot == "3"
        else f"You are Adjudicator {slot}. Your review is independent and blind."
    )
    ids = {f["id"] for f in fields}
    draft = {k: v for k, v in flow3.draft(cid, me["id"]).items() if k in ids}
    return {**out, "mode": "open", "slot": slot, "text": intro, "fields": fields,
            "draft": draft,
            "can_ask_more": slot in ("1", "2")
            and svc.store.state(cid).state == State.ADJ_REVIEW}  # fmt: skip


class Answers(BaseModel):
    answers: dict[str, Any]


@router.post("/cases/{case_id}/review/draft")
def save_draft(cid: CaseId, body: Answers, me: Adjudicator, svc: Svc) -> dict[str, str]:
    svc.flow3.save_draft(cid, me["id"], body.answers)
    return {"text": "Draft saved. Only you can see it."}


class SignedAnswers(BaseModel):
    password: str
    answers: dict[str, Any]


@router.post("/cases/{case_id}/review/sign")
def sign_review(cid: CaseId, body: SignedAnswers, me: Adjudicator, svc: Svc) -> dict[str, str]:
    svc.flow3.sign_review(cid, me["id"], body.password, body.answers)
    return {"text": "Review signed"}


class MoreData(BaseModel):
    password: str
    text: str


@router.post("/cases/{case_id}/review/more-data")
def review_more_data(cid: CaseId, body: MoreData, me: Adjudicator, svc: Svc) -> dict:
    svc.flow3.request_more_data(cid, me["id"], body.password, body.text)
    return {"text": "Asked the site for more data. The reviews pause until it arrives."}


# -- assignments (CEC Coordinator) ------------------------------------------------------------


def _open_slots(rnd: Round, state: State) -> list[str]:
    slots = (
        ("1", "2") if state == State.ADJ_REVIEW else ("3",) if state == State.ADJ3_REVIEW else ()
    )
    return [s for s in slots if s not in rnd.signed]


def _shown_token(state: State, rnd: Round, free: list[str]) -> str:
    """What the reassignment form showed: if it changed
    before the click (a signature, another tab), the choice may name another review."""
    shown = [str(state), rnd.number, rnd.passes, dict(sorted(rnd.holders.items())),
             sorted(rnd.signed), free]  # fmt: skip
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:16]


def _choice(svc: Svc, cid: str, me: SessionPerson) -> dict[str, Any] | None:
    """The first round's adjudicators as chosen so far, and who may still be chosen: every
    adjudicator of the study, except one from the case's site (ASN-03)."""
    flow3 = svc.flow3
    if not flow3.waits_for_assignment(cid):
        return None
    names = _names(svc)
    chosen = flow3.chosen(cid)
    pool = flow3.pool(cid)
    adjudicators = [u for u in svc.users() if u["role"] == "adjudicator"]
    return {
        "required": REQUIRED,
        "chosen": [{"value": u, "label": names.get(u, u)} for u in chosen],
        "eligible": [{"value": u["id"], "label": u["name"]} for u in adjudicators
                     if u["id"] in pool and u["id"] not in chosen],
        "excluded": [{"label": u["name"], "why": "works at the case's site"}
                     for u in adjudicators if u["id"] not in pool],
        "package_ready": flow3.package_ready(cid),
        "can_assign": me["role"] in flow3.assigners(cid) and flow3.by_hand(cid),
    }  # fmt: skip


@router.get("/cases/{case_id}/assignments")
def assignments(cid: CaseId, me: AssignmentsReader, svc: Svc) -> dict[str, Any]:
    rnd = current_round(svc.store, cid)
    if rnd is None:
        return {"started": False, "choice": _choice(svc, cid, me)}
    state = svc.store.state(cid).state
    names = _names(svc)
    free = [u for u in svc.flow3.pool(cid) if u not in rnd.holders.values()]
    first = next(e for e in svc.store.events(cid) if e["type"] == "adjudication.assigned")
    return {
        "started": True,
        "assigned_by": names.get(first["actor"]),  # None: by round-robin, before P-65
        "is_coordinator": me["role"] == "cec_coordinator",
        "round": rnd.number,
        "passes": rnd.passes,
        "reviews": [{"slot": s, "who": names.get(rnd.holders[s], rnd.holders[s]),
                     "holder": rnd.holders[s], "signed": s in rnd.signed}
                    for s in ("1", "2", "3") if s in rnd.holders],
        "open_slots": _open_slots(rnd, state),
        "free": [{"value": u, "label": names.get(u, u)} for u in free],
        "token": _shown_token(state, rnd, free),
        "closed": state == State.CLOSED,
    }  # fmt: skip


class Chosen(BaseModel):
    adjudicators: list[str]


class Unchosen(BaseModel):
    adjudicator: str


def _chosen_words(svc: Svc, cid: str) -> str:
    n = len(svc.flow3.chosen(cid))
    left = REQUIRED - n
    return f"{n} of {REQUIRED} chosen." + (
        " Start the reviews when you are ready." if not left else f" Choose {left} more."
    )


@router.post("/cases/{case_id}/assignments/add")
def add_adjudicators(cid: CaseId, body: Chosen, me: Assigner, svc: Svc) -> dict[str, str]:
    svc.flow3.add_adjudicators(cid, me["id"], body.adjudicators)
    return {"text": _chosen_words(svc, cid)}


@router.post("/cases/{case_id}/assignments/remove")
def remove_adjudicator(cid: CaseId, body: Unchosen, me: Assigner, svc: Svc) -> dict[str, str]:
    svc.flow3.remove_adjudicator(cid, me["id"], body.adjudicator)
    name = _names(svc).get(body.adjudicator, body.adjudicator)
    return {"text": f"{name} taken off. {_chosen_words(svc, cid)}"}


@router.post("/cases/{case_id}/assignments/start")
def start_reviews(cid: CaseId, me: Assigner, svc: Svc) -> dict[str, str]:
    svc.flow3.start_reviews(cid, me["id"])
    return {"text": "Reviews started. Both adjudicators are notified."}


class Reassignment(BaseModel):
    slot: str
    to: str
    reason: str
    expected_from: str
    token: str


@router.post("/cases/{case_id}/assignments/reassign")
def reassign(cid: CaseId, body: Reassignment, me: Coordinator, svc: Svc) -> dict[str, str]:
    rnd = _round(svc, cid)
    free = [u for u in svc.flow3.pool(cid) if u not in rnd.holders.values()]
    if body.token != _shown_token(svc.store.state(cid).state, rnd, free):
        raise HTTPException(409, "Not reassigned: the assignments changed while the page was "
                                 "open. Check them and choose again.")  # fmt: skip
    svc.flow3.reassign(cid, me["id"], body.slot, body.to, body.reason,
                       expected_from=body.expected_from)  # fmt: skip
    return {"text": f"Review reassigned to {_names(svc).get(body.to, body.to)}."}


class Readjudication(BaseModel):
    password: str
    reason: str


@router.post("/cases/{case_id}/readjudicate")
def readjudicate(cid: CaseId, body: Readjudication, me: Coordinator, svc: Svc) -> dict:
    svc.flow4.start_readjudication(cid, me["id"], body.password, body.reason)
    return {"text": "Re-adjudication started"}


# -- the committee ----------------------------------------------------------------------------


def _committee_member(me: Me, svc: Svc) -> SessionPerson:
    """The Coordinator records the meeting; the Chair signs the consensus."""
    if me["role"] == "cec_coordinator" or (me["role"] == "adjudicator"
                                           and me["id"] == svc.flow3.chair()):  # fmt: skip
        return me
    raise HTTPException(403, "This step is for the CEC Coordinator or the committee's Chair.")


Member = Annotated[SessionPerson, Depends(_committee_member)]


@router.get("/cases/{case_id}/committee")
def committee(cid: CaseId, me: Member, svc: Svc) -> dict[str, Any]:
    state = svc.store.state(cid).state
    rnd = current_round(svc.store, cid)
    if state != State.CEC_MEETING or rnd is None:
        return {"waiting": False, "text": "This case is not waiting for the committee."}
    flow3, store, names = svc.flow3, svc.store, _names(svc)
    form = flow3.form(cid)
    fields = flow3.committee_fields(cid)
    answers = {s: store.get_json(cid, e["data"]["answers"]["path"]) for s, e in rnd.signed.items()}
    slots = sorted(answers)
    rows = [{"Question": form.field(f).label,
             **{f"Adjudicator {s}": form.field(f).words(answers[s].get(f)) if f in answers[s]
                else "" for s in slots}} for f in fields]  # fmt: skip
    rationales = [{"slot": s, "question": form.field(f).label, "text": a[f]}
                  for s, a in sorted(answers.items()) for f in form.note_ids
                  if a.get(f)]  # fmt: skip
    meeting = rnd.meeting
    resumed = [e for e in store.events(cid) if e["type"] == "committee.resumed"]
    stale = bool(meeting is not None and resumed and resumed[-1]["seq"] > meeting["seq"])
    chair = flow3.chair()
    out: dict[str, Any] = {
        "waiting": True,
        "open_fields": rows,
        "rationales": rationales,
        "resumed": bool(resumed),
        "chair": names.get(chair or "", ""),
        "quorum": flow3.cfg.get("quorum", 3),
        "is_coordinator": me["role"] == "cec_coordinator",
        "meeting": None,
    }
    if me["role"] == "cec_coordinator":
        out["members"] = [
            {"value": u, "label": names.get(u, u)}
            for u, v in flow3.users().items()
            if v["role"] == "adjudicator"
        ]
        out["decisions"] = [_field_json(form.field(f)) for f in fields]
        out["today"] = date.today().isoformat()  # fmt: skip
    if meeting is not None:
        record = store.get_json(cid, meeting["data"]["meeting"]["path"])
        out["meeting"] = {
            "held_on": wording.date_words(record["held_on"]),
            "attendees": ", ".join(names.get(a, a) for a in record["attendees"]),
            "quorum_met": record["quorum_met"],
            "summary": record["summary"],
            "decisions": [{"Question": form.field(f).label, "Decision": form.field(f).words(v)}
                          for f, v in record["decisions"].items()],
            "stale": stale,
            "can_sign": me["id"] == chair and record["quorum_met"] and not stale,
            "ref": meeting["data"]["meeting"],
        }  # fmt: skip
    return out


class Meeting(BaseModel):
    held_on: str
    attendees: list[str]
    summary: str
    decisions: dict[str, Any]


@router.post("/cases/{case_id}/committee/meeting")
def record_meeting(cid: CaseId, body: Meeting, me: Coordinator, svc: Svc) -> dict[str, str]:
    met = svc.flow3.record_meeting(cid, me["id"], held_on=body.held_on, attendees=body.attendees,
                                   summary=body.summary, decisions=body.decisions)  # fmt: skip
    if met:
        return {"text": "Meeting recorded. The Chair is asked to sign."}
    return {"text": "Meeting recorded without a quorum, so the Chair is not asked to sign. "
                    "A quorum needs enough adjudicators, the Chair among them."}  # fmt: skip


@router.post("/cases/{case_id}/committee/more-data")
def committee_more_data(cid: CaseId, body: MoreData, me: Coordinator, svc: Svc) -> dict:
    svc.flow3.request_more_data(cid, me["id"], body.password, body.text)
    return {"text": "Sent the request. The site gets a query."}


class Consensus(BaseModel):
    password: str
    shown: dict[str, Any]


@router.post("/cases/{case_id}/committee/consensus")
def sign_consensus(cid: CaseId, body: Consensus, me: Adjudicator, svc: Svc) -> dict[str, str]:
    svc.flow3.sign_consensus(cid, me["id"], body.password, shown=body.shown)
    return {"text": "Consensus signed"}


# -- outcome ----------------------------------------------------------------------------------


def _export_words(svc: Svc, cid: str, rnd_number: int) -> str | None:
    events = svc.store.events(cid)
    sent = [e for e in events if e["type"] == "export.sent" and e["data"]["round"] == rnd_number]
    if not sent:
        return None
    name = f"{cid}_round{rnd_number}.csv"
    acked = [e for e in events if e["type"] == "export.acknowledged"
             and e["data"]["ack"]["file"] == name]  # fmt: skip
    corr = " as a correction of the earlier export" if sent[0]["data"]["correction"] else ""
    ack = "; not acknowledged yet"
    if acked:
        a = acked[0]
        ack = (
            f"; acknowledged by the {a['data']['ack']['receiver']} on {wording.date_words(a['at'])}"
        )
    return f"Exported to the EDC{corr} ({sent[0]['data']['to']}){ack}."


def _outcome_rows(record: dict[str, Any]) -> list[dict[str, str]]:
    return [{"Question": v["label"], "Final answer": v["words"], "Decided by": HOW[v["how"]],
             "Signed by": "; ".join(f"{x['role']}: {x['signer']}" for x in v["sources"])}
            for v in record["values"].values()]  # fmt: skip


class SignOff(BaseModel):
    password: str
    shown: dict[str, Any]


@router.post("/cases/{case_id}/outcome/sign-off")
def sign_off(cid: CaseId, body: SignOff, me: Adjudicator, svc: Svc) -> dict[str, str]:
    """Only the committee Chair signs the outcome off (P-65); Flow4 checks the designation."""
    svc.flow4.sign_off(cid, me["id"], body.password, shown=body.shown)
    return {"text": "Outcome signed off. It is exported to the EDC next."}


@router.get("/cases/{case_id}/outcome")
def outcome(cid: CaseId, me: NotSite, svc: Svc) -> dict[str, Any]:
    """Rounds, reviews and the outcome with where each value came from (OUT-01, RDJ-05); an
    adjudicator sees who reviewed and the outcome only once the reviews are closed (ACC-02)."""
    out: dict[str, Any] = {"package": _flow2_package(svc, cid)}
    rnd = current_round(svc.store, cid)
    if rnd is None:
        return {**out, "started": False,
                "text": "Not started yet. Reviews are assigned once the case is ready for "
                        "adjudication."}  # fmt: skip
    state = svc.store.state(cid).state
    names = _names(svc)
    hidden = me["role"] == "adjudicator" and state in REVIEWING
    reviews = [{"slot": s, "who": names.get(u, u), "signed": s in rnd.signed}
               for s, u in sorted(rnd.holders.items())]  # fmt: skip
    out |= {"started": True, "round": rnd.number, "passes": rnd.passes, "state": state_words(state),
            "reviews": [] if hidden else reviews, "hidden": hidden, "outcomes": []}  # fmt: skip
    if hidden:
        return out
    chair = svc.flow3.chair()
    if state == State.OUTCOME:  # P-65: the committee Chair signs it off; others read it
        proposed, ref = svc.flow4.proposed(cid)
        signed = svc.flow4.signed_off(cid)
        out["sign_off"] = {
            "rows": _outcome_rows(proposed),
            "related": bool(proposed["related"]),
            "chair": names.get(chair or "", "the committee Chair"),
            "can_sign": me["id"] == chair and signed is None,
            "signed": f"Signed off by {signed['signature']['signer']} on {_when(signed['at'])}."
            if signed else None,
            "shown": ref,
        }  # fmt: skip
    for o in reversed(outcomes(svc.store, cid)):
        record = svc.store.get_json(cid, o["outcome"]["path"])
        off = o.get("signed_off")
        out["outcomes"].append({
            "round": o["round"],
            "superseded": o["superseded"],
            "signed_off": f"Signed off by {off['signer']}, committee Chair." if off else None,
            "rows": _outcome_rows(record),
            "related": bool(record["related"]),
            "export": _export_words(svc, cid, o["round"]),
            "note": f"Derivation {record['derivation']}, form {record['form']['id']} "
                    f"version {record['form']['version']}.",
        })  # fmt: skip
    return out


def _flow2_package(svc: Svc, cid: str) -> dict[str, Any] | None:
    """What the site signed and sent (the Flow 2 manifest): who, when and which redacted
    files, by name and page count."""
    manifest = read_manifest(svc.store, cid)
    if manifest is None:
        return None
    s = manifest["submission"]
    files = []
    for d in manifest["documents"]:
        pages = f", {d['pages']} page{'s' if d['pages'] != 1 else ''}" if d["pages"] else ""
        files.append(d["path"].rsplit("/", 1)[-1] + pages)
    return {"signed": f"Signed by {s['signer']} on {_when(s['signed_at'])}: "
                      f"{s['meaning'].split('— ')[-1]}.", "files": files}  # fmt: skip


# -- "Adjudication needed?" (P-69, confirmed by a person since P-70) -----------------------------

SafetySpecialist = Annotated[SessionPerson, Depends(role("safety_specialist"))]


@router.get("/cases/{case_id}/required")
def required(cid: CaseId, me: SafetySpecialist, svc: Svc) -> dict[str, Any]:
    """What the study's rules said about the case's need for adjudication, and what the
    Safety Specialist decided: confirm it closes, or send it to adjudication."""
    checked = svc.flow3.required_check(cid)
    if checked is None:
        return {"checked": False, "text": "The study's rules have not been checked on this case."}
    events = svc.store.events(cid)
    decided = next((e for e in events if e["type"] in ("adjudication.not_required",
                                                        "adjudication.required_overridden")),
                   None)  # fmt: skip
    results = checked["data"].get("results") or []
    names = _names(svc)
    return {
        "checked": True,
        "required": checked["data"]["required"],
        "rules": [{"Rule": r.get("description") or r.get("id", ""),
                   "Result": "Met" if r.get("passed") else "Not met"}
                  for r in results if isinstance(r, dict)],  # fmt: skip
        "can_decide": svc.flow3.waits_for_required_confirmation(cid),
        "decided": None if decided is None else {
            "closed": decided["type"] == "adjudication.not_required",
            "by": names.get(decided["actor"], decided["actor"]),
            "when": _when(decided["at"]),
            "reason": decided["data"].get("reason", ""),
        },
    }  # fmt: skip


class NotRequired(BaseModel):
    password: str
    reason: str


@router.post("/cases/{case_id}/required/confirm")
def confirm_not_required(cid: CaseId, body: NotRequired, me: SafetySpecialist,
                         svc: Svc) -> dict[str, str]:  # fmt: skip
    svc.flow3.confirm_not_required(cid, me["id"], body.password, body.reason)
    return {"text": "Signed: the case needs no adjudication. It is closed, reviewed but not "
                    "adjudicated."}  # fmt: skip


class SendOn(BaseModel):
    reason: str


@router.post("/cases/{case_id}/required/send")
def send_to_adjudication(cid: CaseId, body: SendOn, me: SafetySpecialist,
                         svc: Svc) -> dict[str, str]:  # fmt: skip
    svc.flow3.send_to_adjudication(cid, me["id"], body.reason)
    return {"text": "Sent to adjudication. Its adjudicators are assigned next."}
