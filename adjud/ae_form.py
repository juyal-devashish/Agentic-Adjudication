"""AE forms (plan P-62, docs/form-builder.md).

A study's AE form holds a case's adverse event data. The Study Administrator builds it, in
sections of fields; each field has a variable name (`id`), a type, a codelist for choices,
a closed set of checks, and optionally a `source`: the value the case already holds that
fills it (the AE snapshot, the related EDC data or the case itself). Nothing here names a
study's fields: they come from the form, and the sources from the import template and the
study's `related_data.yaml` (CON-09).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

VARIABLE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
FORM_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
FieldType = Literal["text", "long_text", "number", "date", "enum", "multi_enum"]
CHOICE_TYPES = ("enum", "multi_enum")
TYPE_WORDS = {
    "text": "Short text",
    "long_text": "Long text",
    "number": "Number",
    "date": "Date",
    "enum": "One choice",
    "multi_enum": "Several choices",
}
MULTI_SEPARATOR = ";"  # how the EDC sends several choices in one value


class Validation(BaseModel):
    """The checks a field may have: a closed set, never an expression (CON-10)."""

    model_config = ConfigDict(extra="forbid")

    max_length: int | None = None  # text and long text
    min: float | None = None  # number
    max: float | None = None  # number
    integer: bool = False  # number
    not_in_future: bool = False  # date


class AeField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str  # the variable name
    label: str
    type: FieldType
    required: bool = False
    help: str = ""
    # (value, label) pairs in the form's order; the value is what is stored and what the
    # EDC sends. A list, as in adjud/forms.py, so canonical JSON keeps the order.
    options: list[tuple[str, str]] = []
    validation: Validation = Validation()
    source: str | None = None  # e.g. "ae.onset_date"; see sources()
    cdisc: str | None = None  # metadata, e.g. "AE.AESTDTC"

    @field_validator("options", mode="before")
    @classmethod
    def _pairs(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return list(v.items())
        if isinstance(v, list):
            return [(o["value"], o["label"]) if isinstance(o, dict) else o for o in v]
        return v

    @field_validator("source", "cdisc", mode="before")
    @classmethod
    def _blank_is_none(cls, v: Any) -> Any:
        return v.strip() or None if isinstance(v, str) else v

    @property
    def values(self) -> list[str]:
        return [v for v, _ in self.options]

    def words(self, value: Any) -> str:
        """A stored value as a person reads it."""
        if value is None or value == "" or value == []:
            return "-"
        labels = dict(self.options)
        if isinstance(value, list):
            return "; ".join(labels.get(v, v) for v in value)
        return labels.get(str(value), str(value))


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    fields: list[AeField] = []


class AeFormDef(BaseModel):
    """A form as the builder edits it: a draft, a template or a published version's body."""

    model_config = ConfigDict(extra="forbid")

    form_id: str
    title: str
    description: str = ""
    sections: list[Section] = []

    @property
    def fields(self) -> list[AeField]:
        return [f for s in self.sections for f in s.fields]

    def field(self, field_id: str) -> AeField:
        return next(f for f in self.fields if f.id == field_id)

    def problems(self, sources: set[str]) -> list[str]:
        """What stops this form being published, in sentences a person can act on. Empty
        when it can be published. `sources` are the values a field may be filled from."""
        out: list[str] = []
        if not FORM_ID.match(self.form_id):
            out.append("The form's ID must start with a letter and use only lower-case "
                       "letters, digits and underscores.")  # fmt: skip
        if not self.title.strip():
            out.append("Give the form a title.")
        if not self.fields:
            out.append("Add at least one field.")
        seen: dict[str, str] = {}
        for n, section in enumerate(self.sections, start=1):
            if not section.title.strip():
                out.append(f"Section {n} needs a title.")
        for f in self.fields:
            name = f"'{f.label or f.id or 'a field without a label'}'"
            if not f.label.strip():
                out.append(f"The field with variable {f.id or '(none)'} needs a label.")
            if not VARIABLE.match(f.id):
                out.append(f"{name}: the variable name must start with a letter and use only "
                           "letters, digits and underscores, at most 32 characters.")  # fmt: skip
            elif f.id.upper() in seen:
                out.append(f"{name}: the variable name {f.id} is already used by "
                           f"'{seen[f.id.upper()]}'. Variable names must be unique.")  # fmt: skip
            else:
                seen[f.id.upper()] = f.label
            if f.type in CHOICE_TYPES:
                values = [v.strip() for v in f.values]
                if not values:
                    out.append(f"{name}: add at least one choice.")
                if any(not v for v in values) or any(not lbl.strip() for _, lbl in f.options):
                    out.append(f"{name}: every choice needs a value and a label.")
                if len(set(values)) != len(values):
                    out.append(f"{name}: two choices have the same value.")
            v = f.validation
            if v.min is not None and v.max is not None and v.min > v.max:
                out.append(f"{name}: the lowest value is above the highest.")
            if v.max_length is not None and v.max_length < 1:
                out.append(f"{name}: the longest length must be at least 1.")
            if f.source and f.source not in sources:
                out.append(f"{name}: the case data '{f.source}' does not exist in this study.")
        return out

    def check(self, answers: dict[str, Any], today: date) -> tuple[dict[str, Any], dict[str, str]]:
        """Clean and check a submission. Returns (values, errors by variable). Every field
        is in `values`, empty ones as None; keys that are not fields are dropped."""
        values: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for f in self.fields:
            value, error = _check_one(f, answers.get(f.id), today)
            values[f.id] = value
            if error:
                errors[f.id] = error
        return values, errors


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def _check_one(f: AeField, raw: Any, today: date) -> tuple[Any, str | None]:
    if _empty(raw):
        return None, ("Required." if f.required else None)
    v = f.validation
    if f.type in ("text", "long_text"):
        text = str(raw).strip()
        if v.max_length is not None and len(text) > v.max_length:
            return text, f"At most {v.max_length} characters."
        return text, None
    if f.type == "number":
        try:
            number = float(str(raw).strip())
        except ValueError:
            return raw, "Enter a number."
        if v.integer and not number.is_integer():
            return raw, "Enter a whole number."
        if v.min is not None and number < v.min:
            return raw, f"At least {_num(v.min)}."
        if v.max is not None and number > v.max:
            return raw, f"At most {_num(v.max)}."
        return (int(number) if number.is_integer() else number), None
    if f.type == "date":
        try:
            day = date.fromisoformat(str(raw).strip())
        except ValueError:
            return raw, "Enter a date (YYYY-MM-DD)."
        if v.not_in_future and day > today:
            return day.isoformat(), "The date cannot be in the future."
        return day.isoformat(), None
    if f.type == "enum":
        if str(raw) not in f.values:
            return raw, f"'{raw}' is not one of the choices."
        return str(raw), None
    # multi_enum
    chosen = raw if isinstance(raw, list) else str(raw).split(MULTI_SEPARATOR)
    chosen = [str(c).strip() for c in chosen if str(c).strip()]
    wrong = [c for c in chosen if c not in f.values]
    if wrong:
        return chosen, f"'{wrong[0]}' is not one of the choices."
    if not chosen:
        return None, ("Required." if f.required else None)
    return [c for c in f.values if c in chosen], None  # in the codelist's order


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


