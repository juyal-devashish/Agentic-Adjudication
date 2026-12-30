"""Study setup in the web app (P-69, docs/study-configuration.md): the study's versioned
configuration. Every member reads it; the Database Programmer edits the draft one tab at a
time, sees the go-live check and submits a version with a reason; the Admin or another
Database Programmer approves it, with the date it takes effect, or rejects it (CFG-02,
P-70, P-74); and the Database Programmer moves a case in progress to another version. The
EDC's webhook is here too: it starts a pull, authenticated by a token from the environment,
without a session."""

from __future__ import annotations

import hmac
import os
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from adjud import roles, wording
from adjud.ae_form import KIND_WORDS
from adjud.api.access import Me, SessionPerson, Svc, permission, platform
from adjud.edc_pull import EdcRefused, pull
from adjud.form_store import FormStore
from adjud.intake import OPTIONAL_COLUMNS, REQUIRED_COLUMNS
from adjud.study_config import (
    ALWAYS_ON,
    EDC_WORDS,
    FREQUENCY_WORDS,
    SECTION_WORDS,
    STEP_WORDS,
    STRATEGY_WORDS,
    ConfigStore,
    pinned_version,
)
from adjud.study_setup import blocking, check
from adjud.workflow import State, state_words

router = APIRouter(prefix="/api")

Manager = Annotated[SessionPerson, Depends(permission(roles.MANAGE_STUDY))]
Approver = Annotated[SessionPerson, Depends(permission(roles.APPROVE_CONFIG))]
WEBHOOK_ACTOR = "system:edc_webhook"
WEBHOOK_TOKEN_ENV = "ADJUD_EDC_WEBHOOK_TOKEN"  # noqa: S105 - the name, not a secret


def configs(svc: Svc) -> ConfigStore:
    return ConfigStore(svc.paths, svc.study)


def _name(svc: Svc, user_id: str) -> str:
    u = svc.user(user_id)
    return u["name"] if u else user_id


def rule_fields(svc: Svc) -> list[dict[str, str]]:
    """What a rule can test: the AE record's columns and the subject's demographics."""
    labels = dict(wording.AE_FIELDS)
    out = [{"value": c, "label": labels.get(c, c.replace("_", " ").capitalize())}
           for c in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS)]  # fmt: skip
    related = svc.paths.study_config(svc.study) / "related_data.yaml"
    demo = (
        (yaml.safe_load(related.read_text()) or {}).get("demographics", {})
        if related.exists()
        else {}
    )
    for f in demo.get("fields") or []:
        out.append({"value": f, "label": f"{f.replace('_', ' ').capitalize()} (demographics)"})
    return out


# Blinding (ACC-02): a site and an adjudicator never learn who adjudicates, so the pools'
# members, the adjudicators and the case moves are left out of what they read.
BLINDED = ("site", "adjudicator")


def _scrub(cfg: dict[str, Any]) -> dict[str, Any]:
    out = {**cfg, "assignment": {**cfg["assignment"]}}
    out["assignment"]["pools"] = [{**p, "adjudicators": []} for p in cfg["assignment"]["pools"]]
    return out


