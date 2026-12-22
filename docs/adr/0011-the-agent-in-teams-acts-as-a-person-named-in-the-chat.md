# The Agent in Teams acts for a person named in the chat

**Status:** accepted (plan P-71, user, 2026-12-18). **Basis:** the user asked for the Slack Agent's conversation in Microsoft Teams, assuming a Teams app may be installed (sideloaded) in the demo tenant. It is not an approval from IT or compliance, and it covers synthetic data only. **Amended by [ADR 0012](0012-teams-replaces-slack.md)** (22 Dec 2026): Slack is removed, the shared parts are in `adjud/agent/`, and notices go to the chats bound with `act as`.

The Teams bot (`adjud/teams_app/`) runs the same Agent as Slack: one conversation acting for one person, with only that person's role tools (`adjud/slack_app/agent_tools.py`), the same PHI gate on every reply (ADR 0005), and only unsigned steps. Signed steps stay in the app behind *Open in the app*. Its turns and actions go to their own hash-chained logs, `data/teams/conversations.jsonl` and `data/teams/actions.jsonl`, and its AI calls to their own function, `teams_agent`, with its own mode and prompt.

**Whom it acts for.** In the demo one Microsoft account plays every role, so Teams' sign-in cannot say which person is speaking. Each chat or channel is therefore bound to a person by typing `act as <name> [in STUDY]` (the binding is kept in `data/teams/acting_as.json`). One channel per role shows each role's view side by side; one chat can switch as it goes. A real deployment would map the Teams account to the person instead (`teams_user_id` in `users.yaml`, which the bot already reads when no binding exists). **This shows the roles and the blinding; it does not enforce them**: anyone in a chat can type `act as`.

**Delivery.** By default the bot uses Socket Mode (`TEAMS_SOCKET_MODE=1`): it dials out to Teams, so no public address or tunnel is needed. Socket Mode is a Microsoft preview, for development and new bots only; production would use the HTTPS endpoint (`TEAMS_SOCKET_MODE=0`, `/api/messages` on port 3978).

We chose this over waiting for per-user sign-in because the demo has one account, and over a separate Teams prompt or tools because one Agent behind two front ends keeps what each role may do in one place.

## Consequences

- The bot registration (`teams app create`) creates an Entra app and a client secret in the tenant. That is a cloud service beside the Workflows webhook (P-63); its secret lives in `.env` only.
- Files attached in Teams are not taken; the reply says to upload them in the app. The Slack exception for a site's originals (ADR 0005) does not extend to Teams.
- The conversation history is kept in memory (the last 20 messages per thread) and starts over when the bot restarts; the logs keep every turn.
- Teams notices still come from the Workflows webhook, not the bot, so a reply under a notice card is not tied to its case. A case is found from the case ID the person names, or from the thread it was last talked about in.
- The bot runs as one copy; a second would answer each message twice.
