"""Microsoft 365 delivery: Teams through a Workflows webhook, e-mail through Microsoft Graph
or a Power Automate flow (plan P-63, docs/teams-outlook-requirements.md).

They only deliver: the text is the app's (`adjud.message`), with the case ID, the task and
a link, never clinical content. Every URL and secret comes from the environment; none is
ever logged or recorded (a failure's reason is a status, e.g. "HTTP 403", or a type name).

- **Teams** (Channel `teams`). With the Agent's bot registered (`CLIENT_ID`,
  `CLIENT_SECRET`, `TENANT_ID`, P-71), each person's card goes to every Teams chat bound
  to them with "act as" (`TeamsBotChannel`, P-73), through the Bot Connector API with the
  bot's token. Anyone with no bound chat, or every card without the bot, goes to the
  Workflows webhook (`TeamsWebhookChannel`): Office 365 Connectors (the old "Incoming
  Webhook") were retired in May 2026; their replacement is a Teams *Workflows* flow with
  the trigger "When a Teams webhook request is received". The app posts one Adaptive Card
  per person in the envelope that trigger expects, plus `recipient`, so the flow can post
  it to the channel or to that person's chat with the Flow bot.
- **Graph** (`GraphMailTransport`): `POST /users/{GRAPH_SENDER}/sendMail` with an app-only
  token (client credentials, `Mail.Send` scoped by Exchange RBAC for Applications to the
  shared mailbox).
- **Power Automate** (`FlowMailTransport`): the same envelope plus `to`, `subject` and
  `text`, for a flow that sends them with Outlook's "Send an email (V2)".

A flow whose "Who can trigger the flow" is limited to the tenant needs a bearer token
(audience `https://service.flow.microsoft.com/`): set `TEAMS_WEBHOOK_AUTH=entra` /
`EMAIL_FLOW_AUTH=entra` and the `MS_*` app settings.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from adjud.delivery import ChannelError
from adjud.message import NO_CLINICAL, SYNTHETIC, Message, compose, organisation

log = logging.getLogger("adjud.microsoft")
TEAMS = "teams"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
FLOW_SCOPE = "https://service.flow.microsoft.com//.default"
BOT_SCOPE = "https://api.botframework.com/.default"
# The bot's token goes only to the Bot Framework's own hosts, whatever a chat's address says
BOT_HOSTS = re.compile(
    r"^https://(?:smba\.trafficmanager\.net|(?:[a-z0-9-]+\.)+botframework\.com)/", re.IGNORECASE
)
GRAPH_URL = "https://graph.microsoft.com/v1.0"
LOGIN_URL = "https://login.microsoftonline.com"
CARD_VERSION = "1.4"  # Workflows renders 1.4 safely; newer versions are not documented for it
TIMEOUT = 20.0


def http_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """The HTTP client for every Microsoft call: tests pass an httpx.MockTransport."""
    return httpx.Client(timeout=TIMEOUT, transport=transport)


def _word(response: httpx.Response) -> str:
    """Graph's error code (e.g. ErrorAccessDenied), only when it is a plain word."""
    try:
        code = str((response.json().get("error") or {}).get("code", ""))
    except (ValueError, AttributeError):
        return ""
    return code if re.fullmatch(r"[A-Za-z]{1,60}", code) else ""


def post(
    http: httpx.Client, url: str, what: str, headers: Mapping[str, str] | None = None, **kw: Any
) -> httpx.Response:
    """POST, turning every failure into a ChannelError that names no URL or secret."""
    try:
        response = http.post(url, headers=dict(headers or {}), **kw)
    except httpx.TimeoutException:
        raise ChannelError(f"{what} timeout", unreachable=True) from None
    except httpx.HTTPError as exc:
        raise ChannelError(
            f"{what} cannot connect: {type(exc).__name__}", unreachable=True
        ) from None
    except Exception as exc:  # e.g. a badly pasted URL: recorded by type, never its text
        raise ChannelError(f"{what} error: {type(exc).__name__}") from None
    if response.is_success:
        return response
    code = response.status_code
    word = _word(response)
    raise ChannelError(
        f"{what} HTTP {code}" + (f" {word}" if word else ""),
        unreachable=code == 429 or code >= 500,
    )


