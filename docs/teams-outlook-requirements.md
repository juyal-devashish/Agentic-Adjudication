# Notifications through Microsoft Teams and Outlook

Plan P-63. Written 15 Dec 2026, when the Slack trial workspace was about to end (around 17 Dec 2026). On 14 Dec 2026 Nirav decided that notices move to Microsoft Teams, with e-mail through Outlook.

**The rule stays the same.** The app writes every notice: the study, the case ID, the task and a link, and no clinical content or PHI. Only a Safety Specialist gets a link to a page that shows the Narrative. Teams and Outlook only deliver the text. The rule lives in one place, `adjud/message.py`. Today the text is written by code, not by Claude, so it can't contain anything it shouldn't. If Claude should write the notices later, each text would first have to pass the PHI gate, as Slack replies do.

## 1. What works today

I checked the Microsoft sources listed in section 6 on **15 Dec 2026**.

| Option | Work tenant (Tech Observer M365) | Personal Microsoft account | Extra cost | What IT does |
|---|---|---|---|---|
| Teams "Incoming Webhook" (Office 365 Connectors) | **No.** Retired in May 2026; existing ones stopped working | No | none | none |
| **Teams Workflows webhook** (Power Automate trigger "When a Teams webhook request is received") | **Yes.** The official replacement | **No** | None: the Teams connector is Standard, so no premium licence | Allow the Workflows app; add the app as a caller if the flow is limited to the tenant |
| Teams bot or custom Teams app (Azure Bot Service) | Yes | **No** | Teams channel messages are free; hosting is extra | Approve a custom app, create an Azure Bot, allow app installation for users |
| Graph `chatMessage` send (app-only) | **No** for notices: app-only sending is for migration only | **No** | Microsoft may charge for it later | none |
| **Graph `sendMail` from a shared mailbox** (app-only) | **Yes** | **No**: needs an app in a tenant, and a stored sign-in | None; a shared mailbox needs no licence up to 50 GB | App registration, scoped to one mailbox (section 3) |
| Power Automate flow with Outlook "Send an email (V2)" | Yes | **No**: support for personal accounts ended 26 Jul 2025 | None (Standard connector), if started by the Teams webhook trigger. The generic "When a HTTP request is received" trigger is very likely premium | Allow Power Automate; no DLP block on Teams or Outlook |
| SMTP AUTH with a password (smtp.office365.com) | **Turned off by default from the end of Dec 2026**; IT can turn it back on. A new tenant won't have it | **No**: Outlook.com has refused passwords since Sep 2024 | none | Turn SMTP AUTH on for the mailbox |
| SMTP with OAuth (XOAUTH2) | Yes | Yes | none | Service principal plus mailbox permission. Not built in the app |

**Options that don't work with a personal account:** Teams webhooks of either kind, Power Automate and Workflows, Teams bots, Graph Teams messages, SMTP with a password on Outlook.com, and Graph mail without your own tenant. A personal account alone can't test Teams. Section 5 covers how to test without IT.

**Confirmed in the Tech Observer tenant on 18 Dec 2026** (a channel flow made by Devashish with his work account, no IT ticket):
- A staff account can create the flow: the Workflows app and the Teams connector were not blocked, so item 1 of section 3 was not needed for the demo.
- Cards at Adaptive Card version 1.4 render in the channel, with *For:*, the case, the task and the *Open* button.
- The extra field `recipient` does not stop the channel template. Whether a flow can read it to post into a person's chat is still untried.
- 22 notices from two cases, one per seeded study, all arrived. With the URL broken on purpose, each try failed with `Teams HTTP 401 AuthorizationFailed`; after 3 tries the notice stayed *Failed* while e-mail and Slack delivered it, and the URL was never logged.

