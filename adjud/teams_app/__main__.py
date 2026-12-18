"""Run the Agent in Microsoft Teams (plan P-71, ADR 0006).

    uv run --env-file .env python -m adjud.teams_app

Needs CLIENT_ID, CLIENT_SECRET and TENANT_ID in the environment (`teams app create --env
.env` writes them), never in data/ or the repository. By default the bot connects out to
Teams over Socket Mode (TEAMS_SOCKET_MODE, default 1; preview, for development): no public
address and no tunnel. With TEAMS_SOCKET_MODE=0 it serves /api/messages on PORT (3978),
which Teams must reach over HTTPS. Run one copy only.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from adjud.paths import DataPaths
from adjud.teams_app.agent import TeamsAgent
from adjud.teams_app.app import build_app

NEEDED = ("CLIENT_ID", "CLIENT_SECRET", "TENANT_ID")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    missing = [n for n in NEEDED if not os.environ.get(n)]
    if missing:
        print(f"Set {', '.join(missing)} (docs/demo-runbook.md, Teams Agent).", file=sys.stderr)
        return 1
    logging.getLogger("adjud.teams_app").info(
        "ANTHROPIC_API_KEY %s", "set" if os.environ.get("ANTHROPIC_API_KEY") else
        "not set: the Agent answers with the Tasks only")  # fmt: skip
    base = (os.environ.get("APP_BASE_URL") or "http://localhost:8000").rstrip("/")
    agent = TeamsAgent(DataPaths.from_env(), base_url=base)
    socket = os.environ.get("TEAMS_SOCKET_MODE", "1").strip() not in ("0", "false", "no")
    asyncio.run(build_app(agent, socket_mode=socket).start())
    return 0


if __name__ == "__main__":
    sys.exit(main())
