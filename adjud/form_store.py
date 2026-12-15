"""The form library and each study's forms (plan P-62, P-66; docs/form-builder.md).

The library is committed configuration: `data/config/form_library/<template>.yaml`.
A study's forms live in `data/forms/<STUDY>/`: draft files and published version files,
written first and never overwritten, and `forms.jsonl`, the hash-chained log that says
who created, saved and published what, when and why (AUD-01 to AUD-03). The state of the
study's forms is a replay of that log; there is no other source of truth.

Each form has a kind (AE, adjudication, safety assessment), fixed when it is created. The
study uses one form of each kind: the one of that kind published most recently.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from adjud.ae_form import FORM_ID, KIND_WORDS, AeFormDef, FormKind
from adjud.chain import ChainedLog
from adjud.events import Clock, canonical_json, format_time, sha256_bytes, utc_now
from adjud.paths import DataPaths
from adjud.store import json_bytes, write_atomic

Record = dict[str, Any]


class FormRefused(Exception):
    """A form change that cannot be made, with a sentence a person can act on."""


@dataclass
class FormVersion:
    form_id: str
    version: int
    path: str  # relative to the study's forms folder
    sha256: str
    at: str
    by: str
    reason: str


@dataclass
class StudyForm:
    form_id: str
    kind: FormKind
    title: str
    created_at: str
    created_by: str
    based_on: str | None  # "library:<template>" or None (from scratch)
    draft: dict[str, str]  # {"path", "sha256"} of the latest draft
    draft_at: str
    draft_by: str
    versions: list[FormVersion] = field(default_factory=list)

    @property
    def latest(self) -> FormVersion | None:
        return self.versions[-1] if self.versions else None


def library_dir(paths: DataPaths) -> Path:
    return paths.config / "form_library"


def library(paths: DataPaths, kind: FormKind | None = None) -> list[AeFormDef]:
    """The templates (of one kind, if given), by title. Each must load: a broken template is
    a configuration error (tests/test_ae_forms.py loads them all)."""
    out = []
    for p in sorted(library_dir(paths).glob("*.yaml")):
        out.append(AeFormDef(**yaml.safe_load(p.read_text())))
    return sorted((t for t in out if kind is None or t.kind == kind), key=lambda t: t.title)


def template(paths: DataPaths, template_id: str) -> AeFormDef:
    for t in library(paths):
        if t.form_id == template_id:
            return t
    raise FormRefused(f"There is no template {template_id} in the library.")


@dataclass
class FormStore:
    paths: DataPaths
    study: str
    clock: Clock = utc_now

    @property
    def root(self) -> Path:
        return self.paths.root / "forms" / self.study

    @property
    def log(self) -> ChainedLog:
        return ChainedLog(self.root / "forms.jsonl", clock=self.clock)

    def entries(self) -> list[Record]:
        return self.log.records()

    # --- reads ------------------------------------------------------------------------------

    def forms(self) -> dict[str, StudyForm]:
        """The study's forms, replayed from the log, in the order they were created."""
        out: dict[str, StudyForm] = {}
        for rec in self.entries():
            d = rec["data"]
            if rec["type"] == "form.created":
                out[d["form_id"]] = StudyForm(
                    form_id=d["form_id"], kind=d.get("kind", "ae"), title=d["title"],
                    created_at=rec["at"], created_by=rec["actor"],
                    based_on=d.get("based_on"), draft=d["draft"],
                    draft_at=rec["at"], draft_by=rec["actor"],
                )  # fmt: skip
            elif rec["type"] == "form.draft_saved":
                f = out[d["form_id"]]
                f.draft, f.draft_at, f.draft_by, f.title = (
                    d["draft"],
                    rec["at"],
                    rec["actor"],
                    d["title"],
                )
            elif rec["type"] == "form.published":
                out[d["form_id"]].versions.append(FormVersion(
                    form_id=d["form_id"], version=d["version"], path=d["file"]["path"],
                    sha256=d["file"]["sha256"], at=rec["at"], by=rec["actor"],
                    reason=rec.get("reason") or "",
                ))  # fmt: skip
        return out

    def form(self, form_id: str) -> StudyForm:
        try:
            return self.forms()[form_id]
        except KeyError:
            raise FormRefused(f"There is no form {form_id} in study {self.study}.") from None

    def read(self, rel: str) -> Any:
        return json.loads((self.root / rel).read_bytes())

    def draft(self, form_id: str) -> AeFormDef:
        return AeFormDef(**self.read(self.form(form_id).draft["path"]))

    def body(self, rel: str) -> Record:
        """A stored form file read through the model, so a file written before a field was
        added compares equal to the same form today."""
        return AeFormDef(**self.read(rel)).model_dump()

    def published_body(self, v: FormVersion) -> Record:
        return AeFormDef(**self.read(v.path)["form"]).model_dump()

    def version(self, form_id: str, number: int) -> tuple[FormVersion, Record]:
        """A published version: its entry and its file (the form plus version, who, when,
        why and what it was based on)."""
        for v in self.form(form_id).versions:
            if v.version == number:
                return v, self.read(v.path)
        raise FormRefused(f"Form {form_id} has no version {number}.")

    def in_use(self, kind: FormKind = "ae") -> tuple[FormVersion, Record] | None:
        """The study's form of this kind: the version of that kind published most recently
        (docs/form-builder.md, assumption 5). Publishing an adjudication form never changes
        the AE form, nor the other way round."""
        kinds = {f.form_id: f.kind for f in self.forms().values()}
        last = None
        for rec in self.entries():
            if rec["type"] == "form.published" and kinds[rec["data"]["form_id"]] == kind:
                last = (rec["data"]["form_id"], rec["data"]["version"])
        return self.version(*last) if last else None

    # --- writes -----------------------------------------------------------------------------

    def _write(self, rel: str, obj: Any) -> dict[str, str]:
        content = json_bytes(obj)
        write_atomic(self.root / rel, content, overwrite=False)
        return {"path": rel, "sha256": sha256_bytes(content)}

    def _append(self, kind: str, actor: str, data: Record, reason: str | None = None) -> Record:
        return self.log.append({"type": kind, "actor": actor, "study": self.study,
                                "data": data, "reason": reason})  # fmt: skip

    def _draft_name(self, form_id: str) -> str:
        n = sum(1 for r in self.entries() if r["type"] in ("form.created", "form.draft_saved")
                and r["data"]["form_id"] == form_id) + 1  # fmt: skip
        return f"drafts/{form_id}_d{n}.json"

    def create(self, actor: str, form_id: str, title: str, template_id: str | None = None,
               kind: FormKind = "ae") -> StudyForm:  # fmt: skip
        """A new study form: a copy of a library template's fields (and its kind), or an
        empty form of `kind`."""
        form_id = form_id.strip()
        if not FORM_ID.match(form_id):
            raise FormRefused("The form's ID must start with a letter and use only lower-case "
                              "letters, digits and underscores.")  # fmt: skip
        if form_id in self.forms():
            raise FormRefused(f"Study {self.study} already has a form {form_id}; edit it instead.")
        if template_id:
            body = template(self.paths, template_id).model_dump()
            body.update(form_id=form_id, title=title.strip() or body["title"])
        else:
            body = AeFormDef(form_id=form_id, kind=kind,
                             title=title.strip() or KIND_WORDS[kind]).model_dump()  # fmt: skip
        draft = self._write(self._draft_name(form_id), body)
        based_on = f"library:{template_id}" if template_id else None
        self._append("form.created", actor, {"form_id": form_id, "kind": body["kind"],
                                             "title": body["title"], "based_on": based_on,
                                             "draft": draft})  # fmt: skip
        return self.form(form_id)

    def save_draft(self, actor: str, form_id: str, body: Record) -> AeFormDef:
        """Keep a new draft. It may still have problems; publishing checks them. Nothing in
        any case changes."""
        current = self.form(form_id)
        try:  # the ID and the kind are fixed when the form is created
            form = AeFormDef(**{**body, "form_id": form_id, "kind": current.kind})
        except ValidationError as exc:
            raise FormRefused(_first_error(exc)) from exc
        if canonical_json(form.model_dump()) == canonical_json(self.body(current.draft["path"])):
            return form  # nothing changed: no new file, no entry
        draft = self._write(self._draft_name(form_id), form.model_dump())
        self._append("form.draft_saved", actor, {"form_id": form_id, "title": form.title,
                                                 "draft": draft})  # fmt: skip
        return form

    def publish(self, actor: str, form_id: str, reason: str, sources: set[str],
                related: dict[str, str] | None = None) -> FormVersion:  # fmt: skip
        """Publish the draft as the next version. A published version never changes."""
        current = self.form(form_id)
        if not reason.strip():
            raise FormRefused("Give a reason for publishing this version.")
        form = self.draft(form_id)
        problems = form.problems(sources, related)
        if problems:
            raise FormRefused("Fix these first: " + " ".join(problems))
        latest = current.latest
        if latest and canonical_json(self.published_body(latest)) == canonical_json(
            form.model_dump()
        ):
            raise FormRefused(f"Nothing has changed since version {latest.version}.")
        number = (latest.version if latest else 0) + 1
        at = format_time(self.clock())
        body = {"form": form.model_dump(), "version": number, "published_at": at,
                "published_by": actor, "reason": reason.strip(),
                "based_on": f"{form_id} v{latest.version}" if latest
                else current.based_on}  # fmt: skip
        file = self._write(f"versions/{form_id}_v{number}.json", body)
        self._append("form.published", actor, {"form_id": form_id, "version": number,
                                               "file": file, "draft": current.draft},
                     reason=reason.strip())  # fmt: skip
        return self.version(form_id, number)[0]


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    where = ".".join(str(p) for p in err["loc"])
    return f"The form could not be read ({where}: {err['msg']})."