@dataclass(frozen=True)
class EntraApp:
    """An app registration's client credentials (`MS_TENANT_ID`, `MS_CLIENT_ID`,
    `MS_CLIENT_SECRET`), for Graph and for flows limited to the tenant."""

    tenant: str
    client_id: str
    secret: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> EntraApp | None:
        values = [
            env.get(k, "").strip() for k in ("MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET")
        ]
        return cls(*values) if all(values) else None

    @classmethod
    def bot_from_env(cls, env: Mapping[str, str]) -> EntraApp | None:
        """The Agent's bot registration, as `teams app create` writes it (P-71)."""
        values = [env.get(k, "").strip() for k in ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET")]
        return cls(*values) if all(values) else None


@dataclass
class TokenSource:
    """App-only access tokens for one scope, fetched again shortly before they expire."""

    app: EntraApp
    scope: str
    http: httpx.Client
    clock: Any = time.monotonic
    _token: str | None = None
    _until: float = 0.0

    def header(self) -> dict[str, str]:
        if self._token is None or self.clock() >= self._until:
            response = post(
                self.http,
                f"{LOGIN_URL}/{self.app.tenant}/oauth2/v2.0/token",
                "sign-in",
                data={
                    "client_id": self.app.client_id,
                    "client_secret": self.app.secret,
                    "scope": self.scope,
                    "grant_type": "client_credentials",
                },
            )
            try:
                body = response.json()
                token = str(body["access_token"])
                expires = int(body.get("expires_in", 3600))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise ChannelError("sign-in answer without a token", unreachable=True) from None
            self._token = token
            self._until = self.clock() + max(60, expires - 300)
        return {"Authorization": f"Bearer {self._token}"}


def card(message: Message, for_whom: str) -> dict[str, Any]:
    """The Adaptive Card a Teams post shows: task, case, person and one button."""
    return {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": CARD_VERSION,
        "body": [
            {"type": "TextBlock", "text": message.subject, "weight": "Bolder", "wrap": True},
            {"type": "TextBlock", "text": f"For: {for_whom}", "isSubtle": True, "spacing": "None"},
            {"type": "TextBlock", "text": message.summary, "wrap": True},
            *(
                [{"type": "TextBlock", "text": message.hint, "wrap": True, "size": "Small"}]
                if message.hint
                else []
            ),
            {
                "type": "TextBlock",
                "text": f"{NO_CLINICAL} {SYNTHETIC}",
                "wrap": True,
                "size": "Small",
                "isSubtle": True,
            },
        ],
        "actions": [{"type": "Action.OpenUrl", "title": message.link_label, "url": message.link}],
    }


def envelope(message: Message, person: dict[str, Any], address: str | None) -> dict[str, Any]:
    """What the Workflows trigger receives: the card in `attachments` (its required
    shape), and who it is for, so the flow can choose where it goes."""
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": card(message, person.get("name") or person["id"]),
            }
        ],
        "recipient": {"email": address, "name": person.get("name"), "role": person.get("role")},
    }


@dataclass(frozen=True)
class TeamsSettings:
    url: str
    base_url: str
    auth: bool = False  # the flow accepts tenant callers only: send an Entra token

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> TeamsSettings | None:
        url = env.get("TEAMS_WEBHOOK_URL", "").strip()
        if not url:
            return None
        base = (env.get("APP_BASE_URL") or "http://localhost:8000").rstrip("/")
        return cls(url, base, env.get("TEAMS_WEBHOOK_AUTH", "").strip().lower() == "entra")


@dataclass
class TeamsWebhookChannel:
    """The `teams` Channel: one card per person to the Workflows webhook."""

    settings: TeamsSettings
    config_dir: Path
    http: httpx.Client = field(default_factory=http_client)
    token: TokenSource | None = None  # needed when settings.auth
    redirect_to: str | None = None  # test: every card is for this address
    name: str = TEAMS

    def send(self, note: dict[str, Any], people: list[dict[str, Any]]) -> None:
        signer = organisation(self.config_dir, note.get("study", ""))
        headers = self.token.header() if self.token is not None else None
        for p in people:
            message = compose(note, p, self.settings.base_url, signer)
            payload = envelope(message, p, self.redirect_to or p.get("email"))
            post(self.http, self.settings.url, "Teams", headers, json=payload)


