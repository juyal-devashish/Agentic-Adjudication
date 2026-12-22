# Teams replaces Slack; the Agent's notices go to each person's chat

**Status:** accepted (plan P-73, user, 2026-12-22). Supersedes [ADR 0002](0002-slack-runs-alongside-email-until-reliable.md) and [ADR 0003](0003-slack-is-where-work-starts-the-app-is-where-it-is-signed.md). Replaces Slack with Teams in [ADR 0005](0005-phi-never-leaves-the-app-slack-mirrors-teams.md), whose PHI line stands. **Basis:** the user's decision after the Agent in Teams ([ADR 0011](0011-the-agent-in-teams-acts-as-a-person-named-in-the-chat.md)) worked in the tenant and the Slack trial ended. It covers synthetic data only.

The Slack app is removed: its package, its notice Channel, its AI function and prompt, its Compose service, `slack-bolt`, its settings, scripts and documents. The parts the Agent in Teams and the web app share move to `adjud/agent/`: each person's Tasks and cases (`workspace.py`), the role tools (`tools.py`) and the PHI gate (`phi_gate.py`). Teams carries what Slack did, under ADR 0005's rule: anything without PHI, and nothing with it. The Slack exception for a site's originals goes with Slack; Teams takes no files.

**Notices to each person's chat.** When the bot is registered (`CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID`), the runner posts each person's Teams card to every chat or channel bound to them with `act as`, through the Bot Connector API with the bot's own token. `act as` records the chat's Teams address (`service_url`) for that. Anyone with no bound chat still gets the card through the Workflows webhook (P-63). We chose the bound chats over a lookup of each person's Teams account because the demo has one Microsoft account playing every role, and over keeping every card in the shared channel because a person's card then reaches only the chat playing that person.

## Consequences

- Records written while Slack ran are history and stay as they are: case events and delivery lines with Channel `slack`, the `system:slack` actor, drafts made `via` Slack, `data/slack/` logs, and the Slack Agent's AI call records that the cost ledger references. The timeline and the Quality check page still name them in words, and `tools.verify_log` still verifies the old logs. Nothing new is written there; a demo reset removes `data/slack/`.
- A study created before this change copied the PHI gate's setting under its old name (`slack_phi_gate`); the gate still reads it.
- The bot's token goes only to the Bot Framework's hosts (`smba.trafficmanager.net`, `*.botframework.com`), whatever address a chat recorded.
- A chat switched to another person with `act as` gets that person's notices from then on. Anyone in a chat can type `act as`: shown, not enforced (ADR 0011).
- The whole workflow still runs from the app and e-mail with Teams off.
