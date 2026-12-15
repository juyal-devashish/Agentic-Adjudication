"""E-mail delivery of queued notifications (plan step 10, P-29), through one Channel.

The outbox (`outbox/*.json`, written by `adjud.notify.Outbox`) stays the record of what
was queued. `EmailChannel` is the `email` Channel (`adjud.delivery`): it e-mails each
notification to the people behind its recipient (`site:101` → that site's users,
`role:safety_specialist` → everyone with that role) through a transport: SMTP (here),
Microsoft Graph or a Power Automate flow (`adjud.microsoft`). The text comes from
`adjud.message`, the same for every transport: case ID, task and link, no clinical content.

SMTP settings, from the environment only (never written to data/ or the repository):

    SMTP_HOST, SMTP_PORT (587 = STARTTLS, 465 = TLS, other = plain, e.g. Mailpit 1025),
    SMTP_USER, SMTP_PASSWORD, SMTP_FROM, APP_BASE_URL (default http://localhost:8501),
    EMAIL_REDIRECT_TO (or the older SMTP_REDIRECT_TO)   test: every message to this address

`Mailer` is the e-mail Channel over SMTP with its Deliverer, as the runner used it before
the Channels were unified.
"""

from __future__ import annotations

import os
import smtplib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any, Protocol

from adjud.delivery import EMAIL, MAX_ATTEMPTS, ChannelError, Deliverer, people
from adjud.events import Clock, utc_now
from adjud.message import Message, organisation
from adjud.message import compose as compose_message
from adjud.store import FileCaseStore

ACTOR = "system:mailer"
DEFAULT_BASE_URL = "http://localhost:8501"
__all__ = [
    "MAX_ATTEMPTS",
    "EmailChannel",
    "Mailer",
    "SmtpSettings",
    "SmtpTransport",
    "compose",
    "connect",
    "recipients",
]


def base_url_from_env(env: Mapping[str, str]) -> str:
    return (env.get("APP_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def redirect_from_env(env: Mapping[str, str]) -> str | None:
    """Test setting: every e-mail to this one address, whatever the transport."""
    return env.get("EMAIL_REDIRECT_TO") or env.get("SMTP_REDIRECT_TO") or None


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    sender: str
    user: str | None = None
    password: str | None = None
    base_url: str = DEFAULT_BASE_URL
    redirect_to: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SmtpSettings | None:
        """None when SMTP_HOST is not set."""
        env = os.environ if env is None else env
        host = env.get("SMTP_HOST", "").strip()
        if not host:
            return None
        return cls(
            host=host,
            port=int(env.get("SMTP_PORT") or 587),
            sender=env.get("SMTP_FROM") or env.get("SMTP_USER") or "adjudication@localhost",
            user=env.get("SMTP_USER") or None,
            password=env.get("SMTP_PASSWORD") or None,
            base_url=base_url_from_env(env),
            redirect_to=redirect_from_env(env),
        )


class SmtpClient(Protocol):
    def send_message(self, msg: EmailMessage) -> Any: ...
    def quit(self) -> Any: ...


def connect(s: SmtpSettings) -> SmtpClient:
    """Open an SMTP session: implicit TLS on 465, STARTTLS on 587, plain otherwise."""
    if s.port == 465:
        client: smtplib.SMTP = smtplib.SMTP_SSL(s.host, s.port, timeout=20)
    else:
        client = smtplib.SMTP(s.host, s.port, timeout=20)
        if s.port == 587:
            client.starttls()
    if s.user and s.password:
        client.login(s.user, s.password)
    return client


def recipients(to: str, users: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The users behind a notification recipient, who have an e-mail address."""
    return [u for u in people(to, users) if u.get("email")]


def email_message(message: Message, to: str, sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = message.subject
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(message.text())
    return msg


def compose(
    note: dict[str, Any], user: dict[str, Any], s: SmtpSettings, organisation: str = ""
) -> EmailMessage:
    """The e-mail for one user. No clinical content (adjud.message)."""
    to = s.redirect_to or formataddr((user["name"], user["email"]))
    return email_message(compose_message(note, user, s.base_url, organisation), to, s.sender)


class MailTransport(Protocol):
    """Sends one finished message to one address, or raises ChannelError."""

    def send(self, message: Message, address: str, name: str | None) -> None: ...
    def close(self) -> None: ...


@dataclass
class SmtpTransport:
    """One SMTP session per runner tick, opened at the first message."""

    settings: SmtpSettings
    connect: Callable[[SmtpSettings], SmtpClient] = connect
    client: SmtpClient | None = None

    def send(self, message: Message, address: str, name: str | None) -> None:
        if self.client is None:
            try:
                self.client = self.connect(self.settings)
            except (OSError, smtplib.SMTPException) as exc:
                raise ChannelError(
                    f"cannot connect: {type(exc).__name__}", unreachable=True
                ) from None
        to = address if name is None else formataddr((name, address))
        try:
            self.client.send_message(email_message(message, to, self.settings.sender))
        except (OSError, smtplib.SMTPException) as exc:
            raise ChannelError(type(exc).__name__) from None

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.quit()
            except (OSError, smtplib.SMTPException):
                pass
            self.client = None


@dataclass
class EmailChannel:
    """The `email` Channel: one e-mail per person with an address, through `transport`."""

    transport: MailTransport
    config_dir: Path
    base_url: str = DEFAULT_BASE_URL
    redirect_to: str | None = None
    name: str = EMAIL

    def send(self, note: dict[str, Any], people: list[dict[str, Any]]) -> None:
        reachable = [p for p in people if p.get("email")]
        if not reachable:
            raise ChannelError("no recipient with an e-mail address")
        signer = organisation(self.config_dir, note.get("study", ""))
        for p in reachable:
            message = compose_message(note, p, self.base_url, signer)
            if self.redirect_to:  # test: the message still names its person
                self.transport.send(message, self.redirect_to, None)
            else:
                self.transport.send(message, p["email"], p.get("name") or p["id"])

    def close(self) -> None:
        self.transport.close()


@dataclass
class Mailer:
    """The e-mail Channel over SMTP, delivering what is pending (as the runner did before
    P-63 unified the Channels)."""

    store: FileCaseStore
    config_dir: Path
    settings: SmtpSettings
    connect: Callable[[SmtpSettings], SmtpClient] = connect
    clock: Clock = field(default=utc_now)

    def __post_init__(self) -> None:
        channel = EmailChannel(
            SmtpTransport(self.settings, self.connect),
            self.config_dir,
            self.settings.base_url,
            self.settings.redirect_to,
        )
        self.deliverer = Deliverer(self.store, self.config_dir, channel, ACTOR, clock=self.clock)
        self.log = self.deliverer.log

    @property
    def delivery_log(self) -> Path:
        return self.log.path

    def attempts(self) -> dict[str, list[str]]:
        """Notification id -> e-mail statuses so far ("sent" / "failed")."""
        return self.log.attempts(EMAIL)

    def pending(self) -> list[dict[str, Any]]:
        return self.log.pending(EMAIL)

    def deliver_pending(self) -> dict[str, int]:
        return self.deliverer.deliver_pending()
