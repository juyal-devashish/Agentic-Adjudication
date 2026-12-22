"""The Agent in Microsoft Teams (plan P-71, ADR 0011): whom it acts as ("act as" per chat
or channel, else `teams_user_id`), one reply per message, the PHI gate on every reply, the
answer from code without AI, files not taken, the conversation log and its verification,
and the SDK side (an activity read, a reply card built).

The Agent runs on replay with answers written in the test's own folder (labelled
simulated); nothing here reaches Teams or the Claude API."""

from __future__ import annotations

import json
import os
from pathlib import Path

from adjud.agent.phi_gate import HOLD_TEXT
from adjud.agent.tools import agent_toolbox
from adjud.agent.workspace import Workspace
from adjud.ai.config import AiConfig
from adjud.ai.functions import TEAMS_AGENT
from adjud.ai.gateway import AgentContext, ChatMessage, Gateway, conversation_hash
from adjud.integrity import verify_all
from adjud.teams_app.agent import NO_AI, NO_FILES, NO_PERSON, Incoming, TeamsAgent
from adjud.teams_app.app import card, incoming
from adjud.teams_app.chats import Chat, Chats
from adjud.teams_app.logs import TeamsActionsLog, TeamsConversationLog
from tests import test_agent_tools as with_cases

data, ws = with_cases.data, with_cases.ws  # fixtures: the demo's three cases, imported
ME = "8f0c0000-0000-0000-0000-00000000c0de"  # the presenter's Teams (Entra) user
CHAT = "a:1presenter-chat"
_ids = iter(range(10_000))


def teams_agent(ws: Workspace, tmp_path: Path, mode: str = "replay") -> TeamsAgent:
    cfg = AiConfig(mode="off", modes={"teams_agent": mode}, functions={"teams_agent": True})
    gw = Gateway(ws.store, cfg, tmp_path / "replays", env={})
    return TeamsAgent(ws.paths, base_url="http://app.test", default_study="DEMO01",
                      gateways={"DEMO01": gw})  # fmt: skip


def say(text: str, conversation: str = CHAT, files: int = 0, activity: str | None = None,
        thread: str | None = None) -> Incoming:  # fmt: skip
    return Incoming(activity_id=activity or f"act-{next(_ids)}", teams_user=ME,
                    conversation=conversation, thread=thread or conversation, text=text,
                    attachments=files)  # fmt: skip


def answer(agent: TeamsAgent, person_id: str, said: list[str] | str, text: str,
           tool_calls: list[dict] | None = None, case_id: str | None = None) -> None:  # fmt: skip
    """Record the Agent's answer to this exact turn (simulated), keyed as replay finds it."""
    ws = agent.workspace("DEMO01")
    person = ws.people.by_id[person_id]
    ctx = AgentContext(person=person["id"], name=person["name"], role=person["role"],
                       site=person.get("site"), case_id=case_id)  # fmt: skip
    said = [said] if isinstance(said, str) else said
    msgs = [ChatMessage(role="user" if i % 2 == 0 else "assistant", text=t)
            for i, t in enumerate(said)]  # fmt: skip
    gw = agent.gateways["DEMO01"]
    tools = agent_toolbox(ws, person).definitions()
    h = conversation_hash(TEAMS_AGENT, gw.cfg.model, ctx, msgs, tools)
    path = gw.replay_dir / "teams_agent" / f"{h}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"simulated": True, "text": text, "tool_calls": tool_calls or []}))


def log_of(ws: Workspace) -> list[dict]:
    return TeamsConversationLog(ws.paths).log.records()