def _setup(svc: Svc, me: SessionPerson) -> dict[str, Any]:
    store = configs(svc)
    may_edit = roles.may(me["role"], roles.MANAGE_STUDY)
    may_approve = roles.may(me["role"], roles.APPROVE_CONFIG)  # the Admin too (P-74)
    blinded = me["role"] in BLINDED
    draft, changed = store.draft()
    in_force = store.published()
    latest = store.latest()
    waiting = store.pending() if may_edit or may_approve else None
    approvers = [u for u in svc.users() if roles.may(u["role"], roles.APPROVE_CONFIG)]
    findings = check(svc.paths, svc.study, draft)
    if not may_edit:  # the version in force only: an unpublished draft is not theirs to read
        draft, changed = store.current(), False
        findings = check(svc.paths, svc.study, draft)
    members = svc.users()
    forms = FormStore(svc.paths, svc.study)
    ae = forms.in_use("ae")
    scrub = _scrub if blinded else (lambda c: c)
    return {
        "study": svc.study,
        "may_edit": may_edit,
        "may_approve": may_approve,
        "blinded": blinded,
        "draft": scrub(draft.model_dump(mode="json")),
        "draft_changed": may_edit and (changed or in_force is None),
        "in_force": None if in_force is None else {
            "version": in_force.version, "at": in_force.at, "by": _name(svc, in_force.by),
            "reason": in_force.reason, "config": scrub(in_force.config.model_dump(mode="json"))},
        "versions": [{"version": v.version, "at": v.at, "by": _name(svc, v.by),
                      "reason": v.reason,
                      "approved_by": _name(svc, v.approved_by) if v.approved_by else None,
                      "effective_from": v.effective_from,
                      "in_force": in_force is not None and v.version == in_force.version,
                      "scheduled": in_force is None or v.version > in_force.version}
                     for v in store.versions()],
        "next_version": (latest.version if latest else 0) + 1,
        "pending": None if waiting is None else {
            "number": waiting.number, "at": waiting.at, "by": _name(svc, waiting.by),
            "mine": waiting.by == me["id"], "reason": waiting.reason,
            "changes": waiting.changes},
        "approvers": len(approvers),
        "check": [f.as_dict() for f in findings if not (blinded and f.tab == "assignment")],
        "ready": not blocking(findings),
        "words": {"sections": SECTION_WORDS, "steps": STEP_WORDS, "always_on": ALWAYS_ON,
                  "strategies": STRATEGY_WORDS, "edc": EDC_WORDS,
                  "frequencies": FREQUENCY_WORDS, "forms": KIND_WORDS},
        "adjudicators": [] if blinded else [
            {"id": u["id"], "name": u["name"], "chair": bool(u.get("chair"))}
            for u in members if u["role"] == "adjudicator"],
        "sites": sorted({str(u["site"]) for u in members
                         if u["role"] == "site" and u.get("site")}),
        "forms": [{"id": f.form_id, "kind": f.kind, "title": f.title,
                   "version": f.latest.version if f.latest else None}
                  for f in forms.forms().values()],
        "rule_fields": rule_fields(svc),
        "variables": [{"id": f["id"], "label": f["label"], "source": f.get("source") or ""}
                      for s in (ae[1]["form"]["sections"] if ae else []) for f in s["fields"]],
    }  # fmt: skip


@router.get("/study-config")
def get_setup(me: Me, svc: Svc) -> dict[str, Any]:
    return _setup(svc, me)


class SectionBody(BaseModel):
    body: dict[str, Any]


@router.put("/study-config/{section}")
def save_section(section: str, req: SectionBody, me: Manager, svc: Svc) -> dict[str, Any]:
    configs(svc).save_section(me["id"], section, req.body)
    return _setup(svc, me)


class ReasonBody(BaseModel):
    reason: str


class ApproveBody(BaseModel):
    effective_from: str | None = None  # ISO UTC; now when left out


@router.post("/study-config/submit")
def submit(req: ReasonBody, me: Manager, svc: Svc) -> dict[str, Any]:
    store = configs(svc)
    draft, _ = store.draft()
    store.submit(me["id"], req.reason, blocking(check(svc.paths, svc.study, draft)))
    return {
        **_setup(svc, me),
        "message": "Submitted: a second person approves it before it is in force.",
    }


@router.post("/study-config/approve")
def approve(req: ApproveBody, me: Approver, svc: Svc) -> dict[str, Any]:
    store = configs(svc)
    waiting = store.pending()
    problems = blocking(check(svc.paths, svc.study, waiting.config)) if waiting else []
    v = store.approve(me["id"], problems, req.effective_from)
    now = store.published()
    when = ("now" if now is not None and now.version == v.version
            else f"from {v.effective_from}")  # fmt: skip
    return {**_setup(svc, me), "message": f"Version {v.version} approved: in force {when}."}


