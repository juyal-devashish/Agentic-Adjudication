"""The `console` Channel: each notice as it would be sent, written to the runner's log and
to `outbox/console.log` (plan P-63). For local runs and tests, so the demo works before
any Teams, Outlook or Slack setup. The text is the same as every other Channel's
(`adjud.message`): case ID, task and link, no clinical content.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from adjud.events import Clock, format_time, utc_now
from adjud.message import compose, organisation

CONSOLE = "console"
log = logging.getLogger("adjud.console")


@dataclass
class ConsoleChannel:
    outbox: Path  # the data folder's outbox/
    config_dir: Path
    base_url: str = "http://localhost:8000"
    clock: Clock = field(default=utc_now)
    name: str = CONSOLE

    @property
    def path(self) -> Path:
        return self.outbox / "console.log"

    def send(self, note: dict[str, Any], people: list[dict[str, Any]]) -> None:
        signer = organisation(self.config_dir, note.get("study", ""))
        at = format_time(self.clock())
        blocks = []
        for p in people:
            message = compose(note, p, self.base_url, signer)
            who = p.get("name") or p["id"]
            log.info("notice for %s: %s (%s)", who, message.subject, message.link)
            blocks.append(
                f"--- {at} to {who} ({p.get('role', 'mailbox')}) notice {note['id']}\n"
                f"Subject: {message.subject}\n\n{message.text()}\n"
            )
        self.outbox.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write("\n".join(blocks) + "\n")