@dataclass
class TeamsBotChannel:
    """The `teams` Channel with the Agent's bot (P-73): each person's card to every Teams
    chat bound to them with "act as" (`adjud.teams_app.chats`); the people with none go to
    the webhook, when one is set."""

    config_dir: Path
    base_url: str
    token: TokenSource  # the bot's (BOT_SCOPE)
    chats: Callable[[str], list[Any]]  # person id -> their chats (conversation, service_url)
    webhook: TeamsWebhookChannel | None = None
    http: httpx.Client = field(default_factory=http_client)
    name: str = TEAMS
    _last: str | None = None  # the last chat's refusal, for the record

    def send(self, note: dict[str, Any], people: list[dict[str, Any]]) -> None:
        signer = organisation(self.config_dir, note.get("study", ""))
        rest, failed = [], None
        for p in people:
            chats = [c for c in self.chats(p["id"]) if BOT_HOSTS.match(c.service_url)]
            if not chats or not self._post(note, p, chats, signer):
                rest.append(p)  # no chat, or no chat took it: the webhook, if any
                failed = failed or (self._last if chats else None)
        if not rest:
            return
        if self.webhook is not None:
            self.webhook.send(note, rest)
        elif len(rest) == len(people):
            raise ChannelError(failed or "no Teams chat for this notice's people, and no webhook")
        else:
            log.info("Teams: %d of the notice's people got no card and there is no webhook",
                     len(rest))  # fmt: skip

    def _post(self, note: dict[str, Any], p: dict[str, Any], chats: list[Any],
              signer: str) -> bool:  # fmt: skip
        """The person's card to each of their chats; True if any took it. A chat that
        refuses (a stale binding, the app removed) is logged by status only."""
        message = compose(note, p, self.base_url, signer)
        body = {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "content": card(message, p.get("name") or p["id"]),
                }
            ],
        }
        took = False
        for chat in chats:
            url = (f"{chat.service_url.rstrip('/')}/v3/conversations/"
                   f"{quote(chat.conversation, safe='')}/activities")  # fmt: skip
            try:
                post(self.http, url, "Teams bot", self.token.header(), json=body)
                took = True
            except ChannelError as exc:
                self._last = exc.reason
                log.warning("Teams bot: a chat of %s refused the card: %s", p["id"], exc.reason)
        return took


@dataclass
class GraphMailTransport:
    """E-mail through Graph sendMail from one mailbox (`GRAPH_SENDER`), app-only."""

    sender: str
    token: TokenSource
    http: httpx.Client = field(default_factory=http_client)

    def send(self, message: Message, address: str, name: str | None) -> None:
        to = {"address": address, **({"name": name} if name else {})}
        payload = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "Text", "content": message.text()},
                "toRecipients": [{"emailAddress": to}],
            },
            "saveToSentItems": True,
        }
        post(
            self.http,
            f"{GRAPH_URL}/users/{self.sender}/sendMail",
            "Graph",
            self.token.header(),
            json=payload,
        )

    def close(self) -> None:
        pass


@dataclass
class FlowMailTransport:
    """E-mail through a Power Automate flow (`EMAIL_FLOW_URL`) that sends `to`, `subject`
    and `text` with Outlook. The card envelope is included, as the Teams webhook trigger
    expects it."""

    url: str
    http: httpx.Client = field(default_factory=http_client)
    token: TokenSource | None = None

    def send(self, message: Message, address: str, name: str | None) -> None:
        person = {"id": address, "name": name}
        payload = {
            **envelope(message, person, address),
            "to": address,
            "subject": message.subject,
            "text": message.text(),
        }
        headers = self.token.header() if self.token is not None else None
        post(self.http, self.url, "Flow", headers, json=payload)

    def close(self) -> None:
        pass