**Still not confirmed:** the e-mail flow's fields (`to`, `subject`, `text`), posting to a person's chat with the Flow bot, and whether the HTTP request trigger is premium (we don't use it).

## 2. Recommendation

**For the demo now (this week, no IT ticket if Power Automate is allowed for staff):**
- **Teams:** a Workflows flow in a test channel, made by Devashish with his own work account in the Workflows app:
  1. Use the template "Post to a channel when a webhook request is received".
  2. Copy its URL into `.env` as `TEAMS_WEBHOOK_URL`.
  3. Set `NOTIFY_CHANNELS=teams,email,console`.
- **E-mail:** a second flow with the same trigger and Outlook "Send an email (V2)", so the mail comes from Devashish's mailbox:
  - Put its URL in `EMAIL_FLOW_URL` and set `EMAIL_TRANSPORT=flow`.
  - Keep `EMAIL_REDIRECT_TO` set to your own address. The demo users' addresses in `users.yaml` are made up, and some use domains that may exist.

**Who Teams can reach:** only people in the company's own tenant, such as the Safety Specialist, the CEC Coordinator and the Data Manager. Site staff, adjudicators at other hospitals and the pharmacovigilance mailbox can't get a card in a company chat, so they get e-mail. This matches CON-04 ("Teams for internal notices"). Today the Teams adapter tries everyone. A notice for an outside person ends as *Failed* after 3 tries, and its e-mail still goes out. Whether to leave such people out of Teams in config is open for a decision (section 8).

**The demo channel is shared:** everyone in the test channel sees every card, including the Safety Specialist's link to the Quality Check. Keep the demo channel to the people running the demo. Production posts each card to its own person's chat.

**For production:**
- **E-mail:** Microsoft Graph `sendMail` from a shared mailbox such as `adjudication-notices@…`, with an app registration that can send only as that mailbox. Set `EMAIL_TRANSPORT=graph`, `GRAPH_SENDER`, and the three `MS_*` settings. This is the IT doc's "E-mail through Microsoft Graph".
- **Teams notices:** the Workflows webhook, with these changes from the demo:
  - The flow is owned by a service account, not a person.
  - It is limited to callers in the tenant, so the app sends a token: `TEAMS_WEBHOOK_AUTH=entra`, using the same app registration.
  - It posts each card to the person's own chat with the Flow bot instead of a shared channel. The card goes to one person, so the Safety Specialist's narrative link isn't visible to a channel.
- **The Teams assistant:** built and registered on 22 Dec 2026 (P-71, ADR 0011): a custom Teams app with a bot, the IT doc's "Approve a custom Teams app". With it registered, each person's notices go to the Teams chats bound to them with *act as* (P-73); the webhook stays for everyone else. Notices alone don't need it.

## 3. What we need from IT (Shakti Kant)

| # | Request | Why |
|---|---|---|
| 1 | Allow the **Workflows** app in the Teams admin center and Power Automate for the project accounts, and confirm no DLP policy blocks the Teams and Office 365 Outlook connectors | Delivers Teams notices without a custom app. Both connectors are Standard, so no premium licence is needed |
| 2 | A **Teams team or channel** for the project. For production: permission to post to users' chats with the Flow bot | Somewhere to deliver the cards. Chats keep each person's links private to them |
| 3 | A **shared mailbox**, e.g. `adjudication-notices@tech-observer.com` | Notices come from one project address, not a person. No licence is needed up to 50 GB |
| 4 | An **app registration** in Entra ID (tenant ID, client ID, and a client secret or certificate, sent outside e-mail) that may send mail **only as that shared mailbox**: Exchange Online *RBAC for Applications* (`New-ServicePrincipal`, a management scope on the mailbox, `New-ManagementRoleAssignment -Role "Application Mail.Send"`) | Graph `sendMail` for production. Microsoft calls Application Access Policies legacy. Mail.Send must **not** also be granted tenant-wide in Entra, because the two grants combine and the mailbox limit stops working |
| 5 | Optional: limit the flows to "Any user in my tenant" or "Specific users", with the app's service principal allowed | Without this, the flow URL is the only protection. With it, the app signs in with item 4's registration |
| 6 | Later, for the Teams assistant: approve a **custom Teams app** and an **Azure Bot** resource | Conversations with the assistant in Teams (done for the demo, 22 Dec 2026, with a Teams-managed app). Not needed for notices |

Not requested: SMTP AUTH with a password, which Microsoft turns off by default at the end of December 2026, and an SMTP relay, which needs a static IP. Entra ID sign-in (SSO) isn't needed for testing.

## 4. Settings

All values go in `.env` only; `.env.example` lists the names. They are never committed.

| Setting | Meaning |
|---|---|
| `NOTIFY_CHANNELS` | `console`, `email`, `teams`, comma-separated. Empty: `console`, plus `email` when `SMTP_HOST` is set |
| `TEAMS_WEBHOOK_URL`, `TEAMS_WEBHOOK_AUTH` | The Workflows flow's URL (a secret). `entra` when the flow accepts tenant callers only |
| `EMAIL_TRANSPORT` | `smtp` (default), `graph` or `flow` |
| `EMAIL_REDIRECT_TO` | Testing: every e-mail goes to this address, and every Teams card is addressed to it |
| `GRAPH_SENDER`, `MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET` | Graph `sendMail` and tenant-only flows |
| `EMAIL_FLOW_URL`, `EMAIL_FLOW_AUTH` | The Power Automate e-mail flow |
| `SMTP_*` | SMTP, e.g. Mailpit locally |
| `APP_BASE_URL` | Where the links point, e.g. the demo's public link |

**What the app sends** (one POST per person and notice):
- **Shape:** `{"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": <Adaptive Card 1.4>}], "recipient": {"email", "name", "role"}}`.
- **E-mail flow:** also gets `to`, `subject` and `text`.
- **Teams card:** the task, who it's for, the case and one button.
- **Failures:** recorded as a Delivery Attempt with a short reason such as `Teams HTTP 404` or `Graph HTTP 403 ErrorAccessDenied`. It's retried at most 3 times and never logs the URL or a secret.
- **Independence:** one channel failing never stops another.

**Building the flows** (in Power Automate, starting from the trigger "When a Teams webhook request is received"):
- **Teams card in the person's chat:** action "Post card in a chat or channel":
  - Post as: Flow bot
  - Post in: Chat with Flow bot
  - Recipient: `triggerBody()?['recipient']?['email']`
  - Adaptive Card: `first(triggerBody()?['attachments'])?['content']`
- **Teams card in a channel:** the template as it is.
- **E-mail:** action "Send an email (V2)":
  - To: `triggerBody()?['to']`
  - Subject: `triggerBody()?['subject']`
  - Body: `replace(triggerBody()?['text'], decodeUriComponent('%0A'), '<br>')`

## 5. Testing if IT is slow

1. **Now, no accounts:** `NOTIFY_CHANNELS=console` (the default). Every notice is written to `data/outbox/console.log` and the runner log. Flows 1 to 4 were walked this way on 15 Dec 2026: 17 notices, all sent, none with clinical content, and the Quality Check link only for the Safety Specialist.
2. **E-mail arriving in a real inbox:**
   - **Mailpit:** `docker compose --profile mail up`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`.
   - **Any SMTP provider that still accepts app passwords:** for example a throwaway Gmail account, with `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`. Outlook.com won't work: it needs OAuth.
   - Set `EMAIL_REDIRECT_TO` to your test inbox.
3. **Teams, Graph and the flows without IT: a temporary work tenant.**
   - **Microsoft 365 Business Basic trial:** one month, 25 users. It asks for a payment card; turn recurring billing off on day one or it renews as paid. The Developer Program sandbox is free, but only with a Visual Studio subscription or a partner programme.
   - In the trial tenant:
     1. Make the two flows (section 4) and copy their URLs to `.env`.
     2. Create a shared mailbox and an app registration as in section 3 (you are the admin there). Set `EMAIL_TRANSPORT=graph`.
     3. Restart the runner. Pass: a card arrives in the channel or the Flow bot chat, and an e-mail arrives at `EMAIL_REDIRECT_TO`.
     4. On the case's Record page, each notice shows *Sent* under Teams and E-mail.
     5. Break the URL on purpose: the notice shows *Failed*, with the reason in the Record and in `data/outbox/delivery.jsonl`.
4. **When IT has done section 3:** swap the trial's values for the company's in `.env`. No code changes.

## 6. Known limits

- A Teams notice to several people (e.g. every user of one site) is one card each. If the post fails partway, the next try sends the whole notice again, so earlier people get a second card. The demo roles have one person each.
- The extra fields `to`, `subject` and `text` (the e-mail flow) have not yet been tried against a real Workflows trigger; `recipient` passes through the channel template (18 Dec 2026).
- A notice that used up its 3 Teams tries is not sent again after the URL is fixed. E-mail and the case's Record still have it.

## 7. Sources

All checked on 15 Dec 2026.

- Office 365 Connectors retirement: https://devblogs.microsoft.com/microsoft365dev/retirement-of-office-365-connectors-within-microsoft-teams/ and https://learn.microsoft.com/microsoftteams/platform/webhooks-and-connectors/how-to/add-incoming-webhook
- Workflows webhooks in Teams: https://support.microsoft.com/en-us/office/send-messages-in-teams-using-incoming-webhooks-323660ec-12ca-40b1-a1d3-a3df47e808c4 and https://learn.microsoft.com/en-us/connectors/teams/
- Who can trigger a flow (tokens): https://learn.microsoft.com/en-us/power-automate/oauth-authentication
- Posting to a chat with the Flow bot: https://learn.microsoft.com/power-automate/teams/send-a-message-in-teams
- Power Automate limits and licensing: https://learn.microsoft.com/power-platform/admin/power-automate-licensing/faqs
- Trigger URL changes: https://learn.microsoft.com/troubleshoot/power-platform/power-automate/flow-run-issues/triggers-troubleshoot
- Personal accounts and Power Automate: https://learn.microsoft.com/power-platform/important-changes-coming#deprecation-of-support-for-personal-microsoft-service-accounts-in-power-automate
- Teams bots, proactive messages: https://learn.microsoft.com/microsoftteams/platform/bots/how-to/conversations/send-proactive-messages and https://learn.microsoft.com/microsoftteams/platform/graph-api/proactive-bots-and-messages/graph-proactive-bots-and-messages
- Azure Bot Service pricing: https://azure.microsoft.com/pricing/details/bot-services/
- Graph Teams messages: https://learn.microsoft.com/graph/api/chatmessage-post?view=graph-rest-1.0 and https://learn.microsoft.com/graph/api/chat-post-messages?view=graph-rest-1.0
- Graph sendMail: https://learn.microsoft.com/graph/api/user-sendmail?view=graph-rest-1.0
- RBAC for Applications in Exchange Online: https://learn.microsoft.com/exchange/permissions-exo/application-rbac
- Shared mailboxes: https://learn.microsoft.com/microsoft-365/admin/email/about-shared-mailboxes
- App registrations need a directory (June 2024): https://learn.microsoft.com/entra/identity-platform/reference-breaking-changes#june-2024
- Office 365 Outlook connector: https://learn.microsoft.com/en-us/connectors/office365/
- SMTP AUTH with passwords, timeline: https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835
- SMTP with OAuth: https://learn.microsoft.com/exchange/client-developer/legacy-protocols/how-to-authenticate-an-imap-pop-smtp-application-by-using-oauth
- Sending from applications (relay, direct send, HVE): https://learn.microsoft.com/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
- Outlook.com and modern authentication: https://support.microsoft.com/en-us/support/known-issues/modern-authentication-methods-now-needed-to-continue-syncing-outlook-email-in-non-microsoft-email-ap
- Trials: https://learn.microsoft.com/microsoft-365/commerce/try-or-buy-microsoft-365. Developer Program: https://learn.microsoft.com/office/developer-program/microsoft-365-developer-program

## 8. Open decisions

- Should Teams notices go only to internal roles, with outside people on e-mail alone? Recommended: yes, set per role in config.
- Should Claude write the notice text? Today code writes it; any AI-written text would first pass the PHI gate.

## 9. E-mail to Nirav, to forward to IT

> **Subject:** Adjudication tool: Teams and Outlook notices, what we need from IT
>
> Hi Nirav,
>
> As decided on 14 Dec, the adjudication tool's notices now go to Microsoft Teams and Outlook instead of Slack. The code is ready: the app writes each notice (case ID, task and link only; no patient data), and Teams and Outlook only deliver it. Until Microsoft is set up, notices are written to a local log, so the demo keeps working without Slack.
>
> Two things changed at Microsoft this year. Teams "incoming webhooks" were retired in May 2026; the replacement is a Teams Workflows flow. Password-based SMTP is turned off by default from the end of December. Neither works with personal Microsoft accounts, so testing needs our tenant or a temporary trial tenant.
>
> Could you forward the request below to Shakti? Nothing in it needs a paid licence.
>
> 1. Allow the Workflows app in Teams and Power Automate for the project accounts, and check that no DLP policy blocks the Teams and Outlook connectors.
> 2. A Teams channel for the project.
> 3. A shared mailbox, e.g. adjudication-notices@tech-observer.com, to send from.
> 4. An Entra app registration that may send mail only as that shared mailbox (Graph Mail.Send, limited with Exchange RBAC for Applications), with its tenant ID, client ID and secret shared outside e-mail.
> 5. Later, for the assistant in Teams: approval of a custom Teams app with a bot.
>
> With items 1 and 2 I can show Teams notices straight away; items 3 and 4 are for production e-mail. The details are in docs/teams-outlook-requirements.md in the repository.
>
> Thanks,
> Devashish
