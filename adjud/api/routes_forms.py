"""Study forms in the web app (plan P-62, P-66; docs/form-builder.md): the builder and
library of the Database Programmer (P-74; was shared with the Study Administrator,
P-65), for every kind of form (AE, adjudication, safety assessment); and a case's AE form,
filled from its data, that the Data Manager submits and the Safety Specialist and CEC
Coordinator read. Adjudicators read the AE form inside their review (routes_flow34)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from adjud import roles, wording
from adjud.ae_form import ADJUDICATION_TYPES, KIND_WORDS, TYPE_WORDS, AeFormDef, FormKind, sources
from adjud.api.access import CaseId, SessionPerson, Svc, permission, role
from adjud.case_ae_form import AeFormInvalid, case_form, data_of, submit
from adjud.form_store import FormStore, library
from adjud.intake import OPTIONAL_COLUMNS, REQUIRED_COLUMNS
from adjud.paths import DataPaths

router = APIRouter(prefix="/api")

Admin = Annotated[SessionPerson, Depends(permission(roles.BUILD_FORMS))]
Filler = Annotated[SessionPerson, Depends(role("data_manager"))]
Reader = Annotated[
    SessionPerson, Depends(role("data_manager", "safety_specialist", "cec_coordinator"))
]


def store(svc: Svc) -> FormStore:
    return FormStore(svc.paths, svc.study)


def catalogue(svc: Svc) -> list[dict[str, str]]:
    return field_sources(svc.paths, svc.study)


def field_sources(paths: DataPaths, study: str) -> list[dict[str, str]]:
    """What a field can be filled from in this study (no field names in code: the import
    template's columns and the demographics `related_data.yaml` names)."""
    labels = dict(wording.AE_FIELDS)
    columns = [(c, labels.get(c, c.replace("_", " ").capitalize()))
               for c in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS)]  # fmt: skip
    related = paths.study_config(study) / "related_data.yaml"
    demo = (
        (yaml.safe_load(related.read_text()) or {}).get("demographics", {})
        if related.exists()
        else {}
    )
    return sources(columns, list(demo.get("fields") or []))


def source_set(svc: Svc) -> set[str]:
    return {s["value"] for s in catalogue(svc)}


def related(svc: Svc) -> dict[str, str] | None:
    """The answer that tells pharmacovigilance (study.yaml `adjudication.related`)."""
    return svc.flow3.cfg.get("related") or None


def form_json(form: AeFormDef) -> dict[str, Any]:
    body = form.model_dump()
    for section in body["sections"]:
        for f in section["fields"]:
            f["options"] = [{"value": v, "label": label} for v, label in f["options"]]
    return body


def name_of(svc: Svc, user_id: str) -> str:
    found = svc.user(user_id)
    return found["name"] if found else user_id


# -- the library and the study's forms (Database Programmer) --------------------------------


def in_use_by_kind(fs: FormStore) -> dict[str, dict[str, Any] | None]:
    """The study's form of each kind: the version of that kind published most recently."""
    out: dict[str, dict[str, Any] | None] = {}
    for kind in KIND_WORDS:
        current = fs.in_use(kind)  # type: ignore[arg-type]
        out[kind] = (
            {"form_id": current[0].form_id, "version": current[0].version} if current else None
        )
    return out


def in_use_version(fs: FormStore, kind: FormKind, form_id: str) -> int | None:
    current = fs.in_use(kind)
    return current[0].version if current and current[0].form_id == form_id else None


@router.get("/forms")
def forms_home(_me: Admin, svc: Svc) -> dict[str, Any]:
    fs = store(svc)
    out = []
    for f in fs.forms().values():
        draft = fs.body(f.draft["path"])
        published = fs.published_body(f.latest) if f.latest else None
        out.append({
            "form_id": f.form_id, "kind": f.kind, "kind_words": KIND_WORDS[f.kind],
            "title": f.title, "based_on": f.based_on,
            "fields": len(AeFormDef(**draft).fields),
            "versions": len(f.versions),
            "latest": f.latest.version if f.latest else None,
            "unpublished_changes": published != draft,
            "in_use": in_use_version(fs, f.kind, f.form_id),
            "changed_at": f.draft_at,
        })  # fmt: skip
    return {
        "study": svc.study,
        "kinds": [{"value": k, "label": v} for k, v in KIND_WORDS.items()],
        "library": [{"id": t.form_id, "kind": t.kind, "title": t.title,
                     "description": t.description, "sections": len(t.sections),
                     "fields": len(t.fields)}
                    for t in library(svc.paths)],
        "forms": out,
        "in_use": in_use_by_kind(fs),
    }  # fmt: skip


@router.get("/forms/catalogue")
def form_catalogue(_me: Admin, svc: Svc) -> dict[str, Any]:
    """The field types (all, and those an adjudication form can ask) and the case data a
    field can be filled from."""
    return {"types": [{"value": k, "label": v} for k, v in TYPE_WORDS.items()],
            "adjudication_types": list(ADJUDICATION_TYPES),
            "sources": catalogue(svc)}  # fmt: skip


@router.get("/forms/library/{template_id}")
def library_template(template_id: str, _me: Admin, svc: Svc) -> dict[str, Any]:
    for t in library(svc.paths):
        if t.form_id == template_id:
            return form_json(t)
    raise HTTPException(404, f"There is no template {template_id} in the library.")


class NewForm(BaseModel):
    form_id: str
    title: str = ""
    template: str | None = None
    kind: FormKind = "ae"  # from scratch; a template brings its own