def test_nobody_is_chosen_until_act_as_names_one(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    out = agent.handle(say("What are my tasks?"))
    assert out is not None and out.text == NO_PERSON and out.url is None
    switched = agent.handle(say("act as Site user 101"))
    assert switched is not None
    assert "**Site user 101 (Larkfield General Hospital)**" in switched.text
    assert "study **DEMO01**" in switched.text
    assert switched.url == "http://app.test/documents?role=site&user=site101.coord"
    entries = log_of(ws)
    assert [(e["kind"], e["outcome"], e["acting_as"]) for e in entries] == [
        ("turn", "refused", None),
        ("switch", "posted", "site101.coord"),
    ]
    assert "What are my tasks?" not in json.dumps(entries)  # what people type is not kept


def test_a_chosen_person_is_answered_as_that_person_once_per_message(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    agent.handle(say("act as Site user 101"))
    answer(agent, "site101.coord", "What are my tasks?", "You have **2 tasks**.",
           [{"tool": "my_tasks", "input": {}}])  # fmt: skip
    msg = say("What are my tasks?", activity="dup-1")
    out = agent.handle(msg)
    assert out is not None and out.text == "You have **2 tasks**."
    assert out.footer.startswith("Simulated AI") and out.footer.endswith("Synthetic data only.")
    assert agent.handle(msg) is None  # Teams delivered it again: answered once
    turn = log_of(ws)[-1]
    assert (turn["acting_as"], turn["source"], turn["outcome"]) == ("site101.coord", "ai",
                                                                      "posted")  # fmt: skip
    assert turn["tools"] == [{"tool": "my_tasks", "error": False}] and turn["simulated"]


def test_the_thread_goes_on_with_what_was_said_and_keeps_its_case(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    agent.handle(say("act as Site user 101"))
    answer(agent, "site101.coord", "Where is DEMO01-0001?", "It waits for your documents.",
           case_id="DEMO01-0001")  # fmt: skip
    answer(agent, "site101.coord", ["Where is DEMO01-0001?", "It waits for your documents.",
                                    "Which ones?"], "A discharge summary and an ECG.",
           case_id="DEMO01-0001")  # fmt: skip
    first = agent.handle(say("Where is DEMO01-0001?", thread=f"{CHAT};messageid=1"))
    second = agent.handle(say("Which ones?", thread=f"{CHAT};messageid=1"))
    assert first is not None and second is not None
    assert second.text == "A discharge summary and an ECG."
    assert "case=DEMO01-0001" in (second.url or "")
    assert log_of(ws)[-1]["case_id"] == "DEMO01-0001"


def test_another_sites_case_is_not_taken_as_this_threads_case(ws, tmp_path):
    agent = teams_agent(ws, tmp_path, mode="off")
    agent.handle(say("act as Site user 101"))
    agent.handle(say("Where is DEMO01-0002?"))  # site 102's case
    assert log_of(ws)[-1]["case_id"] is None


def test_without_the_ai_the_tasks_come_from_code(ws, tmp_path):
    agent = teams_agent(ws, tmp_path, mode="off")
    agent.handle(say("act as Site user 101"))
    out = agent.handle(say("What are my tasks?"))
    assert out is not None and out.text.startswith(NO_AI)
    assert "- DEMO01-0001: " in out.text and "DEMO01-0002" not in out.text
    assert log_of(ws)[-1]["source"] == "code"


def test_a_reply_with_identifiers_is_held_and_logged_without_them(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    agent.handle(say("act as Site user 101"))
    answer(agent, "site101.coord", "Who is the patient in 0001?",
           "The discharge summary is about Philip Roberts, born 24/07/1955.",
           [{"tool": "redaction_results", "input": {"case": "0001"}}])  # fmt: skip
    out = agent.handle(say("Who is the patient in 0001?"))
    assert out is not None and out.held and out.text == HOLD_TEXT
    assert out.url is not None  # the answer is in the app
    entry = log_of(ws)[-1]
    assert entry["outcome"] == "held" and "reply" not in entry
    assert "Roberts" not in json.dumps(log_of(ws))


def test_files_are_not_taken_in_teams(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    agent.handle(say("act as Site user 101"))
    out = agent.handle(say("", files=2))
    assert out is not None and out.text == NO_FILES
    assert log_of(ws)[-1]["attachments"] == 2


def test_a_teams_user_id_in_users_yaml_needs_no_act_as(ws, tmp_path):
    agent = teams_agent(ws, tmp_path, mode="off")
    person = agent.workspace("DEMO01").people.by_id["ss.anna"]
    person["teams_user_id"] = ME  # as users.yaml would give it (real use)
    out = agent.handle(say("What are my tasks?", conversation="a:other-chat"))
    assert out is not None and log_of(ws)[-1]["acting_as"] == "ss.anna"


def test_act_as_refuses_an_unknown_study_or_an_unclear_name(ws, tmp_path):
    agent = teams_agent(ws, tmp_path)
    nostudy = agent.handle(say("act as Data Manager in NOPE99"))
    assert nostudy is not None and "There is no study NOPE99" in nostudy.text
    unclear = agent.handle(say("act as site"))
    assert unclear is not None and "matches" in unclear.text
    assert not agent.acting()


def test_each_chat_or_channel_keeps_its_own_person(ws, tmp_path):
    """The demo's role channels: each is set once, whoever writes there."""
    agent = teams_agent(ws, tmp_path, mode="off")
    agent.handle(say("act as Site user 101", conversation="19:site101@thread.tacv2"))
    agent.handle(say("act as Safety Specialist", conversation="19:safety@thread.tacv2"))
    agent.handle(say("What are my tasks?", conversation="19:safety@thread.tacv2"))
    assert log_of(ws)[-1]["acting_as"] == "ss.anna"
    fresh = TeamsAgent(ws.paths, default_study="DEMO01")  # after a restart: still chosen
    assert fresh.acting()["19:site101@thread.tacv2"]["person"] == "site101.coord"


def test_the_teams_logs_are_verified_like_every_other_log(ws, tmp_path):
    agent = teams_agent(ws, tmp_path, mode="off")
    agent.handle(say("act as Data Manager"))
    agent.handle(say("What is waiting?"))
    reports = {r.log.name: r for r in verify_all(ws.paths) if "teams" in str(r.log)}
    assert reports["conversations.jsonl"].ok
    path = ws.paths.root / "teams" / "conversations.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join([lines[0].replace("posted", "held"), *lines[1:]]) + "\n")
    assert not next(r for r in verify_all(ws.paths) if r.log == path).ok


def test_a_step_done_from_teams_is_logged_in_the_teams_log_only(data, tmp_path):
    w = Workspace(data)  # 01_initial.csv waits in the import queue
    agent = teams_agent(w, tmp_path)
    agent.handle(say("act as Data Manager"))
    answer(agent, "dm.dana", "Import the waiting files", "Imported 1 file: 3 new cases.",
           [{"tool": "import_waiting_files", "input": {}}])  # fmt: skip
    agent.handle(say("Import the waiting files"))
    created = [e for c in w.store.list_cases() for e in w.store.events(c)
               if e["type"] == "case.created"]  # fmt: skip
    assert len(created) == 3 and {e["actor"] for e in created} == {"dm.dana"}
    (done,) = TeamsActionsLog(w.paths).log.records()
    assert (done["teams_user"], done["acting_as"], done["action"]) == (ME, "dm.dana",
                                                                        "agent:import")  # fmt: skip


def test_act_as_keeps_the_chats_teams_address_so_notices_reach_it(ws, tmp_path):
    """P-73: the runner posts a person's notices to the chats bound to them; a chat bound
    to someone else since gets theirs instead."""
    agent = teams_agent(ws, tmp_path)
    url = "https://smba.trafficmanager.net/in/tenant-1/"
    agent.handle(Incoming(activity_id="a1", teams_user=ME, conversation=CHAT, thread=CHAT,
                          text="act as Site user 101", service_url=url))  # fmt: skip
    chats = Chats(ws.paths.root)
    assert chats.of("site101.coord", "DEMO01") == [Chat(CHAT, url)]
    assert chats.of("site101.coord", "CARD02") == []  # another study's notices: not here
    agent.handle(Incoming(activity_id="a2", teams_user=ME, conversation=CHAT, thread=CHAT,
                          text="act as safety", service_url=url))  # fmt: skip
    assert chats.of("site101.coord", "DEMO01") == []
    assert chats.of("ss.anna", "DEMO01") == [Chat(CHAT, url)]
    agent.handle(say("act as data manager"))  # an address Teams did not give: none kept
    assert chats.of("dm.dana", "DEMO01") == [] and agent.acting()[CHAT]["person"] == "dm.dana"


# -- the SDK side ----------------------------------------------------------------------------------


def test_a_channel_message_is_read_with_its_thread_and_without_the_mention():
    from microsoft_teams.api import MessageActivity

    activity = MessageActivity.model_validate({
        "type": "message", "id": "1700000000123",
        "text": "<at>Adjudication</at> What are my tasks?",
        "from": {"id": "29:1abc", "aadObjectId": ME, "name": "Presenter"},
        "recipient": {"id": "28:bot", "name": "Adjudication"},
        "conversation": {"id": "19:site101@thread.tacv2;messageid=1700000000001",
                         "conversationType": "channel"},
        "entities": [{"type": "mention", "text": "<at>Adjudication</at>",
                      "mentioned": {"id": "28:bot", "name": "Adjudication"}}],
        "attachments": [{"contentType": "text/html", "content": "<p>x</p>"},
                        {"contentType": "application/vnd.microsoft.teams.file.download.info",
                         "name": "letter.pdf"}],
        "channelId": "msteams", "serviceUrl": "https://smba.trafficmanager.net/emea/",
    })  # fmt: skip
    msg = incoming(activity.strip_mentions_text())
    assert msg.text == "What are my tasks?" and msg.teams_user == ME
    assert msg.conversation == "19:site101@thread.tacv2"
    assert msg.thread == "19:site101@thread.tacv2;messageid=1700000000001"
    assert msg.attachments == 1  # the file; the message's own html copy is not one
    assert msg.service_url == "https://smba.trafficmanager.net/emea/"  # for notices (P-73)


def test_the_reply_card_has_the_text_the_app_link_and_the_footer(ws, tmp_path):
    from adjud.teams_app.agent import Outgoing

    body = card(Outgoing("You have **2 tasks**.", "http://app.test/documents",
                         "Simulated AI · Synthetic data only.")).model_dump(
        by_alias=True, exclude_none=True)  # fmt: skip
    assert [b["text"] for b in body["body"]] == ["You have **2 tasks**.",
                                                 "Simulated AI · Synthetic data only."]  # fmt: skip
    assert body["actions"] == [{"type": "Action.OpenUrl", "title": "Open in the app",
                                "url": "http://app.test/documents"}]  # fmt: skip
    assert "actions" not in card(Outgoing(NO_PERSON, None, "x")).model_dump(exclude_none=True)


def test_the_app_builds_both_ways_without_reaching_teams(ws, tmp_path, monkeypatch):
    """Socket Mode and the HTTP endpoint: the SDK app is made, its handlers registered;
    nothing connects until start()."""
    from adjud.teams_app.app import _sdk, build_app

    for name in ("CLIENT_ID", "CLIENT_SECRET", "TENANT_ID"):
        monkeypatch.setenv(name, f"test-{name.lower()}")
    before = dict(os.environ)
    for socket in (True, False):
        app = build_app(teams_agent(ws, tmp_path), socket_mode=socket)
        assert isinstance(app, _sdk()[0].App)
    assert dict(os.environ) == before  # the SDK's own .env loading is undone
