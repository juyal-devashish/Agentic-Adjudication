"""Is the study ready to go live? (P-69) The go-live check of the Study setup screens.

`check(paths, study, cfg)` looks at a configuration (usually the draft) together with what
it depends on outside itself: the study's published forms and its members. Each finding
names the tab it belongs to and whether it blocks publishing. Nothing here writes."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass

import yaml

from adjud.form_store import FormStore
from adjud.paths import DataPaths
from adjud.studies import people
from adjud.study_config import CONNECTED, STEP_WORDS, StudyConfig


@dataclass(frozen=True)
class Finding:
    tab: str  # forms | flow | qualification | assignment | ai | edc
    text: str
    blocking: bool

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def check(paths: DataPaths, study: str, cfg: StudyConfig,
          env: Mapping[str, str] | None = None) -> list[Finding]:  # fmt: skip
    env = os.environ if env is None else env
    out: list[Finding] = []

    def block(tab: str, text: str) -> None:
        out.append(Finding(tab, text, True))

    def warn(tab: str, text: str) -> None:
        out.append(Finding(tab, text, False))

    forms = FormStore(paths, study)
    known = forms.forms()
    ae = forms.in_use("ae")
    if ae is None:
        block("forms", "Publish an AE form: every case's fields come from it.")
    if forms.in_use("adjudication") is None:
        block("forms", "Publish an adjudication form: the adjudicators answer it.")
    kinds = {"safety_assessment": "safety_assessment", "adjudication": "adjudication"}
    for step in cfg.flow.steps:
        if step.form_id is None:
            continue
        f = known.get(step.form_id)
        if f is None or f.kind != kinds.get(step.key) or f.latest is None:
            block("flow", f"{STEP_WORDS[step.key]} uses form {step.form_id}, which is not a "
                          "published form of that kind.")  # fmt: skip

    flow = cfg.flow
    if flow.step("adjudication_required").on and not flow.required_rules:
        block("flow", "“Adjudication required?” is on but has no rules: add a rule, or "
                      "switch the step off.")  # fmt: skip

    if not cfg.qualification.rules:
        warn("qualification", "There are no qualification rules: every AE record becomes a case.")

    members = people(paths, paths.config, study)
    adjudicators = [u for u, p in members.items() if p["role"] == "adjudicator"]
    a = cfg.assignment
    if len(adjudicators) < a.adjudicators_per_case:
        block("assignment", f"The study has {len(adjudicators)} adjudicator(s); each case needs "
                            f"{a.adjudicators_per_case}. Add them under Studies.")  # fmt: skip
    if a.strategy == "manual":
        holders = [r for r in a.manual_roles if any(p["role"] == r for p in members.values())]
        if not holders:
            block("assignment", "Nobody in the study holds the role chosen to assign by hand.")
    if a.strategy in ("by_site", "by_rule"):
        if not a.pools:
            block("assignment", "Add at least one pool of adjudicators.")
        for pool in a.pools:
            outside = [x for x in pool.adjudicators if x not in adjudicators]
            if outside:
                block("assignment", f"Pool {pool.name}: {', '.join(outside)} is not an "
                                    "adjudicator in this study.")  # fmt: skip
            if len(pool.adjudicators) < a.adjudicators_per_case:
                n = a.adjudicators_per_case
                warn("assignment", f"Pool {pool.name} has fewer than {n} adjudicators: its "
                                   "cases go to the Data Manager to assign.")  # fmt: skip
    if a.strategy == "by_site":
        sites = {p.get("site") for p in members.values() if p["role"] == "site"} - {None}
        covered = {s for pool in a.pools for s in pool.sites}
        covered |= {s for s, c in a.site_countries.items()
                    if any(c in pool.countries for pool in a.pools)}  # fmt: skip
        for s in sorted(str(x) for x in sites - covered):
            warn("assignment", f"Site {s} is in no pool: its cases go to the Data Manager to "
                               "assign.")  # fmt: skip
    if a.strategy == "by_rule" and not a.default_pool:
        warn("assignment", "No default pool: a case no rule matches goes to the Data Manager.")

    if flow.step("chair_signature").on and not any(p.get("chair") for p in members.values()):
        block("flow", "The Chair signs each outcome, but no adjudicator in the study is the "
                      "Chair. Mark one under Studies, or switch the step off.")  # fmt: skip

    g = cfg.ai
    if g.enabled and 0 in (g.study_calls_per_month, g.study_tokens_per_month):
        warn("ai", "AI is on, but a study limit of 0 keeps it off.")
    if not g.enabled:
        warn("ai", "AI is off: every AI step is done by hand.")
    else:
        study_yaml = paths.study_config(study) / "study.yaml"
        raw = (yaml.safe_load(study_yaml.read_text()) or {}) if study_yaml.exists() else {}
        mode = env.get("ADJUD_AI_MODE") or (raw.get("ai") or {}).get("mode", "off")
        if mode == "off":
            warn("ai", "AI is allowed, but this server runs AI off (study.yaml ai.mode, or "
                       "ADJUD_AI_MODE): no AI step runs until it is replay or live.")  # fmt: skip

    e = cfg.edc
    if e.system in CONNECTED:
        names = [n for n in (e.url_env, e.user_env, e.secret_env) if n]
        if not e.url_env or not e.secret_env:
            block("edc", "Name the environment variables that hold the EDC's address and "
                         "secret.")  # fmt: skip
        unset = [n for n in names if not env.get(n)]
        if unset:
            warn("edc", f"Not set in this environment yet: {', '.join(unset)}. Pulls are "
                        "refused until they are.")  # fmt: skip
    if e.field_map:
        variables = ({f["id"] for s in ae[1]["form"]["sections"] for f in s["fields"]}
                     if ae else set())  # fmt: skip
        for edc_field, variable in e.field_map.items():
            if variable not in variables:
                block("edc", f"EDC field {edc_field} is mapped to {variable}, which is not a "
                             "field of the AE form.")  # fmt: skip
    if e.frequency == "webhook" and not env.get("ADJUD_EDC_WEBHOOK_TOKEN"):
        warn("edc", "Set ADJUD_EDC_WEBHOOK_TOKEN in the environment for the EDC to call us.")
    return out


def blocking(findings: list[Finding]) -> list[str]:
    return [f.text for f in findings if f.blocking]
