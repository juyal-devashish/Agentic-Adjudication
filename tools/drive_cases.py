"""Take synthetic cases end to end through the running app, as the demo users (Flows 1-4).

    uv run python -m tools.drive_cases                  # two cases, from different studies
    uv run python -m tools.drive_cases CARD02-0003      # these cases
    uv run python -m tools.drive_cases --count 3 --base http://localhost:8000

Every human step goes through the web app's API as the person whose step it is: the site
uploads and signs, the Safety Specialist signs the Quality Check, whoever the study names
assigns by hand, both adjudicators sign their reviews and the committee Chair signs the
outcome off when the study asks for it. The runner (Docker, or `python -m adjud.runner`) does
every automatic step, so each notice goes out through the configured channels. A case
resumes from the step it is at.

Documents are the test kit's sample documents for the same subject number and AE (seeded
fake PHI, which de-identification removes), else two one-page letters. Case states and who
holds which role are read from the data folder (`ADJUD_DATA_DIR`, default ./data) through
the store and the study register; nothing is written there except through the app.

Synthetic data only. A study with AI on makes real calls when the server runs live (about
4 per case). Answers are the first option of each question, the same for both reviewers,
so the reviews agree.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pymupdf

from adjud.paths import DataPaths
from adjud.store import FileCaseStore
from adjud.studies import StudyStore, people
from tools.reset_demo import KIT

PASSWORD = os.environ.get("ADJUD_DEMO_PASSWORD") or "demo"  # the demo users' password; empty: demo
WAIT_SECONDS = 600  # live AI takes about a minute; the runner ticks every ~10 s
TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
COURSE = (
    "Per the documents, the subject presented with chest pain; troponin was raised "
    "and the ECG showed ST changes. Treated medically and discharged."
)


class Stop(Exception):
    """A case cannot go on without a person in the app; the reason says why."""


def say(text: str) -> None:
    print(time.strftime("%H:%M:%S"), text, flush=True)


class Driver:
    def __init__(self, paths: DataPaths, base: str) -> None:
        self.paths, self.base = paths, base.rstrip("/") + "/api"
        self.register = StudyStore(paths)
        self.clients: dict[tuple[str, str], httpx.Client] = {}

    # -- who and where -------------------------------------------------------------------

    def study_of(self, case_id: str) -> str:
        study = case_id.rsplit("-", 1)[0]
        if study not in self.register.studies():
            raise Stop(f"there is no study {study}")
        return study

    def state(self, case_id: str) -> str:
        return FileCaseStore(self.paths, study=self.study_of(case_id)).state(case_id).state.value

    def holders(self, study: str, role: str, site: str | None = None) -> list[str]:
        found = people(self.paths, self.paths.config, study)
        return sorted(
            u
            for u, p in found.items()
            if p.get("role") == role and (site is None or str(p.get("site")) == site)
        )

    def one(self, study: str, role: str, site: str | None = None) -> str:
        found = self.holders(study, role, site)
        if not found:
            where = f" for site {site}" if site else ""
            raise Stop(f"{study} has no {role.replace('_', ' ')}{where}")
        return found[0]

    def client(self, user: str, study: str) -> httpx.Client:
        if (user, study) not in self.clients:
            c = httpx.Client(base_url=self.base, timeout=300)
            ok(c.post("/session", json={"user_id": user, "password": PASSWORD}))
            ok(c.post(f"/studies/{study}/open"))
            self.clients[(user, study)] = c
        return self.clients[(user, study)]

    def waiting(self) -> dict[str, list[str]]:
        """Each study's cases waiting for documents, oldest first."""
        out = {}
        for study in sorted(self.register.studies()):
            store = FileCaseStore(self.paths, study=study)
            out[study] = [
                c
                for c in sorted(store.list_cases())
                if store.state(c).state.value == "AWAITING_DOCUMENTS"
            ]
        return out

    def wait(self, case_id: str, targets: set[str]) -> str:
        seen, end = None, time.time() + WAIT_SECONDS
        while time.time() < end:
            s = self.state(case_id)
            if s != seen:
                say(f"  {case_id}: {s}")
                seen = s
            if s in targets:
                return s
            if s in ("QUERY_OPEN", "MORE_DATA", "WITHDRAWN"):
                raise Stop(f"the case is in {s}: a person decides the next step in the app")
            time.sleep(2)
        raise Stop(f"still in {seen} after {WAIT_SECONDS} s: is the runner running?")

    # -- the steps -----------------------------------------------------------------------

    def drive(self, case_id: str) -> None:
        study = self.study_of(case_id)
        cs = FileCaseStore(self.paths, study=study).state(case_id)
        site = cs.subject.split("-")[1]
        say(f"== {case_id} ({study}, subject {cs.subject}, {cs.ae_id}, site {site})")
        if self.before(case_id, "AWAITING_SITE_CONFIRMATION"):
            self.site_submits(case_id, study, site, cs.subject, cs.ae_id)
        if self.before(case_id, "QC_REVIEW"):
            self.quality_check(case_id, study)
        if self.before(case_id, "ADJ_REVIEW"):
            self.assign(case_id, study)
        if self.before(case_id, "ADJ_REVIEW"):
            self.review(case_id, study)
        self.outcome(case_id, study)
        say(f"== {case_id} closed")

    def before(self, case_id: str, step: str) -> bool:
        return ORDER.index(self.state(case_id)) <= ORDER.index(step)

    def site_submits(self, case_id: str, study: str, site: str, subject: str, ae: str) -> None:
        user = self.one(study, "site", site)
        c = self.client(user, study)
        if self.state(case_id) == "AWAITING_DOCUMENTS":
            files = documents(subject, ae)
            ok(
                c.post(
                    f"/cases/{case_id}/documents",
                    files=[
                        ("files", (n, b, TYPES.get(Path(n).suffix, "application/pdf")))
                        for n, b in files
                    ],
                )
            )
            ok(c.post(f"/cases/{case_id}/documents/process"))
            say(f"  {user} uploaded {', '.join(n for n, _ in files)}")
        self.wait(case_id, {"AWAITING_SITE_CONFIRMATION"})
        r = c.post(f"/cases/{case_id}/submit", json={"password": PASSWORD})
        if r.status_code >= 400:
            raise Stop(f"the site cannot sign yet: {r.json().get('detail', r.text)}")
        say(f"  {user} signed and submitted")

    def quality_check(self, case_id: str, study: str) -> None:
        self.wait(case_id, {"QC_REVIEW"})
        user = self.one(study, "safety_specialist")
        c = self.client(user, study)
        qc = ok(c.get(f"/cases/{case_id}/qc"))
        review = qc.get("review") or {}
        form = qc.get("assessment")  # the study's safety assessment form, if it names one
        assessment = (answers([f for s in form["form"]["sections"] for f in s["fields"]])
                      if form else None)  # fmt: skip
        narrative = review.get("narrative") or COURSE
        narrative = re.sub(r"\[[^\]]*\]", COURSE, narrative)  # the template's instructions
        ok(
            c.post(
                f"/cases/{case_id}/qc/pass",
                json={
                    "password": PASSWORD,
                    "narrative": narrative,
                    "reason": "Documents present and consistent with the AE",
                    "assessment": assessment,
                },
            )
        )
        say(
            f"  {user} signed the Quality Check and the narrative"
            + (" with the safety assessment" if form else "")
        )

    def assign(self, case_id: str, study: str) -> None:
        st = self.wait(case_id, {"READY_FOR_ADJUDICATION", "ADJ_REVIEW", "CLOSED"})
        end = time.time() + 40  # the runner's handoff and any automatic assignment
        while st == "READY_FOR_ADJUDICATION" and time.time() < end:
            time.sleep(2)
            st = self.state(case_id)
        if st != "READY_FOR_ADJUDICATION":
            return
        pair = self.holders(study, "adjudicator")[:2]
        for role in ("data_manager", "safety_specialist", "cec_coordinator"):
            for user in self.holders(study, role):
                c = self.client(user, study)
                r = c.post(f"/cases/{case_id}/assignments/add", json={"adjudicators": pair})
                if r.status_code == 403:
                    continue
                ok(r)
                ok(c.post(f"/cases/{case_id}/assignments/start"))
                say(f"  {user} assigned {' and '.join(pair)} by hand")
                return
        raise Stop("nobody in the study may assign by hand")

    def review(self, case_id: str, study: str) -> None:
        self.wait(case_id, {"ADJ_REVIEW"})
        signed = []
        for user in self.holders(study, "adjudicator"):
            c = self.client(user, study)
            r = c.get(f"/cases/{case_id}/review")
            if r.status_code == 404:  # not one of this adjudicator's cases
                continue
            rv = ok(r)
            if rv.get("mode") != "open":
                continue
            ok(
                c.post(
                    f"/cases/{case_id}/review/sign",
                    json={"password": PASSWORD, "answers": answers(rv["fields"])},
                )
            )
            signed.append(user)
            say(f"  {user} signed review {rv['slot']}")
        if len(signed) != 2:
            raise Stop(f"expected two open reviews, found {len(signed)}")

    def outcome(self, case_id: str, study: str) -> None:
        if self.before(case_id, "CEC_MEETING"):
            self.wait(case_id, {"OUTCOME", "EXPORT", "CLOSED"})
        end = time.time() + 30  # with no Chair's signature the runner derives the outcome
        while self.state(case_id) == "OUTCOME" and time.time() < end:
            for user in self.holders(study, "adjudicator"):
                r = self.client(user, study).get(f"/cases/{case_id}/outcome")
                if r.status_code == 404:  # not one of this adjudicator's cases
                    continue
                sign = ok(r).get("sign_off") or {}
                if sign.get("can_sign"):
                    ok(
                        self.client(user, study).post(
                            f"/cases/{case_id}/outcome/sign-off",
                            json={"password": PASSWORD, "shown": sign["shown"]},
                        )
                    )
                    say(f"  {user} signed the outcome off as the committee Chair")
                    break
            else:
                time.sleep(2)
                continue
            break
        self.wait(case_id, {"CLOSED"})


