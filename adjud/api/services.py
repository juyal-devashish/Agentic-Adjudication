"""The workflow objects the API calls, built once per app from one data folder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml

from adjud.documents import DocumentProcessor
from adjud.flow2 import Flow2
from adjud.flow4 import Flow4
from adjud.paths import DataPaths
from adjud.qc import Checklist
from adjud.slack_app.core import Workspace


@dataclass
class Services:
    paths: DataPaths
    study: str = "DEMO01"
    base_url: str = "http://localhost:8000"
    ws: Workspace = field(init=False)

    def __post_init__(self) -> None:
        self.ws = Workspace(self.paths, self.study, base_url=self.base_url)
        self.pipe = self.ws.pipe
        self.store = self.ws.store
        self.flow2 = Flow2(self.store, self.paths.config)
        self.flow3 = self.ws.flow3
        self.flow4 = Flow4(self.store, self.paths.config)
        self.processor = DocumentProcessor(self.store, self.paths.config, self.study)

    # -- people and the study ----------------------------------------------------------------

    def users(self) -> list[dict[str, Any]]:
        return yaml.safe_load((self.paths.config / "users.yaml").read_text())["users"]

    def user(self, user_id: str) -> dict[str, Any] | None:
        return next((u for u in self.users() if u["id"] == user_id), None)

    def study_config(self) -> dict[str, Any]:
        return yaml.safe_load((self.paths.study_config(self.study) / "study.yaml").read_text())

    def site_name(self, site: str | None) -> str:
        names = self.study_config().get("site_names") or {}
        return names.get(str(site), f"site {site}")

    def checklist(self) -> Checklist:
        return Checklist.for_study(self.paths.config, self.study)

    def doc_label(self, type_: str) -> str:
        return self.checklist().label(type_)
