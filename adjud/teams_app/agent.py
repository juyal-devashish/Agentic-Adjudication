"""The Agent in Microsoft Teams (plan P-71, ADR 0011): a conversation with the app, as one
person.

A person writes to the bot in a 1:1 chat, or in a channel of the demo team; the Agent
answers in that message's thread, as that person, with that role's tools only
(`adjud.agent.tools`, enforced in code, P-58 Q5). Every text it posts passes the PHI gate
first (`adjud.agent.phi_gate`); a held reply says so and links to the app. Signed steps
are never done here: every reply carries *Open in the app*.

Who the Agent acts as: whom this chat or channel was set to with "act as <person>" (in the
demo one Teams account plays every part: one channel per role, or one chat switched as it
goes), else the person whose `teams_user_id` in users.yaml is the writer's (real use).
"act as <person> in <STUDY>" also chooses the study; the default is `ADJUD_TEAMS_STUDY`,
else the demo study. The binding keeps the chat's Teams address, so the runner posts that
person's notices there (`adjud.teams_app.chats`, P-73).

- The bot cannot read a Teams thread back, and nothing a person types is stored, so the
  conversation so far is kept in memory only, per thread, the last `MAX_HISTORY`
  messages. A restart forgets it; the conversation log keeps every turn.
- A notice is a new post, so a reply to it is not tied to its case. A case is taken from
  the case ID the person names, and then kept for that thread.
- Files are not taken (ADR 0005): a message with files is answered with the Documents page.
- Teams may deliver a message again when a turn is slow: each activity id is answered once.

Nothing here imports the Teams SDK: `adjud.teams_app.app` turns activities into `Incoming`
and `Outgoing` into cards, so these rules are tested offline (tests/test_teams_agent.py).
"""

from __future__ import annotations

import logging
import os
import re
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any

from adjud.agent.phi_gate import HOLD_TEXT, PhiGate, Verdict
from adjud.agent.tools import Turn, agent_toolbox
from adjud.agent.workspace import Workspace
from adjud.ai.functions import TEAMS_AGENT
from adjud.ai.gateway import KEY_INVALID, AgentContext, AgentReply, ChatMessage, Gateway
from adjud.events import Clock, utc_now
from adjud.paths import DataPaths
from adjud.studies import StudyStore
from adjud.teams_app.chats import Chats
from adjud.teams_app.logs import TeamsActionsLog, TeamsConversationLog

log = logging.getLogger("adjud.teams_app")
DEFAULT_STUDY = "DEMO01"
MAX_HISTORY = 20  # earlier messages of the thread sent with each turn
SEEN = 500  # activity ids remembered, so a message delivered again is answered once
ACT_RE = re.compile(r"^\s*act[\s-]*as\s+(?P<who>.+?)(?:\s+in\s+(?P<study>[A-Za-z][A-Za-z0-9]*))?"
                    r"\s*[.!]?\s*$", re.IGNORECASE)  # fmt: skip

NO_PERSON = ("Tell me whom I act as here first: type **act as** and a name, for example "
             "`act as Site user 101` or `act as Safety Specialist in CARD02`.")  # fmt: skip
SWITCHED = ("Here I act as **{who}** in study **{study}**. Ask me about your tasks and cases. "
            "Signatures stay in the app.")  # fmt: skip
NO_MATCH = (
    "Nobody in study {study} matches '{words}'. Try a role or a name, e.g. `act as Data Manager`."
)
MANY = "'{words}' matches {names}. Be more precise."
NO_STUDY = "There is no study {study}, or you named one this person is not in."
NO_AI = "I can't answer questions right now. Here is what is waiting for you:"
NOTHING = "I can't answer questions right now, and nothing is waiting for you."
FAILED = "Something went wrong with that answer. Your tasks are in the app."
NO_FILES = ("Files are not taken in Teams, so nothing was added. Upload them on the Documents "
            "page in the app.")  # fmt: skip
CASE_RE = re.compile(r"\b[A-Z][A-Z0-9]*-\d{4}\b")
SUBJECT_RE = re.compile(r"\b[A-Z][A-Z0-9]*-\d{3}-\d{4}\b")
LANDING = {  # each role's own work page in the app (P-56)
    "data_manager": "import",
    "site": "documents",
    "safety_specialist": "qc",
    "cec_coordinator": "assignments",
    "adjudicator": "adjudicate",
}