@router.post("/forms")
def create_form(body: NewForm, me: Admin, svc: Svc) -> dict[str, Any]:
    f = store(svc).create(me["id"], body.form_id, body.title, body.template, body.kind)
    return {"form_id": f.form_id, "text": f"{f.title} created"}


def _history(svc: Svc, fs: FormStore, form_id: str) -> list[dict[str, Any]]:
    words = {"form.created": "Created", "form.draft_saved": "Draft saved",
             "form.published": "Published"}  # fmt: skip
    out = []
    for rec in fs.entries():
        d = rec["data"]
        if d.get("form_id") != form_id:
            continue
        what = words.get(rec["type"], rec["type"])
        if rec["type"] == "form.created":
            what += (
                f" from the library ({d['based_on'].split(':', 1)[1]})"
                if d.get("based_on")
                else " from scratch"
            )
        if rec["type"] == "form.published":
            what = f"Version {d['version']} published"
        out.append({"at": rec["at"], "who": name_of(svc, rec["actor"]), "what": what,
                    "reason": rec.get("reason") or ""})  # fmt: skip
    return list(reversed(out))


@router.get("/forms/{form_id}")
def form_detail(form_id: str, _me: Admin, svc: Svc) -> dict[str, Any]:
    fs = store(svc)
    f = fs.form(form_id)
    draft = fs.draft(form_id)
    return {
        "form_id": form_id,
        "kind": f.kind,
        "kind_words": KIND_WORDS[f.kind],
        "draft": form_json(draft),
        "problems": draft.problems(source_set(svc), related(svc)),
        "versions": [{"version": v.version, "at": v.at, "by": name_of(svc, v.by),
                      "reason": v.reason} for v in reversed(f.versions)],
        "in_use": in_use_version(fs, f.kind, form_id),
        "unpublished_changes": not f.latest or fs.published_body(f.latest) != draft.model_dump(),
        "history": _history(svc, fs, form_id),
    }  # fmt: skip


@router.get("/forms/{form_id}/versions/{number}")
def form_version(form_id: str, number: int, _me: Admin, svc: Svc) -> dict[str, Any]:
    _meta, body = store(svc).version(form_id, number)
    return {**body, "form": form_json(AeFormDef(**body["form"]))}


class Draft(BaseModel):
    form: dict[str, Any]


@router.put("/forms/{form_id}/draft")
def save_draft(form_id: str, body: Draft, me: Admin, svc: Svc) -> dict[str, Any]:
    form = store(svc).save_draft(me["id"], form_id, body.form)
    return {"text": "Draft saved", "problems": form.problems(source_set(svc), related(svc))}


class Publish(BaseModel):
    reason: str


@router.post("/forms/{form_id}/publish")
def publish(form_id: str, body: Publish, me: Admin, svc: Svc) -> dict[str, Any]:
    fs = store(svc)
    v = fs.publish(me["id"], form_id, body.reason, source_set(svc), related(svc))
    uses = {
        "ae": f"{svc.study} cases now use it.",
        "adjudication": f"Adjudication rounds that start from now on in {svc.study} use it; "
        "reviews already under way keep their round's version.",
        "safety_assessment": f"It is now the safety assessment form of {svc.study}.",
    }[fs.form(form_id).kind]
    return {"version": v.version, "text": f"Version {v.version} published. {uses}"}


# -- a case's AE form ---------------------------------------------------------------------------


def _case_data(svc: Svc, cid: str) -> tuple[dict[str, Any], dict[str, str]]:
    snap = svc.pipe.latest_snapshot(cid)
    return data_of(svc.store, cid, svc.site_name(snap["site_id"]))


@router.get("/cases/{case_id}/ae-form")
def ae_form(cid: CaseId, me: Reader, svc: Svc) -> dict[str, Any]:
    data, _ref = _case_data(svc, cid)
    cf = case_form(svc.store, store(svc), cid, data)
    if cf is None:
        return {"available": False,
                "text": f"Study {svc.study} has no published AE form yet. The Database "
                        "Programmer builds and publishes it under Study forms."}  # fmt: skip
    state = svc.store.state(cid).state
    return {
        "available": True,
        "form": form_json(cf.form),
        "form_id": cf.form_id,
        "version": cf.version,
        "bound": cf.bound,
        "values": cf.values,
        "filled": cf.filled,
        "origins": cf.origins,
        "notes": cf.notes,
        "can_submit": me["role"] == "data_manager" and state.value != "WITHDRAWN",
        "submissions": [{"at": e["at"], "by": name_of(svc, e["actor"]),
                         "version": e["data"]["version"], "reason": e.get("reason") or ""}
                        for e in reversed(cf.submissions)],
    }  # fmt: skip


class Submission(BaseModel):
    answers: dict[str, Any]
    form_id: str
    version: int
    reason: str | None = None


@router.post("/cases/{case_id}/ae-form")
def submit_ae_form(cid: CaseId, body: Submission, me: Filler, svc: Svc) -> dict:
    data, ref = _case_data(svc, cid)
    try:
        ev = submit(svc.store, store(svc), cid, me["id"], body.answers,
                    (body.form_id, body.version), data, ref,
                    datetime.now(UTC).date(), body.reason)  # fmt: skip
    except AeFormInvalid as exc:
        raise HTTPException(422, {"text": "Some fields need attention.",
                                  "errors": exc.errors}) from exc  # fmt: skip
    return {"text": f"AE form submitted (version {ev['data']['version']})"}
