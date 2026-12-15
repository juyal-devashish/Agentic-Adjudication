"""A case's AE form (plan P-62, docs/form-builder.md section 5).

Until the Data Manager first submits it, a case shows the study's current form, filled
from the case's data. The first submission binds the case to that version: a copy is
stored in the case and referenced by path and SHA-256 from the event, as the adjudication
form is for a round (P-43, CFG-02). Later versions never change a bound case.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from adjud.ae_form import AeFormDef, case_data, fill, origins
from adjud.events import EventDraft
from adjud.form_store import FormRefused, FormStore
from adjud.store import FileCaseStore

EVENT = "ae_form.submitted"


class AeFormInvalid(Exception):
    """A submission with field problems: {variable: sentence}."""

    def __init__(self, errors: dict[str, str]):
        super().__init__(f"{len(errors)} field(s) need attention")
        self.errors = errors


@dataclass
class CaseForm:
    form: AeFormDef
    form_id: str
    version: int
    bound: bool  # the case has submitted this version and keeps it
    filled: dict[str, Any]  # the values filled from the case's data
    notes: list[str]  # EDC values that could not be used
    values: dict[str, Any]  # the last submission, or the filled values
    origins: dict[str, str | None]
    submissions: list[dict[str, Any]]  # each submission's event: who, when, why


def submissions(store: FileCaseStore, case_id: str) -> list[dict[str, Any]]:
    return [e for e in store.events(case_id) if e["type"] == EVENT]


def data_of(store: FileCaseStore, case_id: str,
            site_name: str) -> tuple[dict[str, Any], dict[str, str]]:  # fmt: skip
    """The values a field's source can name for this case (the latest AE snapshot, the
    related EDC data pulled at creation, the case itself), and the snapshot's reference."""
    snapshot_ref: dict[str, str] = {}
    related: dict[str, Any] = {}
    for e in store.events(case_id):
        if e["type"] in ("case.created", "source.changed"):
            snapshot_ref = e["data"]["snapshot"]
        elif e["type"] == "edc.related_data_pulled":
            related = store.get_json(case_id, e["data"]["related_data"]["path"])
    snapshot = store.get_json(case_id, snapshot_ref["path"])
    data = case_data(snapshot, related, {"case_id": case_id, "site_name": site_name})
    return data, snapshot_ref


def case_form(store: FileCaseStore, forms: FormStore, case_id: str,
              data: dict[str, Any]) -> CaseForm | None:  # fmt: skip
    """The form this case shows; None if the study has published none yet."""
    subs = submissions(store, case_id)
    if subs:
        last = subs[-1]["data"]
        body = store.get_json(case_id, last["form"]["path"])
        form, form_id, number = AeFormDef(**body["form"]), last["form_id"], last["version"]
    else:
        current = forms.in_use("ae")
        if current is None:
            return None
        meta, body = current
        form, form_id, number = AeFormDef(**body["form"]), meta.form_id, meta.version
    filled, notes = fill(form, data)
    if subs:
        stored = store.get_json(case_id, subs[-1]["data"]["values"]["path"])
        values, made = stored["values"], stored["origins"]
    else:
        values = {f.id: filled.get(f.id) for f in form.fields}
        made = origins(values, filled)
    return CaseForm(form=form, form_id=form_id, version=number, bound=bool(subs),
                    filled=filled, notes=notes, values=values, origins=made,
                    submissions=subs)  # fmt: skip


def submit(
    store: FileCaseStore,
    forms: FormStore,
    case_id: str,
    actor: str,
    answers: dict[str, Any],
    shown: tuple[str, int],
    data: dict[str, Any],
    snapshot_ref: dict[str, str],
    today: date,
    reason: str | None = None,
) -> dict[str, Any]:
    """Check and store a submission. `shown` is the (form, version) the person filled in:
    if the case's form is not that version any more, nothing is stored. A second
    submission needs a reason (AUD-01)."""
    current = case_form(store, forms, case_id, data)
    if current is None:
        raise FormRefused("The study has no published AE form yet.")
    if (current.form_id, current.version) != tuple(shown):
        raise FormRefused(f"The form changed to {current.form_id} version {current.version} "
                          "while you were filling it in. Reload to see it.")  # fmt: skip
    if current.bound and not (reason or "").strip():
        raise FormRefused("Give a reason for changing the submitted form.")
    values, errors = current.form.check(answers, today)
    if errors:
        raise AeFormInvalid(errors)
    n = len(current.submissions) + 1
    if current.bound:
        bound = current.submissions[-1]["data"]["form"]
    else:  # first submission: a copy of the version, stored in the case
        meta, body = forms.version(current.form_id, current.version)
        rel = f"forms/ae_form_{current.form_id}_v{current.version}.json"
        bound = {"path": rel, "sha256": store.put_json_once(case_id, rel, body)}
    rel = f"forms/ae_form_values_{n}.json"
    record = {"form_id": current.form_id, "version": current.version, "values": values,
              "origins": origins(values, current.filled), "filled_from": snapshot_ref}  # fmt: skip
    sha = store.put_json(case_id, rel, record)
    return store.append_event(case_id, EventDraft(
        type=EVENT, actor=actor, reason=(reason or "").strip() or None,
        data={"form_id": current.form_id, "version": current.version, "form": bound,
              "values": {"path": rel, "sha256": sha}},
    ))  # fmt: skip