ORDER = [
    "EVENT_CREATED",
    "AWAITING_DOCUMENTS",
    "DEIDENTIFYING",
    "AWAITING_SITE_CONFIRMATION",
    "SUBMITTED",
    "QC_CHECKS",
    "QC_REVIEW",
    "QUERY_OPEN",
    "NARRATIVE",
    "NARRATIVE_REVIEW",
    "READY_FOR_ADJUDICATION",
    "ADJ_REVIEW",
    "ADJ3_REVIEW",
    "CEC_MEETING",
    "MORE_DATA",
    "OUTCOME",
    "EXPORT",
    "CLOSED",
    "WITHDRAWN",
]


def ok(r: httpx.Response) -> Any:
    if r.status_code >= 400:
        detail = r.json().get("detail") if "json" in r.headers.get("content-type", "") else ""
        raise Stop(f"{r.request.method} {r.request.url.path}: HTTP {r.status_code} {detail}")
    return r.json()


def documents(subject: str, ae: str) -> list[tuple[str, bytes]]:
    """The kit's documents for the same subject number and AE, else two letters."""
    folder = KIT / "documents" / f"DEMO01-{subject.split('-', 1)[1]}_{ae}"
    if folder.is_dir():
        return [(f.name, f.read_bytes()) for f in sorted(folder.iterdir()) if f.is_file()]
    return [
        (
            "discharge_summary.pdf",
            letter(
                f"DISCHARGE SUMMARY\nSubject {subject}, {ae}\n"
                "Admitted with chest pain. Troponin raised on two draws.\n"
                "Treated medically, discharged on day 4."
            ),
        ),
        (
            "ecg_report.pdf",
            letter(f"ECG REPORT\nSubject {subject}\nSinus rhythm. ST depression 1.5 mm in V4-V6."),
        ),
    ]


