"""The study's AI governance (P-69): switched off, a limit of 0, or a monthly limit reached,
and no AI call is made in any mode; the step takes its manual path and the block is
logged. A fake client that has no answers stands in for the API: any call would fail."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from adjud.ai.gateway import AgentContext, ChatMessage, Gateway
from adjud.integrity import rebuild_all, verify_all
from adjud.study_config import AiGovernance, ConfigStore
from tests.test_ai import ANSWER, CONFIG, FakeClient, case, gateway, reply, run, text  # noqa: F401
from tests.test_ai_conversation import SITE, Tasks, agent_cfg

ASK = [ChatMessage(role="user", text="What are my tasks?")]
OTHER = AgentContext(person="site102.coord", name="Site user 102", role="site", site="102")


def governed(store, tmp_path, client, **limits) -> Gateway:
    gw = gateway(store, tmp_path, client=client)
    gw.governance = AiGovernance(**{"enabled": True, **limits})
    return gw


def ledger(store) -> list[dict]:
    return Gateway(store, agent_cfg(), store.paths.root).ledger.records()


def blocked_events(store, cid) -> list[dict]:
    return [e for e in store.events(cid) if e["type"] == "ai.blocked"]


@pytest.mark.parametrize(("limits", "why"), [
    ({"enabled": False}, "AI is switched off for this study"),
    ({"study_calls_per_month": 0}, "AI is off: the study's limit of calls a month is 0"),
    ({"user_tokens_per_month": 0}, "AI is off: your limit of tokens a month is 0"),
])  # fmt: skip
def test_off_or_a_limit_of_0_makes_no_call_and_logs_the_block(case, tmp_path, limits, why):  # noqa: F811
    store, cid = case
    client = FakeClient()  # no answers: a call would raise
    gw = governed(store, tmp_path, client, **limits)
    if "user_tokens_per_month" in limits:  # a person's limit: the Slack Agent
        r = gw.converse(SITE, ASK, Tasks().toolbox())
        assert (r.status, r.note) == ("unavailable", why)
        assert ledger(store)[-1]["user"] == "site101.coord"
    else:
        r = run(gw, store, cid)
        assert (r.status, r.mode) == ("unavailable", "off")
        assert r.note == f"{why}; continuing without AI"
        [event] = blocked_events(store, cid)
        assert event["data"] == {"function": "document_type", "reason": why}
    assert client.requests == []
    line = ledger(store)[-1]
    assert (line["mode"], line["blocked"], line["study"], line["cost_usd"]) == (
        "blocked", why, "DEMO01", 0.0)  # fmt: skip
    assert all(rep.ok for rep in verify_all(store.paths))
    assert not any(r.changed for r in rebuild_all(store.paths, write=False))


def test_the_studys_call_limit_stops_calls_until_next_month(case, tmp_path, clock):  # noqa: F811
    store, cid = case
    client = FakeClient(reply(text(json.dumps(ANSWER))))
    gw = governed(store, tmp_path, client, study_calls_per_month=1)
    assert run(gw, store, cid).ok  # the first call of the month
    r = run(gw, store, cid)
    assert r.status == "unavailable" and len(client.requests) == 1
    assert r.note.startswith("The study's AI limit of 1 calls a month is reached")
    run(gw, store, cid)  # blocked attempts don't count toward the limit
    assert [x["mode"] for x in ledger(store)] == ["live", "blocked", "blocked"]

    clock.now += timedelta(days=30)  # December: a new month
    client.responses.append(reply(text(json.dumps(ANSWER))))
    assert run(gw, store, cid).ok and len(client.requests) == 2


def test_the_studys_token_limit_counts_the_tokens_used(case, tmp_path):  # noqa: F811
    store, cid = case
    client = FakeClient(reply(text(json.dumps(ANSWER)), tokens=(1000, 200)))
    gw = governed(store, tmp_path, client, study_tokens_per_month=1500)
    assert run(gw, store, cid).ok  # 1200 tokens: under the limit before the call
    client.responses.append(reply(text(json.dumps(ANSWER)), tokens=(1000, 200)))
    assert run(gw, store, cid).ok  # 1200 < 1500 still
    r = run(gw, store, cid)  # 2400 now
    assert r.status == "unavailable" and "limit of 1500 tokens" in r.note
    assert len(client.requests) == 2


def test_a_persons_limit_stops_only_that_person(store, tmp_path):
    client = FakeClient(reply(text("You have no tasks.")), reply(text("You have no tasks.")))
    gw = Gateway(store, agent_cfg(), tmp_path / "replays", client=client, env={})
    gw.governance = AiGovernance(enabled=True, user_calls_per_month=1)
    assert gw.converse(SITE, ASK, Tasks().toolbox()).ok
    r = gw.converse(SITE, ASK, Tasks().toolbox())
    assert (r.status, r.note) == ("unavailable", "Your AI limit of 1 calls a month is reached")
    assert gw.converse(OTHER, ASK, Tasks().toolbox()).ok  # someone else still may
    users = [(x["user"], x["mode"]) for x in ledger(store)]
    assert users == [("site101.coord", "live"), ("site101.coord", "blocked"),
                     ("site102.coord", "live")]  # fmt: skip


def test_the_published_switch_wins_over_the_environments_mode(case, monkeypatch):  # noqa: F811
    store, cid = case
    monkeypatch.setenv("ADJUD_AI_MODE", "live")
    client = FakeClient()
    env = {"ANTHROPIC_API_KEY": "test-key-not-real"}
    gw = Gateway.for_study(store, CONFIG, "DEMO01", client=client, env=env)
    assert gw.blocked() is None and gw.cfg.mode == "live"  # nothing published: as before

    # published while the gateway is in use (a running runner or web app): applies at once
    configs = ConfigStore(store.paths, "DEMO01")
    configs.save_section("dbp.omar", "ai", {"enabled": False, "study_calls_per_month": 10})
    configs.publish("dbp.omar", "AI is not in this study's contract", [], approver="admin.lena")
    r = run(gw, store, cid)
    assert r.status == "unavailable" and "switched off" in r.note and client.requests == []