@router.post("/study-config/reject")
def reject(req: ReasonBody, me: Approver, svc: Svc) -> dict[str, Any]:
    configs(svc).reject(me["id"], req.reason)
    return {**_setup(svc, me), "message": "Rejected: the draft stays for its author to change."}


@router.post("/study-config/withdraw")
def withdraw(me: Manager, svc: Svc) -> dict[str, Any]:
    configs(svc).withdraw(me["id"])
    return {**_setup(svc, me), "message": "Withdrawn: the draft is yours to change."}


@router.get("/study-config/audit")
def audit(me: Me, svc: Svc) -> dict[str, Any]:
    """Who changed what, when, and why: the configuration log, newest first."""
    words = {"config.draft_saved": "Draft saved",
             "config.submitted": "Version submitted for approval",
             "config.published": "Version approved", "config.rejected": "Version rejected",
             "config.withdrawn": "Submission withdrawn",
             "config.case_migrated": "Case moved to another version"}  # fmt: skip
    blinded = me["role"] in BLINDED
    out = []
    for e in reversed(configs(svc).entries()):
        d = e.get("data") or {}
        changes = d.get("changes") or []
        if blinded:
            if e["type"] == "config.case_migrated":
                continue
            changes = [c for c in changes if not c["setting"].startswith("assignment.pools")]
        out.append({"at": e["at"], "by": _name(svc, e["actor"]),
                    "what": words.get(e["type"], e["type"]),
                    "section": SECTION_WORDS.get(d.get("section", ""), ""),
                    "version": d.get("version"), "case": d.get("case"),
                    "from": d.get("from"), "to": d.get("to"), "reason": e.get("reason") or "",
                    "changes": changes})  # fmt: skip
    return {"entries": out}


@router.get("/study-config/cases")
def case_versions(me: Manager, svc: Svc) -> dict[str, Any]:
    """Each case still in progress with the configuration version it runs on (IDs only)."""
    out = []
    for cs in svc.store.list_case_states():
        if cs.state in (State.CLOSED, State.WITHDRAWN):
            continue
        out.append({"case_id": cs.case_id, "state": state_words(cs.state),
                    "version": pinned_version(svc.store.events(cs.case_id))})  # fmt: skip
    return {"cases": out}


class MigrateBody(BaseModel):
    case_id: str
    to: int
    reason: str


@router.post("/study-config/migrate")
def migrate(req: MigrateBody, me: Manager, svc: Svc) -> dict[str, Any]:
    if req.case_id not in svc.store.list_cases():
        raise HTTPException(404, f"There is no case {req.case_id} in study {svc.study}.")
    svc.flow3.migrate(req.case_id, me["id"], req.to, req.reason)
    return {"message": f"{req.case_id} now runs on version {req.to}.", **case_versions(me, svc)}


# -- the EDC's webhook ----------------------------------------------------------------------


@router.post("/edc/{study}/webhook")
def webhook(study: str, request: Request,
            x_webhook_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:  # fmt: skip
    """The EDC tells us records changed: pull now. Only for a study whose configuration
    says "Live, when the EDC calls us", with the token in ADJUD_EDC_WEBHOOK_TOKEN."""
    expected = os.environ.get(WEBHOOK_TOKEN_ENV, "")
    if not expected:
        raise HTTPException(503, "The webhook is not set up: no token in the environment.")
    if not x_webhook_token or not hmac.compare_digest(x_webhook_token, expected):
        raise HTTPException(401, "Wrong or missing webhook token.")
    plat = platform(request)
    if study not in plat.studies.studies():
        raise HTTPException(404, f"There is no study {study}.")
    svc = plat.services(study)
    if svc.pipe.config.current().edc.frequency != "webhook":
        raise HTTPException(409, f"Study {study} does not take records from a webhook.")
    try:
        results = pull(svc.pipe, WEBHOOK_ACTOR)
    except EdcRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"files": len(results), "new_cases": sum(r.new_cases for r in results)}
