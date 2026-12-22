"""Which Teams chat or channel acts as whom (plan P-71, P-73): `data/teams/acting_as.json`.

"act as <person> [in <STUDY>]" binds the chat or channel it was typed in to that person
in that study, with the Teams address (`service_url`) the message came from. The Agent
reads it to know whom it acts as there; the runner reads it to post each person's notices
to the chats bound to them (`adjud.microsoft.TeamsChannel`). No Teams SDK here, so both
read it the same way.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from adjud.store import write_atomic
from adjud.teams_app.logs import FOLDER

log = logging.getLogger("adjud.teams_app")


@dataclass(frozen=True)
class Chat:
    conversation: str  # the chat or channel id, as Teams names it
    service_url: str  # where the bot posts to it


@dataclass
class Chats:
    root: Path  # the data folder

    @property
    def path(self) -> Path:
        return self.root / FOLDER / "acting_as.json"

    def acting(self) -> dict[str, dict[str, str]]:
        """Chat or channel id -> {"person", "study", "service_url"}: what "act as" chose
        there (bindings from before P-73 have no service_url)."""
        if not self.path.exists():
            return {}
        try:
            return dict(json.loads(self.path.read_text()))
        except (ValueError, TypeError):
            log.warning("teams/acting_as.json is not readable: nobody is chosen")
            return {}

    def bind(self, conversation: str, person: str, study: str, service_url: str = "") -> None:
        entry = {"person": person, "study": study}
        if service_url:
            entry["service_url"] = service_url
        mapping = {**self.acting(), conversation: entry}
        write_atomic(self.path, json.dumps(mapping, indent=1).encode(), overwrite=True)

    def of(self, person: str, study: str) -> list[Chat]:
        """The chats and channels bound to this person in this study that the bot can post
        to, in the order they were bound."""
        return [
            Chat(conversation, b["service_url"])
            for conversation, b in self.acting().items()
            if b.get("person") == person and b.get("study") == study and b.get("service_url")
        ]