def done_text(done: list[dict[str, Any]]) -> str:
    """What the Agent's tools did in a turn whose answer then failed, in words: the
    person learns that it happened, never only that something went wrong."""
    lines = []
    for d in done:
        action, case = d.get("action"), d.get("case")
        if action in ("import", "pull") and d.get("result") == "done":
            n = len(d.get("cases") or [])
            lines.append(f"The {action} is done: {n} new case{'s' if n != 1 else ''}"
                         + (f" ({', '.join(d['cases'])})." if n else "."))  # fmt: skip
        elif action == "narrative_draft":
            lines.append(f"Saved the narrative draft of {case}, unsigned. Sign it in the app.")
        elif action == "query_draft":
            lines.append(f"Saved the Site Query draft of {case}, unsigned. Nothing goes to the "
                         "site until it is signed in the app.")  # fmt: skip
    return "\n".join(lines)


@dataclass(frozen=True)
class Incoming:
    """One message to the bot, as `app.py` reads it from the Teams activity."""

    activity_id: str
    teams_user: str  # the writer's Entra object id when Teams gives it, else their account id
    conversation: str  # the chat or the channel
    thread: str  # the reply chain's root message, or the conversation when there is none
    text: str  # with the bot's @mention taken out
    attachments: int = 0  # files attached (cards and the like are not counted)
    service_url: str = ""  # where the bot posts to this conversation (for notices, P-73)


@dataclass(frozen=True)
class Outgoing:
    """What the bot posts: the text (or the hold notice), the app link, and a footer."""

    text: str
    url: str | None
    footer: str
    held: bool = False


