"""The workflow objects the API calls: one `Services` per study, built on that study's own
store (P-67), and the `Platform` that holds them for one data folder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml

from adjud.agent.workspace import Workspace
from adjud.documents import DocumentProcessor
from adjud.flow2 import Flow2
from adjud.flow4 import Flow4
from adjud.paths import DataPaths
from adjud.qc import Checklist
from adjud.studies import StudyStore, identities, people


@dataclass
class Services:
    paths: DataPaths
    study: str = "DEMO01"
    base_url: str = "http://localhost:8000"
    ws: Workspace = field(init=False)

    def __post_init__(self) -> None:
        self.ws = Workspace(self.paths, self.study, base_url=self.base_url)
        self.pipe = self.ws.pipe
        self.store = self.ws.store  # this study's cases only
        self.flow2 = Flow2(self.store, self.paths.config, self.study)
        self.flow3 = self.ws.flow3
        self.flow4 = Flow4(self.store, self.paths.config, self.study)
        self.processor = DocumentProcessor(self.store, self.paths.config, self.study)

    # -- people and the study ----------------------------------------------------------------

    def users(self) -> list[dict[str, Any]]:
        """The study's members, each in their role in it."""
        return list(people(self.paths, self.paths.config, self.study).values())

    def user(self, user_id: str) -> dict[str, Any] | None:
        """This person as the study knows them; None if they are not a member."""
        return people(self.paths, self.paths.config, self.study).get(user_id)

    def study_config(self) -> dict[str, Any]:
        return yaml.safe_load((self.paths.study_config(self.study) / "study.yaml").read_text())

    def site_name(self, site: str | None) -> str:
        names = self.study_config().get("site_names") or {}
        return names.get(str(site), f"site {site}")

    def checklist(self) -> Checklist:
        return Checklist.for_study(self.paths.config, self.study)

    def doc_label(self, type_: str) -> str:
        return self.checklist().label(type_)


@dataclass
class Platform:
    """Every study of one data folder (P-67): the register, and each study's Services,
    built the first time the study is used."""

    paths: DataPaths
    base_url: str = "http://localhost:8000"
    built: dict[str, Services] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.studies = StudyStore(self.paths)
        self.studies.migrate()  # a folder from before P-67 becomes the Demo Study

    def services(self, study: str) -> Services:
        if study not in self.built:
            self.built[study] = Services(self.paths, study, base_url=self.base_url)
        return self.built[study]

    def services_if_member(self, study: str, user_id: str) -> Services | None:
        if study not in self.studies.studies():
            return None
        svc = self.services(study)
        return svc if svc.user(user_id) is not None else None

    def identity(self, user_id: str) -> dict[str, Any] | None:
        """A person as users.yaml knows them, in no study."""
        return next((u for u in identities(self.paths.config) if u["id"] == user_id), None)
