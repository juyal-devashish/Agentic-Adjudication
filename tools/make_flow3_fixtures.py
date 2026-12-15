"""Answer sets for the Flow 3 demo (plan P-52), for the synthetic adjudication form the
demo reset publishes (`adjudication_generic`, P-66). Synthetic data only.

    uv run python -m tools.make_flow3_fixtures --out data/demo_uploads/flow3
    uv run python -m tools.make_flow3_fixtures --apply disputed --case DEMO01-0003

Each scenario is a YAML file with the answers of Adjudicators 1, 2 and 3 and the
committee's decisions, and the route the case should take:

    agree       both reviews give the same answers (dates within the 1-day tolerance)
                → outcome straight away
    disputed    the reviews disagree on the event classification and on relatedness to
                the study drug; Adjudicator 3 matches one review on the classification,
                not on relatedness → committee
    related     both reviews agree the event is related to the study drug → outcome,
                and the pharmacovigilance mailbox is told (P-50)

If the Database Programmer publishes a different adjudication form, these answers no
longer fit it and `--apply` says which answer is missing.

In the running demo (scripts/slack-demo.sh), sign with the demo's own data folder:

    scripts/slack-demo.sh answers disputed            # DEMO01-0001 by default

`--apply` signs the open reviews of a case with a scenario's answers, as the assigned
demo adjudicators (password `demo`), so a presenter need not fill every form by hand.
It acts through the same Flow 3 functions as the pages, one signature per review, and
only for reviews still open. Event dates are moved to the case's own onset date (the
`agree` scenario's second review stays a day later, within the tolerance). The
committee's meeting is left for the presenter.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

BASE = {"event_confirmed": "yes", "event_classification": "myocardial_infarction",
        "seriousness": "serious", "onset_date": "2026-03-14",
        "related_to_study_drug": "not_related", "related_to_device": "not_applicable"}  # fmt: skip

SCENARIOS = {
    "agree": {
        "route": "agreed → outcome",
        "adjudicator_1": {**BASE, "rationale": "Troponin rise with ST elevation; occluded RCA."},
        "adjudicator_2": {
            **BASE,
            "onset_date": "2026-03-15",
            "rationale": "Spontaneous myocardial infarction.",
        },  # fmt: skip
    },
    "disputed": {
        "route": "disputed → Adjudicator 3 resolves the classification → committee on relatedness",
        "adjudicator_1": {
            **BASE,
            "related_to_study_drug": "related",
            "rationale": "Onset two weeks after the dose increase.",
        },  # fmt: skip
        "adjudicator_2": {
            **BASE,
            "event_classification": "other",
            "rationale": "Demand ischaemia during anaemia, not a myocardial infarction.",
        },  # fmt: skip
        "adjudicator_3": {
            "event_classification": "myocardial_infarction",
            "related_to_study_drug": "unable_to_assess",
        },  # fmt: skip
        "committee": {"related_to_study_drug": "not_related"},
    },
    "related": {
        "route": "agreed, related to the study drug → outcome and a notice to pharmacovigilance",
        "adjudicator_1": {
            **BASE,
            "related_to_study_drug": "related",
            "rationale": "Onset two weeks after the dose increase; no other trigger found.",
        },  # fmt: skip
        "adjudicator_2": {
            **BASE,
            "related_to_study_drug": "related",
            "rationale": "Temporal link to the study drug; myocardial infarction.",
        },  # fmt: skip
    },
}


def make(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, scenario in SCENARIOS.items():
        path = out / f"{name}.yaml"
        path.write_text(yaml.safe_dump(scenario, sort_keys=False, allow_unicode=True))
        written.append(path)
    return written


def apply(case_id: str, scenario: str) -> list[str]:
    """Sign the case's open reviews with the scenario's answers. Returns who signed."""
    from adjud.flow3 import Flow3, current_round
    from adjud.paths import DataPaths
    from adjud.store import FileCaseStore

    paths = DataPaths.from_env()
    flow3 = Flow3(FileCaseStore(paths=paths), paths.config)
    rnd = current_round(flow3.store, case_id)
    if rnd is None:
        raise SystemExit(f"{case_id} has no review assigned yet")
    from datetime import date

    from adjud.intake import IntakePipeline

    pipe = IntakePipeline(paths.root, paths.config, paths.edc_mock, "DEMO01")
    onset = date.fromisoformat(pipe.latest_snapshot(case_id)["onset_date"][:10])
    data = SCENARIOS[scenario]
    signed = []
    for slot, user in sorted(rnd.holders.items()):
        if slot in rnd.signed or flow3.slot_of(case_id, user) != slot:
            continue
        answers = data.get(f"adjudicator_{slot}")
        if answers is None:
            continue
        if "onset_date" in answers:  # the same offset from the case's own onset
            shift = date.fromisoformat(answers["onset_date"]) - date(2026, 3, 14)
            answers = {**answers, "onset_date": (onset + shift).isoformat()}
        flow3.sign_review(case_id, user, "demo", answers)
        signed.append(f"Adjudicator {slot}: {flow3.users()[user]['name']}")
    return signed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write the scenarios to this folder")
    parser.add_argument("--apply", choices=list(SCENARIOS), help="sign a case's open reviews")
    parser.add_argument("--case", help="the case for --apply, e.g. DEMO01-0003")
    args = parser.parse_args()
    if args.out:
        for p in make(args.out):
            print("wrote", p)
    if args.apply:
        if not args.case:
            parser.error("--apply needs --case")
        print("\n".join(apply(args.case, args.apply)) or "no open review to sign")


if __name__ == "__main__":
    main()
