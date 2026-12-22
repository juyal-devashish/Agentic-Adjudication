"""The Notifier: every queued Notification delivered through the Channels chosen by
config (plan P-63). One interface, one adapter per Channel:

    console  the notice as text in the runner log and outbox/console.log (local, tests)
    email    EMAIL_TRANSPORT=smtp (default) | graph | flow (adjud.mailer, adjud.microsoft)
    teams    each person's chats with the Agent's bot, else a Workflows webhook (adjud.microsoft)

`NOTIFY_CHANNELS` (environment) lists them, e.g. `teams,email`. Unset: `console`, plus
e-mail when SMTP_HOST is set (as before P-63). A Channel listed but not configured is off,
with a warning. Each Channel is delivered on its own: one that fails or crashes never
holds up another, a case, or the runner; every try is a recorded Delivery Attempt
(adjud.delivery). The outbox is always written and stays the record of every notice.

Settings, from the environment only (names in .env.example; values never in git):
APP_BASE_URL; SMTP_*; EMAIL_TRANSPORT, EMAIL_REDIRECT_TO, GRAPH_SENDER, EMAIL_FLOW_URL,
EMAIL_FLOW_AUTH; TEAMS_WEBHOOK_URL, TEAMS_WEBHOOK_AUTH; MS_TENANT_ID, MS_CLIENT_ID,
MS_CLIENT_SECRET; CLIENT_ID, CLIENT_SECRET, TENANT_ID (the Agent's bot, P-71, P-73).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from adjud.console_channel import CONSOLE, ConsoleChannel
from adjud.delivery import EMAIL, Channel, Deliverer, DeliveryLog, channels_from_env
from adjud.events import Clock, format_time, utc_now
from adjud.mailer import (
    ACTOR as MAIL_ACTOR,
)
from adjud.mailer import (
    EmailChannel,
    MailTransport,
    SmtpSettings,
    SmtpTransport,
    base_url_from_env,
    redirect_from_env,
)
from adjud.microsoft import (
    BOT_SCOPE,
    FLOW_SCOPE,
    GRAPH_SCOPE,
    TEAMS,
    EntraApp,
    FlowMailTransport,
    GraphMailTransport,
    TeamsBotChannel,
    TeamsSettings,
    TeamsWebhookChannel,
    TokenSource,
    http_client,
)
from adjud.paths import DataPaths
from adjud.store import FileCaseStore

log = logging.getLogger("adjud.notifier")
ACTORS = {CONSOLE: "system:console", EMAIL: MAIL_ACTOR, TEAMS: "system:teams"}
TRANSPORTS = ("smtp", "graph", "flow")


def since(delivery: DeliveryLog, channel: str, clock: Clock) -> str:
    """When `channel` was switched on: the first Notification it tried, if any (so a
    runner restart does not skip what was queued meanwhile); otherwise now. A Channel
    switched on later posts no backlog (P-54)."""
    notes = {n["id"]: n["created_at"] for n in delivery.notes()}
    tried = [notes[i] for i in delivery.attempts(channel) if i in notes]
    return min(tried) if tried else format_time(clock())


def chosen(env: Mapping[str, str]) -> set[str]:
    """The Channels to deliver through: NOTIFY_CHANNELS, or the default when unset."""
    names = channels_from_env(env)
    if names is None:
        return {CONSOLE} | ({EMAIL} if env.get("SMTP_HOST", "").strip() else set())
    return names


def mail_transport(env: Mapping[str, str]) -> MailTransport | None:
    """The e-mail transport EMAIL_TRANSPORT names, or None (with a warning) when its
    settings are missing."""
    kind = (env.get("EMAIL_TRANSPORT") or "smtp").strip().lower()
    if kind not in TRANSPORTS:
        log.warning("EMAIL_TRANSPORT %r is not smtp, graph or flow: e-mail off", kind)
        return None
    if kind == "smtp":
        smtp = SmtpSettings.from_env(env)
        if smtp is None:
            log.warning("e-mail over SMTP, but SMTP_HOST is not set: e-mail off")
            return None
        return SmtpTransport(smtp)
    app = EntraApp.from_env(env)
    if kind == "graph":
        sender = env.get("GRAPH_SENDER", "").strip()
        if app is None or not sender:
            log.warning("e-mail over Graph needs MS_TENANT_ID, MS_CLIENT_ID, MS_CLIENT_SECRET "
                        "and GRAPH_SENDER: e-mail off")  # fmt: skip
            return None
        http = http_client()
        return GraphMailTransport(sender, TokenSource(app, GRAPH_SCOPE, http), http)
    url = env.get("EMAIL_FLOW_URL", "").strip()
    if not url:
        log.warning("e-mail through a flow, but EMAIL_FLOW_URL is not set: e-mail off")
        return None
    http = http_client()
    return FlowMailTransport(url, http, _flow_token(env, "EMAIL_FLOW_AUTH", app, http))


def _flow_token(
    env: Mapping[str, str], key: str, app: EntraApp | None, http: object
) -> TokenSource | None:
    if env.get(key, "").strip().lower() != "entra":
        return None
    if app is None:
        log.warning("%s=entra needs MS_TENANT_ID, MS_CLIENT_ID and MS_CLIENT_SECRET", key)
        return None
    return TokenSource(app, FLOW_SCOPE, http)  # type: ignore[arg-type]


@dataclass
class Notifier:
    paths: DataPaths
    store: FileCaseStore
    study: str
    clock: Clock = field(default=utc_now)
    env: Mapping[str, str] | None = None
    channels: dict[str, Deliverer] = field(default_factory=dict)

    def __post_init__(self) -> None:
        env = os.environ if self.env is None else self.env
        base = base_url_from_env(env)
        config = self.paths.config
        log_ = DeliveryLog(self.store, self.clock)
        for name in sorted(chosen(env)):
            channel = self._channel(name, env, base, config)
            if channel is None:
                continue
            # e-mail keeps its backlog behaviour (as before P-54); the others start now
            start = None if name == EMAIL else since(log_, name, self.clock)
            actor = ACTORS[name]
            self.channels[name] = Deliverer(
                self.store, config, channel, actor, since=start, clock=self.clock
            )
            log.info("notices go out through %s", name)

    def _channel(
        self, name: str, env: Mapping[str, str], base: str, config: Path
    ) -> Channel | None:
        if name == CONSOLE:
            return ConsoleChannel(self.paths.outbox, config, base, self.clock)
        if name == EMAIL:
            transport = mail_transport(env)
            return (
                EmailChannel(transport, config, base, redirect_from_env(env)) if transport else None
            )
        if name == TEAMS:
            return self._teams(env, base, config)
        return None

    def _teams(self, env: Mapping[str, str], base: str, config: Path) -> Channel | None:
        """Each person's chats with the Agent's bot when it is registered (P-73), and the
        Workflows webhook for everyone else, or for everyone without the bot (P-63)."""
        http = http_client()
        webhook = None
        settings = TeamsSettings.from_env(env)
        if settings is not None:
            token = _flow_token(env, "TEAMS_WEBHOOK_AUTH", EntraApp.from_env(env), http)
            webhook = TeamsWebhookChannel(settings, config, http, token, redirect_from_env(env))
        bot = EntraApp.bot_from_env(env)
        if bot is None:
            if webhook is None:
                log.warning(
                    "NOTIFY_CHANNELS lists teams, but neither TEAMS_WEBHOOK_URL nor "
                    "the bot's CLIENT_ID, CLIENT_SECRET and TENANT_ID are set: off"
                )
            return webhook
        from adjud.teams_app.chats import Chats

        chats = Chats(self.paths.root)
        return TeamsBotChannel(config, base, TokenSource(bot, BOT_SCOPE, http),
                               lambda person: chats.of(person, self.study), webhook,
                               http)  # fmt: skip

    def deliver_pending(self) -> dict[str, dict[str, int]]:
        """Each Channel in turn; a crash in one is logged and never reaches the others."""
        out: dict[str, dict[str, int]] = {}
        for name, deliverer in self.channels.items():
            try:
                counts = deliverer.deliver_pending()
            except Exception:
                log.exception("%s delivery failed this tick; other channels are unaffected", name)
                continue
            out[name] = counts
            if counts["sent"] or counts["failed"]:
                log.info("%s: %d sent, %d failed", name, counts["sent"], counts["failed"])
        return out
