"""The Teams SDK side of the Agent (plan P-71): activities in, cards out. Everything the
Agent decides is in `agent.py`; this file only reads a Teams message into `Incoming` and
posts `Outgoing` as an Adaptive Card in the message's thread.

The SDK is imported here only, and only when the bot runs (`build_app`), so tests and the
other processes never need it configured. Its credentials come from the environment, as
`teams app create` writes them: CLIENT_ID, CLIENT_SECRET, TENANT_ID. The SDK would load
the nearest `.env` into the environment when imported; `_sdk()` undoes that, so settings
and secrets come only from the environment the bot was started with.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
from typing import Any

from adjud.teams_app.agent import Incoming, Outgoing, TeamsAgent

log = logging.getLogger("adjud.teams_app")
FILE_TYPES = ("application/vnd.microsoft.teams.file.download.info",)  # a file a person sent


def incoming(activity: Any) -> Incoming:
    """A Teams message activity as the Agent reads it. A channel's thread is in the
    conversation id (`19:...@thread.tacv2;messageid=...`): the chat or channel is the
    part before the ';', and the whole id is the thread."""
    conversation_id = str(activity.conversation.id)
    sender = activity.from_
    files = [a for a in activity.attachments or [] if a.content_type in FILE_TYPES]
    return Incoming(
        activity_id=str(activity.id),
        teams_user=str(sender.aad_object_id or sender.id),
        conversation=conversation_id.split(";", 1)[0],
        thread=conversation_id,
        text=(activity.text or "").strip(),
        attachments=len(files),
        service_url=str(getattr(activity, "service_url", None) or ""),
    )


def card(out: Outgoing) -> Any:
    """The reply as an Adaptive Card: the text, *Open in the app* when there is a page for
    it, and the footer (AI label, "Synthetic data only.")."""
    from microsoft_teams.cards import AdaptiveCard, OpenUrlAction, TextBlock

    body = [TextBlock(text=out.text, wrap=True),
            TextBlock(text=out.footer, wrap=True, isSubtle=True, size="Small")]  # fmt: skip
    if out.url is None:
        return AdaptiveCard(version="1.5", body=body)
    return AdaptiveCard(version="1.5", body=body,
                        actions=[OpenUrlAction(url=out.url, title="Open in the app")])  # fmt: skip


def _sdk() -> tuple[Any, Any]:
    """The SDK's `apps` and `api` modules, imported without the `.env` it loads on import
    (`load_dotenv(find_dotenv(usecwd=True))` in microsoft_teams.apps)."""
    before = dict(os.environ)
    try:
        apps = importlib.import_module("microsoft_teams.apps")
        api = importlib.import_module("microsoft_teams.api")
    finally:
        os.environ.clear()
        os.environ.update(before)
    return apps, api


def build_app(agent: TeamsAgent, *, socket_mode: bool) -> Any:
    """The Teams SDK app with the Agent on every message. `socket_mode`: the bot dials
    Teams (preview, development only: no public endpoint or tunnel); else it serves
    /api/messages on PORT (3978) behind a public HTTPS address."""
    apps, api = _sdk()
    app = apps.App(socket_mode=True) if socket_mode else apps.App()

    @app.on_message
    async def on_message(ctx: Any) -> None:
        msg = incoming(ctx.activity.strip_mentions_text())
        await ctx.send(api.TypingActivityInput())
        out = await asyncio.to_thread(agent.handle, msg)  # the Agent's turn blocks
        if out is not None:
            await ctx.reply(api.MessageActivityInput().add_card(card(out)))

    @app.event("error")
    async def on_error(event: Any) -> None:
        log.error("Teams app error: %s", type(event.error).__name__)

    return app