@dataclass
class TeamsAgent:
    paths: DataPaths
    base_url: str = "http://localhost:8000"
    default_study: str = field(default_factory=lambda: os.environ.get("ADJUD_TEAMS_STUDY")
                               or DEFAULT_STUDY)  # fmt: skip
    clock: Clock = field(default=utc_now)
    gateways: dict[str, Gateway] = field(default_factory=dict)  # per study; tests pass replay
    history: dict[tuple[str, str], deque[ChatMessage]] = field(default_factory=dict)
    thread_cases: dict[tuple[str, str], str] = field(default_factory=dict)
    seen: OrderedDict[str, None] = field(default_factory=OrderedDict)

    def __post_init__(self) -> None:
        self.conversations = TeamsConversationLog(self.paths, clock=self.clock)
        self.actions = TeamsActionsLog(self.paths, clock=self.clock)
        self.chats = Chats(self.paths.root)
        self._ws: dict[str, Workspace] = {}
        self._gates: dict[str, PhiGate] = {}

    # -- parts per study ------------------------------------------------------------------------

    def workspace(self, study: str) -> Workspace:
        if study not in self._ws:
            self._ws[study] = Workspace(self.paths, study=study, base_url=self.base_url,
                                        clock=self.clock)  # fmt: skip
        return self._ws[study]

    def gateway(self, ws: Workspace) -> Gateway:
        if ws.study not in self.gateways:
            self.gateways[ws.study] = Gateway.for_study(ws.store, ws.paths.config, ws.study)
        return self.gateways[ws.study]

    def gate(self, ws: Workspace) -> PhiGate:
        if ws.study not in self._gates:
            self._gates[ws.study] = PhiGate.for_workspace(ws)
        return self._gates[ws.study]

    # -- whom this conversation is ----------------------------------------------------------------

    def acting(self) -> dict[str, dict[str, str]]:
        """Chat or channel id -> {"person", "study", ...}: what "act as" chose there."""
        return self.chats.acting()

    def who(self, msg: Incoming) -> tuple[Workspace, dict[str, Any]] | None:
        """The study and person the Agent acts as for this message, or None."""
        chosen = self.acting().get(msg.conversation)
        if chosen:
            ws = self.workspace(chosen["study"])
            person = ws.people.by_id.get(chosen["person"])
            if person is not None:  # still a member of that study in that role
                return ws, person
        ws = self.workspace(self.default_study)
        own = next((u for u in ws.people.users if u.get("teams_user_id") == msg.teams_user), None)
        return (ws, own) if own else None

    # -- a message to the Agent --------------------------------------------------------------------

    def handle(self, msg: Incoming) -> Outgoing | None:
        """The reply to post, or None for a message already answered. Never raises: a
        failed turn is answered and recorded."""
        if msg.activity_id in self.seen:
            return None
        self.seen[msg.activity_id] = None
        while len(self.seen) > SEEN:
            self.seen.popitem(last=False)
        try:
            return self._turn(msg)
        except Exception as exc:  # the person still gets an answer, and it is recorded
            log.exception("the Teams Agent's turn failed")
            self.conversations.record(teams_user=msg.teams_user, acting_as=None, study=None,
                                      conversation=msg.conversation, thread=msg.thread,
                                      kind="turn", outcome="failed",
                                      note=type(exc).__name__)  # fmt: skip
            return Outgoing(FAILED, None, "Synthetic data only.")

    def _turn(self, msg: Incoming) -> Outgoing:
        base = {"teams_user": msg.teams_user, "conversation": msg.conversation,
                "thread": msg.thread}  # fmt: skip
        if m := ACT_RE.match(msg.text):
            return self._act_as(msg, m.group("who"), m.group("study"), base)
        found = self.who(msg)
        if found is None:
            self.conversations.record(**base, acting_as=None, study=None, kind="turn",
                                      outcome="refused", note="no person")  # fmt: skip
            return Outgoing(NO_PERSON, None, "Synthetic data only.")
        ws, person = found
        record: dict[str, Any] = {**base, "acting_as": person["id"], "study": ws.study,
                                  "kind": "turn", "attachments": msg.attachments}  # fmt: skip
        if msg.attachments and not msg.text.strip():
            return self._say(ws, person, None, NO_FILES, record, source="code")
        key = (msg.conversation, msg.thread)
        case_id = self._case_named(ws, person, msg.text) or self.thread_cases.get(key)
        if case_id:
            self.thread_cases[key] = case_id
        context = AgentContext(person=person["id"], name=person["name"], role=person["role"],
                               site=person.get("site"), case_id=case_id)  # fmt: skip
        earlier = self.history.setdefault(key, deque(maxlen=MAX_HISTORY))
        messages = [*earlier, ChatMessage(role="user", text=msg.text)]
        turn = Turn(user=msg.teams_user, actions=self.actions, via="teams")
        if msg.text.strip():
            toolbox = agent_toolbox(ws, person, turn)
            reply = self.gateway(ws).converse(context, messages, toolbox, fn=TEAMS_AGENT)
        else:
            reply = AgentReply("off", "unavailable", note="an empty message")
        looked_at = self._cases_in_tools(ws, person, reply)
        about = case_id or (looked_at[0] if len(looked_at) == 1 else None)
        record |= {"case_id": about, "mode": reply.mode, "simulated": reply.simulated,
                   "tools": reply.tool_calls, "note": reply.note or None}  # fmt: skip
        if turn.done:
            record["done"] = turn.done
        if reply.ok:
            text = reply.text + (f"\n\n{NO_FILES}" if msg.attachments else "")
            cases = {*filter(None, [about]), *looked_at, *self._cases_named(ws, reply.text)}
            out = self._say(ws, person, about, text, record, source="ai", cases=cases,
                            label=reply.label)  # fmt: skip
        elif done := done_text(turn.done):  # a tool acted, then the turn failed
            out = self._say(ws, person, about, done, record, source="code")
        else:
            out = self._say(ws, person, about, self._fallback(ws, person, reply.note), record,
                            source="code")  # fmt: skip
        earlier.append(ChatMessage(role="user", text=msg.text))
        earlier.append(ChatMessage(role="assistant", text=out.text))
        return out

    def _act_as(self, msg: Incoming, words: str, study: str | None,
                base: dict[str, Any]) -> Outgoing:  # fmt: skip
        study = (study or (self.acting().get(msg.conversation) or {}).get("study")
                 or self.default_study).upper()  # fmt: skip
        if study not in StudyStore(self.paths).studies():
            text = NO_STUDY.format(study=study)
            self.conversations.record(**base, acting_as=None, study=None, kind="switch",
                                      outcome="refused", note="no such study")  # fmt: skip
            return Outgoing(text, None, "Synthetic data only.")
        ws = self.workspace(study)
        matches = ws.people.find(words)
        if len(matches) != 1:
            names = ", ".join(u["name"] for u in matches[:6])
            text = (MANY.format(words=words, names=names) if matches
                    else NO_MATCH.format(study=study, words=words))  # fmt: skip
            self.conversations.record(**base, acting_as=None, study=study, kind="switch",
                                      outcome="refused", note="no single match")  # fmt: skip
            return Outgoing(text, None, "Synthetic data only.")
        (person,) = matches
        self.chats.bind(msg.conversation, person["id"], study, msg.service_url)
        for key in [k for k in self.history if k[0] == msg.conversation]:  # a new person:
            self.history.pop(key)  # nothing said as the last one carries over (Q5)
            self.thread_cases.pop(key, None)
        text = SWITCHED.format(who=ws.people.describe(person), study=study)
        record = {**base, "acting_as": person["id"], "study": study, "kind": "switch"}
        return self._say(ws, person, None, text, record, source="code")

    def _fallback(self, ws: Workspace, person: dict[str, Any], note: str = "") -> str:
        """The answer without AI: the person's Tasks. A key problem is named, so the
        presenter knows to fix it."""
        why = f"\n\n_({note})_" if note.startswith(KEY_INVALID) else ""
        tasks = ws.tasks(person)
        if not tasks:
            return NOTHING + why
        lines = [f"- {t.case_id + ': ' if t.case_id else ''}{t.words}" for t in tasks[:10]]
        return NO_AI + why + "\n\n" + "\n".join(lines)

    # -- posting -----------------------------------------------------------------------------------

    def _say(self, ws: Workspace, person: dict[str, Any], case_id: str | None, text: str,
             record: dict[str, Any], *, source: str, cases: set[str] | None = None,
             label: str | None = None) -> Outgoing:  # fmt: skip
        """`text` if the PHI gate passes it, else the hold notice; with the app link for
        this person; recorded either way."""
        try:
            verdict = self.gate(ws).check(text, cases or set(filter(None, [case_id])))
        except Exception as exc:  # no gate, no post: the text is held
            log.exception("the PHI gate is not available")
            verdict = Verdict(True, {}, type(exc).__name__)
        url = ws.link(person, self._page(ws, person, case_id), case_id)
        if verdict.held:
            self.conversations.record(**record, source=source, outcome="held",
                                      held=verdict.summary)  # fmt: skip
            return Outgoing(HOLD_TEXT, url, "Synthetic data only.", held=True)
        self.conversations.record(**record, source=source, outcome="posted", reply=text)
        footer = f"{label} · Synthetic data only." if label else "Synthetic data only."
        return Outgoing(text, url, footer)

    def _page(self, ws: Workspace, person: dict[str, Any], case_id: str | None) -> str:
        if case_id:
            task = next((t for t in ws.tasks(person) if t.case_id == case_id), None)
            if task:
                return task.page
            own = person["role"] in ("site", "safety_specialist")
            return LANDING[person["role"]] if own else "record"
        return LANDING.get(person["role"], "record")

    # -- cases -------------------------------------------------------------------------------------

    def _case_named(self, ws: Workspace, person: dict[str, Any], text: str) -> str | None:
        """The first case ID in the message that is one of this person's cases."""
        mine = {cs.case_id for cs in ws.cases(person)}
        return next((c for c in CASE_RE.findall(text.upper()) if c in mine), None)

    def _cases_in_tools(self, ws: Workspace, person: dict[str, Any],
                        reply: AgentReply) -> list[str]:  # fmt: skip
        out: list[str] = []
        for call in reply.tool_calls:
            named = str((call.get("input") or {}).get("case") or "")
            case_id = ws.find_case(person, named) if named else None
            if case_id and case_id not in out:
                out.append(case_id)
        return out

    def _cases_named(self, ws: Workspace, text: str) -> set[str]:
        """Cases a reply names by case ID or subject ID: their seeded values are checked."""
        ids, subjects = set(CASE_RE.findall(text)), set(SUBJECT_RE.findall(text))
        return {cs.case_id for cs in ws.store.list_case_states()
                if cs.case_id in ids or cs.subject in subjects}  # fmt: skip
