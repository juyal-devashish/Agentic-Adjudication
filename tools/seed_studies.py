"""Seed two synthetic studies that run differently (P-69), on top of a demo reset.

    uv run python -m tools.seed_studies

- **CARD02**, Cardio Outcomes Study: AI on (500 calls a month for the study, 50 for each
  person), adjudicators assigned automatically from the pool of the case's site, the
  Demo Study's qualification rules, the Chair signs each outcome, and the synthetic EDC
  pulled every 15 minutes.
- **NEURO03**, Neuro Safety Study: AI off, the Safety Specialist assigns adjudicators by
  hand, only serious AEs qualify, no Chair's signature (the outcome is derived from the
  agreed answers), and the synthetic EDC pulled once a day at 06:00 UTC.

Both are created the way the app does it: by the Database Programmer from the Demo
Study's settings, with members added, forms published from the library and a
configuration version submitted by the Database Programmer with a reason and approved by
a second Database Programmer (CFG-02, P-75). The Admin is no member: the tool's
administrator holds no study role. Each gets its
own synthetic subjects in the mock EDC. Synthetic data only; a demo reset removes both.
"""

from __future__ import annotations

import argparse
from typing import Any

from adjud.api.routes_forms import field_sources
from adjud.edc_pull import ensure_synthetic
from adjud.form_store import FormStore
from adjud.paths import DataPaths
from adjud.studies import LEGACY_STUDY, StudyStore
from adjud.study_config import ConfigStore
from adjud.study_setup import blocking, check

DBP, SECOND_DBP = "dbp.omar", "dbp.tomas"
FORMS = (("ae", "ae_generic"), ("adjudication", "adjudication_generic"),
         ("safety_assessment", "safety_assessment_generic"))  # fmt: skip
TEAM: list[dict[str, Any]] = [
    {"user": SECOND_DBP, "role": "database_programmer"},  # approves the configuration
    {"user": "dm.dana", "role": "data_manager"},
    {"user": "dm.viewer", "role": "data_manager"},  # reads only: the viewer access level
    {"user": "ss.anna", "role": "safety_specialist"},
    {"user": "cec.sofia", "role": "cec_coordinator"},
    {"user": "adj.okafor", "role": "adjudicator"},
    {"user": "adj.lindqvist", "role": "adjudicator"},
    {"user": "adj.reyes", "role": "adjudicator"},
    {"user": "site101.coord", "role": "site", "site": "101"},
    {"user": "site102.coord", "role": "site", "site": "102"},
    {"user": "site104.coord", "role": "site", "site": "104"},
]

STUDIES: dict[str, dict[str, Any]] = {
    "CARD02": {
        "details": {"name": "Cardio Outcomes Study", "protocol_number": "CO-2027-01",
                    "sponsor": "Synthetic Cardio Ltd"},
        "chair": "adj.okafor",
        "reason": "Go live: AI on with limits, adjudicators by site pool, EDC every 15 minutes",
        "config": {
            "flow": {"steps": [{"key": "safety_assessment", "form_id": "safety_assessment"},
                               {"key": "adjudication_required", "on": False},
                               {"key": "adjudication"}, {"key": "chair_signature"}]},
            "assignment": {
                "strategy": "by_site",
                "site_countries": {"101": "UK", "102": "UK", "104": "DE"},
                "pools": [
                    {"name": "United Kingdom", "countries": ["UK"],
                     "adjudicators": ["adj.okafor", "adj.lindqvist"]},
                    {"name": "Germany", "countries": ["DE"],
                     "adjudicators": ["adj.lindqvist", "adj.reyes"]},
                ],
            },
            "ai": {"enabled": True, "study_calls_per_month": 500, "user_calls_per_month": 50},
            "edc": {"system": "synthetic", "frequency": "minutes", "every_minutes": 15},
        },
    },
    "NEURO03": {
        "details": {"name": "Neuro Safety Study", "protocol_number": "NS-2027-03",
                    "sponsor": "Synthetic Neuro plc"},
        "chair": None,
        "reason": "Go live: AI off, the Safety Specialist assigns, no Chair's signature",
        "config": {
            "qualification": {"match": "all", "rules": [
                {"id": "Q1", "description": "Serious adverse event", "field": "serious",
                 "equals": "Y"}]},
            "flow": {"steps": [{"key": "safety_assessment", "form_id": "safety_assessment"},
                               {"key": "adjudication_required", "on": False},
                               {"key": "adjudication"},
                               {"key": "chair_signature", "on": False}]},
            "assignment": {"strategy": "manual", "manual_roles": ["safety_specialist"]},
            "ai": {"enabled": False},
            "edc": {"system": "synthetic", "frequency": "daily", "daily_at": "06:00"},
        },
    },
}  # fmt: skip


def seed_study(paths: DataPaths, study: str, spec: dict[str, Any]) -> int:
    """Create one study as the app would; returns its published configuration version."""
    register = StudyStore(paths)
    register.create(DBP, study, spec["details"], LEGACY_STUDY)  # DBP becomes a member
    for member in TEAM:
        m = {**member, "chair": member["user"] == spec["chair"]}
        register.add_member(DBP, study, m)
    forms = FormStore(paths, study)
    sources = {s["value"] for s in field_sources(paths, study)}
    for form_id, template in FORMS:
        forms.create(DBP, form_id, "", template)
        forms.publish(DBP, form_id, "Synthetic template from the library", sources)
    configs = ConfigStore(paths, study)
    for section, body in spec["config"].items():
        draft, _ = configs.draft()
        if getattr(draft, section).model_dump(mode="json") != {
            **getattr(draft, section).model_dump(mode="json"), **body}:  # fmt: skip
            configs.save_section(DBP, section, body)
    draft, _ = configs.draft()
    problems = blocking(check(paths, study, draft, env={}))
    version = configs.publish(DBP, spec["reason"], problems, approver=SECOND_DBP).version  # CFG-02
    ensure_synthetic(paths.edc_mock, study)
    return version


def seed(paths: DataPaths) -> list[str]:
    existing = StudyStore(paths).studies()
    done = []
    for study, spec in STUDIES.items():
        if study in existing:
            continue
        seed_study(paths, study, spec)
        done.append(study)
    return done


def main() -> None:
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=raw)
    parser.parse_args()
    paths = DataPaths.from_env()
    StudyStore(paths).migrate()
    done = seed(paths)
    for study in STUDIES:
        print(f"{study}: {'seeded' if study in done else 'already there, left as it is'}")


if __name__ == "__main__":
    main()