# --- filling from the case's data ---------------------------------------------------------


def fill(form: AeFormDef, data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The form's values from the case's data, for each field with a source. Returns
    (values by variable, notes on values that could not be used). Fields without a source,
    or whose source has no value, are absent."""
    values: dict[str, Any] = {}
    notes: list[str] = []
    for f in form.fields:
        if not f.source:
            continue
        raw = data.get(f.source)
        if _empty(raw):
            continue
        text = str(raw).strip()
        if f.type == "enum":
            if text in f.values:
                values[f.id] = text
            else:
                notes.append(f"{f.label}: the EDC value {text} is not in this field's codelist.")
        elif f.type == "multi_enum":
            parts = [p.strip() for p in text.split(MULTI_SEPARATOR) if p.strip()]
            known = [p for p in parts if p in f.values]
            for p in parts:
                if p not in f.values:
                    notes.append(f"{f.label}: the EDC value {p} is not in this field's codelist.")
            if known:
                values[f.id] = known
        elif f.type == "number":
            try:
                number = float(text)
            except ValueError:
                notes.append(f"{f.label}: the EDC value {text} is not a number.")
                continue
            values[f.id] = int(number) if number.is_integer() else number
        else:
            values[f.id] = text
    return values, notes


def origins(values: dict[str, Any], filled: dict[str, Any]) -> dict[str, str | None]:
    """Each value's origin: 'edc' if it is the value filled from the case's data, 'entered'
    if a person typed or changed it, None if empty."""
    return {k: (None if _empty(v) else "edc" if k in filled and filled[k] == v else "entered")
            for k, v in values.items()}  # fmt: skip


def sources(ae_columns: list[tuple[str, str]], demographics: list[str]) -> list[dict[str, str]]:
    """What a field can be filled from: the AE record's columns (the import template),
    the demographics the study pulls (`related_data.yaml`), and the case itself."""
    out = [{"value": f"ae.{c}", "label": label, "group": "AE record"} for c, label in ae_columns]
    out += [{"value": f"demographics.{d}", "label": d.replace("_", " ").capitalize(),
             "group": "Demographics"} for d in demographics]  # fmt: skip
    out += [{"value": "case.case_id", "label": "Case number", "group": "Case"},
            {"value": "case.site_name", "label": "Site name", "group": "Case"}]  # fmt: skip
    return out


def case_data(
    snapshot: dict[str, Any], related: dict[str, Any], case: dict[str, Any]
) -> dict[str, Any]:
    """The values a source names, for one case."""
    out: dict[str, Any] = {f"ae.{k}": v for k, v in snapshot.items()}
    out.update({f"demographics.{k}": v for k, v in (related.get("demographics") or {}).items()})
    out.update({f"case.{k}": v for k, v in case.items()})
    return out
