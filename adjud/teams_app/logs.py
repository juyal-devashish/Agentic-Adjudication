"""The Teams Agent's two hash-chained logs (plan P-71), under `data/teams/`.

`conversations.jsonl`: every turn of a conversation with the Agent, and every switch of
whom it acts as. As in Slack (P-58, Q18): the Teams user, whom the Agent acted as, in which
study, the case (if any), the tools called, and the reply as posted or that the PHI gate
held it, by category only. What the person typed is never stored: people may type
identifiers.

`actions.jsonl`: what the Agent did as a person outside a case's own events (an import or
a pull), as the Slack actions log records it for Slack (ADR 0003).

`tools.verify_log` checks both (`adjud.integrity.verify_all`); a demo reset removes them
with the cases they name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from adjud.chain import ChainedLog
from adjud.events import Clock, utc_now
from adjud.paths import DataPaths
from adjud.slack_app.core import SlackActionsLog

FOLDER = "teams"
CONVERSATIONS = "conversations.jsonl"
ACTIONS = "actions.jsonl"


@dataclass
class TeamsConversationLog:
    paths: DataPaths
    clock: Clock = field(default=utc_now)

    @property
    def log(self) -> ChainedLog:
        return ChainedLog(self.paths.root / FOLDER / CONVERSATIONS, clock=self.clock)

    def record(
        self,
        *,
        teams_user: str,
        acting_as: str | None,
        study: str | None,
        conversation: str,
        thread: str,
        kind: str,  # turn | switch
        outcome: str,  # posted | held | refused | failed
        case_id: str | None = None,
        source: str = "code",  # ai | code (the Agent's AI did not answer)
        mode: str | None = None,
        simulated: bool = False,
        tools: list[dict[str, Any]] | None = None,
        reply: str | None = None,
        held: dict[str, Any] | None = None,
        note: str | None = None,
        attachments: int = 0,
        done: list[dict[str, Any]] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "teams_user": teams_user,
            "acting_as": acting_as,
            "study": study,
            "conversation": conversation,
            "thread": thread,
            "kind": kind,
            "case_id": case_id,
            "source": source,
            "mode": mode,
            "simulated": simulated,
            "tools": [{"tool": t["tool"], "error": bool(t.get("error"))} for t in tools or []],
            "outcome": outcome,
        }
        if reply is not None:  # posted, so it passed the PHI gate
            entry["reply"] = reply
        if held is not None:
            entry["held"] = held
        if note:
            entry["note"] = note
        if attachments:  # counted only: names may identify, and nothing is taken (P-71)
            entry["attachments"] = attachments
        if done:
            entry["done"] = done
        self.log.append(entry)


@dataclass
class TeamsActionsLog(SlackActionsLog):
    """The Slack actions log's record, for Teams: the same fields, `teams_user` for who."""

    @property
    def log(self) -> ChainedLog:
        return ChainedLog(self.paths.root / FOLDER / ACTIONS, clock=self.clock)

    def record(
        self,
        slack_user: str,  # the Teams user here; the name is the shared tools' (agent_tools)
        acting_as: str | None,
        action: str,
        *,
        cases: list[str] | None = None,
        result: str = "done",
        reason: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "teams_user": slack_user,
            "acting_as": acting_as,
            "action": action,
            "cases": cases or [],
            "result": result,
        }
        if reason:
            entry["reason"] = reason
        if detail:
            entry["detail"] = detail
        self.log.append(entry)
