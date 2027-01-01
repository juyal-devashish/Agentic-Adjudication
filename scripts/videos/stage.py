"""The demo a video is recorded on: its own data folder, app and runner, never ./data.

Each role's video starts from a fresh synthetic demo (the short demo reset, the seeded
studies), with the company e-mail domain masked in the folder's own config, so no real
address can reach the screen. The app and the runner run with recorded AI answers
(replay), the Agent off, notices to the console only, and no API key in their environment.
Steps before the role's own are done here, off camera, through the app's API as the person
whose step it is (tools.drive_cases), so a video shows only its role's work.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess  # noqa: S404 - starts this repository's own app, runner and tools
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from adjud.paths import DataPaths
from adjud.store import FileCaseStore
from tools.drive_cases import COURSE, Driver, answers

REPO = Path(__file__).resolve().parents[2]
STUDY = "DEMO01"
PASSWORD = "demo"  # noqa: S105 - the synthetic demo users' shared password
MASK = {"techobserver.com": "adjudication.example"}
# Settings that could reach a real service: never passed to the demo's app or runner
UNSAFE = re.compile(
    r"^(ANTHROPIC|NOTIFY|SMTP|EMAIL|TEAMS|MS_|GRAPH|SLACK|CLIENT_ID|CLIENT_SECRET|TENANT_ID"
    r"|APP_BASE_URL|ADJUD_)"
)
# The demo people (data/config/users.yaml)
USERS = {
    "Site user 101": "site101.coord",
    "Site user 102": "site102.coord",
    "Safety Specialist": "ss.anna",
    "Data Manager": "dm.dana",
    "Admin": "admin.lena",
    "Database Programmer": "dbp.omar",
    "Database Programmer 2": "dbp.tomas",
    "CEC Coordinator": "cec.sofia",
    "Adjudicator A": "adj.okafor",
    "Adjudicator B": "adj.lindqvist",
    "Adjudicator C": "adj.reyes",
}


class Demo:
    def __init__(self, work: Path, port: int) -> None:
        self.work, self.port = work, port
        self.root = work / "data"
        self.base = f"http://127.0.0.1:{port}"
        self.paths = DataPaths(self.root)
        self.procs: dict[str, subprocess.Popen[bytes]] = {}
        self.clients: dict[tuple[str, str], httpx.Client] = {}

    # -- the folder and the servers -------------------------------------------------------

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not UNSAFE.match(k)}
        return env | {
            "ADJUD_DATA_DIR": str(self.root),
            "ADJUD_WEB_HOST": "127.0.0.1",
            "ADJUD_WEB_PORT": str(self.port),
            "ADJUD_AI_MODE": "replay",
            "ADJUD_AGENT_MODE": "off",
            "NOTIFY_CHANNELS": "console",
            "APP_BASE_URL": self.base,
        }

    def tool(self, *args: str) -> None:
        log = self.work / "tools.log"
        with log.open("a") as out:
            subprocess.run(  # noqa: S603
                [sys.executable, "-m", *args],
                cwd=REPO,
                env=self.env(),
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
            )

    def build(self) -> None:
        """A fresh short demo with the seeded studies, the e-mail domain masked."""
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir(parents=True)
        self.tool("tools.reset_demo", "--preload")
        self.tool("tools.seed_studies")
        self.mask()

    def mask(self) -> None:
        files = [self.root / "config" / "users.yaml", *self.root.glob("config/*/study.yaml")]
        for f in files:
            text = f.read_text()
            for real, fake in MASK.items():
                text = text.replace(real, fake)
            f.write_text(text)
        left = [
            str(f)
            for f in self.root.rglob("*")
            if f.is_file()
            and f.suffix in (".yaml", ".yml", ".json", ".jsonl")
            and "techobserver" in f.read_text()
        ]
        if left:
            raise SystemExit(f"the company domain is still in {left}")

    def start(self, name: str, module: str) -> None:
        log = (self.work / f"{name}.log").open("ab")
        self.procs[name] = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", module],
            cwd=REPO,
            env=self.env(),
            stdout=log,
            stderr=subprocess.STDOUT,
        )

    def start_app(self) -> None:
        self.start("app", "adjud.api")
        end = time.time() + 120
        while time.time() < end:
            try:
                if httpx.get(f"{self.base}/api/session/people", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise SystemExit(f"the app did not start; see {self.work / 'app.log'}")

    def start_runner(self) -> None:
        if "runner" not in self.procs:
            self.start("runner", "adjud.runner")

    def stop(self) -> None:
        for c in self.clients.values():
            c.close()
        for p in self.procs.values():
            p.terminate()
        for p in self.procs.values():
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()

    # -- acting as a person ---------------------------------------------------------------

    def client(self, person: str, study: str | None = STUDY) -> httpx.Client:
        """Signed in as the person, in the study (None: no study, as the Admin works)."""
        key = (person, study)
        if key not in self.clients:
            c = httpx.Client(base_url=f"{self.base}/api", timeout=300)
            ok(c.post("/session", json={"user_id": USERS[person], "password": PASSWORD}))
            if study:
                ok(c.post(f"/studies/{study}/open"))
            self.clients[key] = c
        return self.clients[key]

    @property
    def driver(self) -> Driver:
        return Driver(self.paths, self.base)

    def state(self, case: str) -> str:
        return FileCaseStore(self.paths, study=STUDY).state(case).state.value

    def wait(self, case: str, *states: str, seconds: int = 900) -> str:
        end = time.time() + seconds
        while time.time() < end:
            s = self.state(case)
            if s in states:
                return s
            time.sleep(2)
        raise SystemExit(f"{case} is still {self.state(case)}, not {' or '.join(states)}")

    def cases(self) -> list[str]:
        return sorted(FileCaseStore(self.paths, study=STUDY).list_cases())

    # -- the steps before a role's own ----------------------------------------------------

    def import_queued(self) -> None:
        ok(self.client("Data Manager").post("/import/queued"))

    def publish_ae_form(self) -> None:
        c = self.client("Database Programmer")
        form = "adverse_event_demo01"
        ok(
            c.post(
                "/forms", json={"form_id": form, "title": "Adverse event", "template": "ae_generic"}
            )
        )
        ok(c.post(f"/forms/{form}/publish", json={"reason": "First AE form for the Demo Study"}))

    def site_submits(self, case: str) -> None:
        cs = FileCaseStore(self.paths, study=STUDY).state(case)
        self.start_runner()
        self.driver.site_submits(case, STUDY, cs.subject.split("-")[1], cs.subject, cs.ae_id)
        self.wait(case, "QC_REVIEW")

    def quality_check(self, case: str) -> None:
        """Pass, signing the narrative as the recorded AI drafted it (with its page citations;
        tools.drive_cases would replace them), with any safety assessment answered."""
        c = self.client("Safety Specialist")
        qc = ok(c.get(f"/cases/{case}/qc"))
        form = qc.get("assessment")
        fields = [f for s in form["form"]["sections"] for f in s["fields"]] if form else []
        body = {
            "password": PASSWORD,
            "narrative": (qc.get("review") or {}).get("narrative") or COURSE,
            "reason": "Documents present and consistent with the AE",
            "assessment": answers(fields) if form else None,
        }
        ok(c.post(f"/cases/{case}/qc/pass", json=body))
        self.wait(case, "READY_FOR_ADJUDICATION")

    def submit_ae_form(self, case: str) -> None:
        """The Data Manager submits the AE form: the values from the EDC, and the first option
        of each required field still empty."""
        c = self.client("Data Manager")
        f = ok(c.get(f"/cases/{case}/ae-form"))
        given = {k: v for k, v in f["values"].items() if v not in (None, "", [])}
        for s in f["form"]["sections"]:
            for field in s["fields"]:
                if field.get("required") and field["id"] not in given and field.get("options"):
                    given[field["id"]] = field["options"][0]["value"]
        ok(
            c.post(
                f"/cases/{case}/ae-form",
                json={"answers": given, "form_id": f["form_id"], "version": f["version"]},
            )
        )

    def assign(self, case: str, *names: str) -> None:
        c = self.client("Data Manager")
        ids = [USERS[n] for n in names]
        retry(lambda: c.post(f"/cases/{case}/assignments/add", json={"adjudicators": ids}))
        # the runner writes the adjudication package first (409 until it is ready)
        retry(lambda: c.post(f"/cases/{case}/assignments/start"))
        self.wait(case, "ADJ_REVIEW")

    def review(self, case: str, person: str, change: dict[str, Any] | None = None) -> None:
        """Sign a review with answers that fit the case: the event confirmed as the AE form
        names it, serious, its own onset date, no device; `change` differs from that."""
        c = self.client(person)
        rv = ok(c.get(f"/cases/{case}/review"))
        ae = ok(self.client("Data Manager").get(f"/cases/{case}/ae-form"))["values"]
        likely = {
            "event_confirmed": "yes",
            "event_classification": "myocardial_infarction",
            "seriousness": "serious",
            "onset_date": ae.get("AESTDTC"),
            "related_to_study_drug": "not_related",
            "related_to_device": "not_applicable",
            "rationale": "Chest pain, raised troponin and ST changes on the ECG fit a "
            "myocardial infarction [dossier p. 2].",
        }
        ids = {f["id"] for f in rv["fields"]}
        given = answers(rv["fields"]) | {
            k: v for k, v in (likely | (change or {})).items() if k in ids and v
        }
        ok(c.post(f"/cases/{case}/review/sign", json={"password": PASSWORD, "answers": given}))

    def to_committee(self, case: str) -> None:
        """Adjudicators A and B disagree on the drug; C gives a third answer."""
        self.review(case, "Adjudicator A", {"related_to_study_drug": "related"})
        self.review(case, "Adjudicator B", {"related_to_study_drug": "not_related"})
        self.wait(case, "ADJ3_REVIEW")
        self.review(case, "Adjudicator C", {"related_to_study_drug": "unable_to_assess"})
        self.wait(case, "CEC_MEETING")

    def record_meeting(self, case: str) -> None:
        c = self.client("CEC Coordinator")
        ok(
            c.post(
                f"/cases/{case}/committee/meeting",
                json={
                    "held_on": time.strftime("%Y-%m-%d"),
                    "attendees": [
                        USERS[n] for n in ("Adjudicator A", "Adjudicator B", "Adjudicator C")
                    ],
                    "summary": "The committee reviewed the dossier and the three rationales "
                    "and agreed the event is not related to the study drug.",
                    "decisions": {"related_to_study_drug": "not_related"},
                },
            )
        )

    def consensus(self, case: str) -> None:
        c = self.client("Adjudicator A")
        view = ok(c.get(f"/cases/{case}/committee"))
        ok(
            c.post(
                f"/cases/{case}/committee/consensus",
                json={"password": PASSWORD, "shown": view["meeting"]["ref"]},
            )
        )
        self.wait(case, "OUTCOME")

    def sign_off(self, case: str) -> None:
        c = self.client("Adjudicator A")
        sign = ok(c.get(f"/cases/{case}/outcome"))["sign_off"]
        ok(
            c.post(
                f"/cases/{case}/outcome/sign-off",
                json={"password": PASSWORD, "shown": sign["shown"]},
            )
        )
        self.wait(case, "CLOSED")


def retry(call: Callable[[], httpx.Response], seconds: int = 300) -> Any:
    """A step the runner must get ready for first: tried again until it is accepted."""
    end = time.time() + seconds
    while True:
        r = call()
        if r.status_code < 400 or time.time() > end:
            return ok(r)
        time.sleep(3)


def ok(r: httpx.Response) -> Any:
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.request.url.path}: {r.status_code} {r.text[:300]}")
    return r.json()