def letter(text: str) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(text.splitlines()):
            page.insert_text((72, 72 + 16 * i), line, fontsize=11)
        return doc.tobytes()


def answers(fields: list[dict[str, Any]]) -> dict[str, Any]:
    """The first option of each question shown (the same for both reviewers: they agree)."""
    out: dict[str, Any] = {}
    for f in fields:
        if any(out.get(k) != v for k, v in (f.get("show_if") or {}).items()):
            continue
        if f["options"]:
            out[f["id"]] = f["options"][0]["value"]
        elif f["type"] == "date":
            out[f["id"]] = "2026-12-01"
        elif f["type"] in ("number", "integer"):
            out[f["id"]] = 1
        else:
            out[f["id"]] = "Synthetic demo review: consistent with the dossier."
    return out


def pick(waiting: dict[str, list[str]], count: int) -> list[str]:
    """`count` cases waiting for documents, taking one study after another."""
    queues = {s: list(c) for s, c in waiting.items() if c}
    out: list[str] = []
    while len(out) < count and any(queues.values()):
        for study in sorted(queues):
            if queues[study] and len(out) < count:
                out.append(queues[study].pop(0))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases", nargs="*", help="case IDs; default: cases waiting for documents")
    parser.add_argument("--count", type=int, default=2, help="how many cases (default 2)")
    parser.add_argument(
        "--base",
        default=os.environ.get("APP_BASE_URL", "http://localhost:8000"),
        help="the web app (default APP_BASE_URL or http://localhost:8000)",
    )
    args = parser.parse_args()
    driver = Driver(DataPaths.from_env(), args.base)
    cases = args.cases or pick(driver.waiting(), args.count)
    if not cases:
        sys.exit(
            "No case is waiting for documents. Import more records (or reset the demo "
            "and run tools.seed_studies), then try again."
        )
    stopped = 0
    for case_id in cases:
        try:
            driver.drive(case_id)
        except Stop as why:
            stopped += 1
            say(f"== {case_id} stopped: {why}")
    sys.exit(1 if stopped else 0)


if __name__ == "__main__":
    main()
