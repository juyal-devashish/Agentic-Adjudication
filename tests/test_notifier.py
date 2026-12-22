"""The Notifier and its Channel adapters (plan P-63): console, e-mail over SMTP, Graph or a
Power Automate flow, and Teams through the Agent's bot to each person's chats (P-73) or a
Workflows webhook. Every adapter runs against a
fake (httpx.MockTransport, a fake SMTP client): tests never call the network.

Checked for each: what the message says (case ID, task, link; no clinical content), who
gets it (the narrative link only to the Safety Specialist), and that a failure is a
recorded Delivery Attempt, never dropped and never carrying a URL or secret."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from adjud.console_channel import ConsoleChannel
from adjud.delivery import MAX_ATTEMPTS, Deliverer, DeliveryLog
from adjud.mailer import EmailChannel, SmtpSettings, SmtpTransport
from adjud.message import compose, link_for
from adjud.microsoft import (
    BOT_SCOPE,
    FLOW_SCOPE,
    GRAPH_SCOPE,
    EntraApp,
    FlowMailTransport,
    GraphMailTransport,
    TeamsBotChannel,
    TeamsSettings,
    TeamsWebhookChannel,
    TokenSource,
    http_client,
)
from adjud.notifier import Notifier, chosen
from adjud.notify import Outbox
from adjud.teams_app.chats import Chat
from tests.test_mailer import CONFIG, FakeSmtp, pipe  # noqa: F401  (fixture)

BASE = "https://adjudication.test"
HOOK = "https://flow.test/workflows/abc/triggers/manual/run?sig=SECRET-SIG"
FLOW = "https://flow.test/workflows/mail/run?sig=MAIL-SIG"
APP = EntraApp("tenant-1", "client-1", "CLIENT-SECRET")
SS = {"id": "ss.anna", "name": "Safety Specialist", "role": "safety_specialist",
      "email": "ss@example.org"}  # fmt: skip
SITE = {"id": "site101.coord", "name": "Site user 101", "role": "site",
        "email": "site@example.org", "site": "101"}  # fmt: skip


class FakeMicrosoft:
    """Records every request; answers with `status` (or raises `error`) per URL prefix."""

    def __init__(self, status: int = 202, error: Exception | None = None, body=None,
                 token: dict | None = None):  # fmt: skip
        self.requests: list[httpx.Request] = []
        self.status, self.error, self.body = status, error, body
        self.token = {"access_token": "TOKEN-1", "expires_in": 3600} if token is None else token

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if "login.microsoftonline.com" in str(request.url):
            return httpx.Response(200, json=self.token)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status, json=self.body)

    def client(self) -> httpx.Client:
        return http_client(httpx.MockTransport(self))

    def posts(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if "login." not in str(r.url)]

    def tokens(self) -> list[httpx.Request]:
        return [r for r in self.requests if "login." in str(r.url)]


def deliver(pipe, channel, actor="system:test") -> dict[str, int]:  # noqa: F811
    return Deliverer(pipe.store, CONFIG, channel, actor, clock=pipe.clock).deliver_pending()


def clinical(pipe, case="DEMO01-0001") -> list[str]:  # noqa: F811
    snap = pipe.store.get_json(case, "source/ae_snapshot_v1.json")
    return [snap["ae_term"], snap["onset_date"], snap["subject_id"]]


def recorded(pipe) -> str:  # noqa: F811
    """Everything a Delivery Attempt leaves behind: the delivery log and case events."""
    log = DeliveryLog(pipe.store).path.read_text()
    events = json.dumps([pipe.store.events(c) for c in ("DEMO01-0001", "DEMO01-0002")])
    return log + events


def teams(fake: FakeMicrosoft, **kw) -> TeamsWebhookChannel:
    return TeamsWebhookChannel(TeamsSettings(HOOK, BASE), CONFIG, fake.client(), **kw)


# --- the message --------------------------------------------------------------------------


def test_a_narrative_link_goes_to_the_safety_specialist_only():
    note = {"link": "/qc?role=safety_specialist&case=DEMO01-0001"}
    assert link_for(note, SS, BASE) == f"{BASE}/qc?role=safety_specialist&case=DEMO01-0001"
    assert link_for(note, SITE, BASE) == BASE  # anyone else: the app, to sign in
    assert link_for(note, {"id": "mailbox:pharmacovigilance"}, BASE) == BASE
    other = {"link": "/documents?role=site&case=DEMO01-0001"}
    assert link_for(other, SITE, BASE) == f"{BASE}/documents?role=site&case=DEMO01-0001"
    assert link_for({"link": None}, SITE, BASE + "/") == BASE


def test_the_message_names_the_case_and_task_only(tmp_path):
    out = Outbox(_paths(tmp_path), "DEMO01")
    note = out.queue("DEMO01-0007", "role:safety_specialist", "qc_review_needed", page="qc")
    m = compose(note, SS, BASE, "Tech Observer")
    assert m.subject == "[DEMO01] A quality check needs your review: case DEMO01-0007"
    assert m.summary == "Case DEMO01-0007: a quality check needs your review."
    assert m.link.startswith(f"{BASE}/qc?") and m.link_label == "Open the case"
    text = m.text()
    assert text.startswith("Dear Safety Specialist,") and "no patient or clinical" in text
    assert "Tech Observer Clinical Adjudication" in text


# --- console ------------------------------------------------------------------------------


def test_the_console_writes_each_notice_and_records_it_sent(pipe):  # noqa: F811
    channel = ConsoleChannel(pipe.store.paths.outbox, CONFIG, BASE, pipe.clock)
    assert deliver(pipe, channel) == {"sent": 11, "failed": 0}
    assert deliver(pipe, channel) == {"sent": 0, "failed": 0}  # once only
    text = channel.path.read_text()
    assert text.count("Subject: [DEMO01] Documents requested") == 11
    assert f"Open the case: {BASE}/documents?role=site&case=DEMO01-0001" in text
    for word in clinical(pipe):
        assert word not in text
    sent = [e for e in pipe.store.events("DEMO01-0001") if e["type"] == "notification.sent"]
    assert [e["data"]["channel"] for e in sent] == ["console"]


# --- Teams --------------------------------------------------------------------------------


def test_teams_posts_one_card_per_person_without_clinical_content(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    assert deliver(pipe, teams(fake)) == {"sent": 11, "failed": 0}
    first = fake.posts()[0]
    assert first["type"] == "message" and first["recipient"]["email"].startswith("site101.")
    att = first["attachments"][0]
    assert att["contentType"] == "application/vnd.microsoft.card.adaptive"
    card = att["content"]
    assert card["type"] == "AdaptiveCard" and card["version"] == "1.4"
    assert card["actions"][0]["url"] == f"{BASE}/documents?role=site&case=DEMO01-0001"
    words = json.dumps(fake.posts())
    assert "DEMO01-0001" in words
    for word in clinical(pipe):
        assert word not in words
    assert fake.tokens() == []  # an "Anyone" flow: the URL is the only secret


def test_teams_sends_the_narrative_link_to_the_safety_specialist_only(pipe):  # noqa: F811
    out = Outbox(pipe.store.paths, "DEMO01", clock=pipe.clock)
    out.queue("DEMO01-0001", "role:safety_specialist", "qc_review_needed", page="qc")
    out.queue("DEMO01-0001", "role:data_manager", "qc_review_needed", page="qc")  # not in code
    fake = FakeMicrosoft()
    deliver(pipe, teams(fake))
    urls = {p["recipient"]["role"]: p["attachments"][0]["content"]["actions"][0]["url"]
            for p in fake.posts() if "quality check" in json.dumps(p)}  # fmt: skip
    assert urls["safety_specialist"].startswith(f"{BASE}/qc?")
    assert urls["data_manager"] == BASE


def test_a_teams_failure_is_recorded_and_retried_at_most_three_times(pipe):  # noqa: F811
    fake = FakeMicrosoft(status=404)
    for _ in range(MAX_ATTEMPTS + 2):
        deliver(pipe, teams(fake))
    failed = [e for e in pipe.store.events("DEMO01-0001") if e["type"] == "notification.failed"]
    assert len(failed) == MAX_ATTEMPTS
    assert failed[0]["data"]["error"] == "Teams HTTP 404"
    assert failed[0]["data"]["users"] == ["site101.coord"]
    assert "SECRET-SIG" not in recorded(pipe) and "flow.test" not in recorded(pipe)


def test_teams_down_fails_the_rest_of_the_tick_once_each(pipe):  # noqa: F811
    fake = FakeMicrosoft(error=httpx.ConnectTimeout("slow"))
    assert deliver(pipe, teams(fake)) == {"sent": 0, "failed": 11}
    assert len(fake.requests) == 1  # one try, not eleven
    lines = DeliveryLog(pipe.store).lines()
    assert {d["error"] for d in lines} == {"Teams timeout"}
    throttled = FakeMicrosoft(status=429)
    assert deliver(pipe, teams(throttled))["failed"] == 11 and len(throttled.requests) == 1


def test_a_flow_for_the_tenant_only_gets_an_entra_token(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    http = fake.client()
    channel = teams(fake, token=TokenSource(APP, FLOW_SCOPE, http))
    deliver(pipe, channel)
    assert len(fake.tokens()) == 1  # fetched once, reused for all eleven
    form = dict(httpx.QueryParams(fake.tokens()[0].content.decode()))
    assert form["scope"] == FLOW_SCOPE and form["grant_type"] == "client_credentials"
    posts = [r for r in fake.requests if "login." not in str(r.url)]
    assert all(r.headers["Authorization"] == "Bearer TOKEN-1" for r in posts)
    assert "CLIENT-SECRET" not in recorded(pipe)


def test_a_badly_pasted_url_is_a_recorded_failure_not_a_crash(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    channel = TeamsWebhookChannel(TeamsSettings("http://[::1", BASE), CONFIG, fake.client())
    for _ in range(MAX_ATTEMPTS + 1):
        deliver(pipe, channel)
    errors = {d["error"] for d in DeliveryLog(pipe.store).lines()}
    assert errors == {"Teams error: InvalidURL"}  # three tries, then left alone
    failed = [e for e in pipe.store.events("DEMO01-0001") if e["type"] == "notification.failed"]
    assert len(failed) == MAX_ATTEMPTS and fake.requests == []


def test_a_sign_in_answer_without_a_token_fails_the_tick_once(pipe):  # noqa: F811
    fake = FakeMicrosoft(token={"error": "invalid_client"})
    http = fake.client()
    transport = GraphMailTransport("adjudication@example.org",
                                   TokenSource(APP, GRAPH_SCOPE, http), http)  # fmt: skip
    assert deliver(pipe, EmailChannel(transport, CONFIG, BASE)) == {"sent": 0, "failed": 11}
    assert len(fake.tokens()) == 1 and fake.posts() == []  # one try, then the tick ends
    assert {d["error"] for d in DeliveryLog(pipe.store).lines()} == {
        "sign-in answer without a token"
    }


# --- e-mail -------------------------------------------------------------------------------


def test_graph_sends_from_the_shared_mailbox(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    http = fake.client()
    channel = EmailChannel(
        GraphMailTransport("adjudication@example.org", TokenSource(APP, GRAPH_SCOPE, http), http),
        CONFIG,
        BASE,
    )
    assert deliver(pipe, channel) == {"sent": 11, "failed": 0}
    posts = [r for r in fake.requests if "login." not in str(r.url)]
    assert str(posts[0].url) == (
        "https://graph.microsoft.com/v1.0/users/adjudication@example.org/sendMail"
    )
    mail = fake.posts()[0]["message"]
    assert mail["toRecipients"][0]["emailAddress"]["address"].startswith("site101.")
    assert mail["subject"] == (
        "[DEMO01] Documents requested for an adjudication case: case DEMO01-0001"
    )
    assert f"{BASE}/documents?role=site&case=DEMO01-0001" in mail["body"]["content"]
    for word in clinical(pipe):
        assert word not in json.dumps(fake.posts())
    form = dict(httpx.QueryParams(fake.tokens()[0].content.decode()))
    assert form["scope"] == GRAPH_SCOPE and len(fake.tokens()) == 1


def test_a_graph_refusal_is_recorded_with_its_code_only(pipe):  # noqa: F811
    refusal = {"error": {"code": "ErrorAccessDenied", "message": "Access to OData is disabled."}}
    fake = FakeMicrosoft(status=403, body=refusal)
    http = fake.client()
    transport = GraphMailTransport("adjudication@example.org",
                                   TokenSource(APP, GRAPH_SCOPE, http), http)  # fmt: skip
    deliver(pipe, EmailChannel(transport, CONFIG, BASE))
    lines = DeliveryLog(pipe.store).lines()
    assert {d["error"] for d in lines} == {"Graph HTTP 403 ErrorAccessDenied"}
    assert {d["channel"] for d in lines} == {"email"}
    assert "OData" not in recorded(pipe) and "CLIENT-SECRET" not in recorded(pipe)


def test_a_flow_sends_mail_with_the_same_text_and_a_redirect(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    channel = EmailChannel(FlowMailTransport(FLOW, fake.client()), CONFIG, BASE,
                           redirect_to="tester@example.org")  # fmt: skip
    deliver(pipe, channel)
    body = fake.posts()[0]
    assert body["to"] == "tester@example.org"  # test: everything to one inbox
    assert body["text"].startswith("Dear Site user 101,")  # still named
    assert body["subject"].endswith("case DEMO01-0001")
    assert body["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"


def test_smtp_is_the_same_channel_with_another_transport(pipe):  # noqa: F811
    client = FakeSmtp()
    settings = SmtpSettings(host="h", port=1025, sender="cec@example.org", base_url=BASE)
    channel = EmailChannel(SmtpTransport(settings, lambda s: client), CONFIG, BASE)
    assert deliver(pipe, channel)["sent"] == 11
    assert client.sent[0]["To"] == "Site user 101 <site101.user@larkfield-general.example>"
    assert (
        client.sent[0].get_content()
        == compose(
            json.loads(sorted(pipe.store.paths.outbox.glob("*.json"))[0].read_text()),
            {"id": "site101.coord", "name": "Site user 101", "role": "site"},
            BASE,
            "Tech Observer",
        ).text()
        + "\n"
    )


# --- the Notifier -------------------------------------------------------------------------


def test_config_chooses_the_channels(pipe, monkeypatch):  # noqa: F811
    assert chosen({}) == {"console"}  # nothing set up: the console
    assert chosen({"SMTP_HOST": "mailpit"}) == {"console", "email"}
    assert chosen({"NOTIFY_CHANNELS": "teams,email"}) == {"teams", "email"}

    def built(env: dict[str, str]) -> dict[str, str]:
        n = Notifier(pipe.store.paths, pipe.store, "DEMO01", pipe.clock, env=env)
        return {k: type(d.channel).__name__ for k, d in n.channels.items()}

    assert built({}) == {"console": "ConsoleChannel"}
    # listed but not configured: off, with a warning; never a crash
    assert built({"NOTIFY_CHANNELS": "teams,email", "EMAIL_TRANSPORT": "graph"}) == {}
    env = {"NOTIFY_CHANNELS": "teams,email,console", "TEAMS_WEBHOOK_URL": HOOK,
           "EMAIL_TRANSPORT": "graph", "GRAPH_SENDER": "adjudication@example.org",
           "MS_TENANT_ID": "t", "MS_CLIENT_ID": "c", "MS_CLIENT_SECRET": "s"}  # fmt: skip
    assert built(env) == {"teams": "TeamsWebhookChannel", "email": "EmailChannel",
                          "console": "ConsoleChannel"}  # fmt: skip
    assert built({"NOTIFY_CHANNELS": "email", "EMAIL_TRANSPORT": "flow",
                  "EMAIL_FLOW_URL": FLOW}) == {"email": "EmailChannel"}  # fmt: skip
    bot_env = {"NOTIFY_CHANNELS": "teams", "CLIENT_ID": "b", "CLIENT_SECRET": "s",
               "TENANT_ID": "t"}  # fmt: skip
    assert built(bot_env) == {"teams": "TeamsBotChannel"}  # the bot alone, or with the webhook
    assert built({**bot_env, "TEAMS_WEBHOOK_URL": HOOK}) == {"teams": "TeamsBotChannel"}


def test_one_channel_crashing_never_stops_another(pipe, monkeypatch):  # noqa: F811
    (pipe.store.paths.root / "config").symlink_to(CONFIG)
    n = Notifier(pipe.store.paths, pipe.store, "DEMO01", pipe.clock,
                 env={"NOTIFY_CHANNELS": "console,teams", "TEAMS_WEBHOOK_URL": HOOK})  # fmt: skip
    n.channels["console"].since = None  # this test's notices were queued before it started

    def boom():
        raise RuntimeError("unexpected")

    monkeypatch.setattr(n.channels["teams"], "deliver_pending", boom)
    assert n.deliver_pending() == {"console": {"sent": 11, "failed": 0}}


def _paths(tmp_path: Path):
    from adjud.paths import DataPaths

    return DataPaths(tmp_path)


@pytest.fixture(autouse=True)
def _no_microsoft_settings(monkeypatch):
    names = "TEAMS_WEBHOOK_URL EMAIL_TRANSPORT EMAIL_FLOW_URL GRAPH_SENDER EMAIL_REDIRECT_TO"
    for var in (*names.split(), "MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET"):
        monkeypatch.delenv(var, raising=False)


def test_the_timeline_names_each_channel():
    from adjud.timeline import event_words

    def words(kind: str, channel: str | None, error: str | None = None) -> str:
        data = {"id": "n1", **({"channel": channel} if channel else {})}
        return event_words({"type": kind, "data": {**data, **({"error": error} if error else {})}})

    assert words("notification.sent", "email") == "Notification e-mailed"
    assert words("notification.sent", None) == "Notification e-mailed"  # before Channels
    assert words("notification.sent", "console") == "Notification written to the notice log"
    assert words("notification.sent", "teams") == "Notification posted to Teams"
    assert words("notification.failed", "teams", "Teams HTTP 404") == (
        "Teams message failed: Teams HTTP 404"
    )
    # history: notices sent through Slack before it was removed (P-73)
    assert words("notification.failed", "slack", "timeout") == "Slack message failed: timeout"


# --- Teams through the Agent's bot, to each person's chats (P-73) --------------------------

SMBA = "https://smba.trafficmanager.net/in/tenant-1/"
BOT = EntraApp("tenant-1", "bot-1", "BOT-SECRET")
SITE_CHAT = Chat("a:1site-chat", SMBA)


def bot(fake: FakeMicrosoft, chats: dict[str, list[Chat]],
        webhook: TeamsWebhookChannel | None = None) -> TeamsBotChannel:  # fmt: skip
    http = fake.client()
    return TeamsBotChannel(CONFIG, BASE, TokenSource(BOT, BOT_SCOPE, http),
                           lambda person: chats.get(person, []), webhook, http)  # fmt: skip


def test_the_bot_posts_a_persons_card_to_their_chats_and_the_rest_to_the_webhook(pipe):  # noqa: F811
    fake, hook = FakeMicrosoft(status=201, body={"id": "1"}), FakeMicrosoft()
    counts = deliver(pipe, bot(fake, {"site101.coord": [SITE_CHAT]}, teams(hook)))
    assert counts["failed"] == 0 and counts["sent"] == len(DeliveryLog(pipe.store).notes())
    posted = [r for r in fake.requests if "login." not in str(r.url)]
    assert posted and {str(r.url) for r in posted} == {
        SMBA + "v3/conversations/a%3A1site-chat/activities"}  # fmt: skip
    assert all(r.headers["Authorization"] == "Bearer TOKEN-1" for r in posted)
    (sign_in,) = fake.tokens()
    assert b"api.botframework.com" in sign_in.content and "tenant-1" in str(sign_in.url)
    cards = [p["attachments"][0]["content"] for p in fake.posts()]
    assert all(c["body"][1]["text"] == "For: Site user 101" for c in cards)
    assert all("/documents?" in c["actions"][0]["url"] for c in cards)
    said = json.dumps(fake.posts() + hook.posts())
    assert not any(v in said for v in clinical(pipe))  # case ID, task and link only
    assert hook.posts()  # site 102's notices: no chat, so the webhook
    assert all(p["recipient"]["name"] != "Site user 101" for p in hook.posts())
    assert "BOT-SECRET" not in recorded(pipe) and "TOKEN-1" not in recorded(pipe)


def test_without_a_chat_or_a_webhook_a_notice_fails_and_is_recorded(pipe):  # noqa: F811
    fake = FakeMicrosoft()
    counts = deliver(pipe, bot(fake, {}))
    assert counts["sent"] == 0 and counts["failed"] == len(DeliveryLog(pipe.store).notes())
    errors = {d["error"] for d in DeliveryLog(pipe.store).lines()}
    assert errors == {"no Teams chat for this notice's people, and no webhook"}
    assert fake.requests == []  # no sign-in either


def test_the_bots_token_goes_only_to_the_bot_framework(pipe):  # noqa: F811
    """A chat's address comes from Teams; one that is not the Bot Framework's is never
    sent the token: that person's notices go to the webhook instead."""
    fake, hook = FakeMicrosoft(status=201), FakeMicrosoft()
    elsewhere = [Chat("a:1site-chat", "https://smba.trafficmanager.net.evil.test/"),
                 Chat("a:1site-chat", "http://smba.trafficmanager.net/teams/")]  # fmt: skip
    counts = deliver(pipe, bot(fake, {"site101.coord": elsewhere}, teams(hook)))
    assert counts["failed"] == 0 and fake.requests == []
    assert any(p["recipient"]["name"] == "Site user 101" for p in hook.posts())


def test_a_bot_post_that_fails_is_a_recorded_failure_without_its_url(pipe):  # noqa: F811
    fake = FakeMicrosoft(status=403)
    deliver(pipe, bot(fake, {"site101.coord": [SITE_CHAT], "site102.coord": [SITE_CHAT]}))
    errors = {d["error"] for d in DeliveryLog(pipe.store).lines()}
    assert "Teams bot HTTP 403" in errors
    assert "smba" not in recorded(pipe) and "1site-chat" not in recorded(pipe)


def test_a_chat_that_refuses_the_card_falls_back_to_the_webhook(pipe):  # noqa: F811
    """A stale binding (the app removed from that chat) never costs the person their
    notice: the webhook takes it, and the others still get theirs."""
    hook = FakeMicrosoft()
    fake = FakeMicrosoft(status=403)
    counts = deliver(pipe, bot(fake, {"site101.coord": [SITE_CHAT]}, teams(hook)))
    assert counts["failed"] == 0 and counts["sent"] == len(DeliveryLog(pipe.store).notes())
    assert any(p["recipient"]["name"] == "Site user 101" for p in hook.posts())
    assert any(p["recipient"]["name"] != "Site user 101" for p in hook.posts())
