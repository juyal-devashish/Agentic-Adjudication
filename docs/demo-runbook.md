# Demo runbook: Flows 1 to 4 in Docker

The short version for presenting. The full script, scene by scene, is [slack-demo-runbook.md](slack-demo-runbook.md) (steps 1 to 14). The talking points are in [demo-guide.md](demo-guide.md). Synthetic data only.

Last checked end to end on 11 Dec 2026 with live AI, Slack and Mailpit: DEMO01-0001 ran from the import to *Closed*, then through a re-adjudication, in about 4 minutes of machine time.

## 1. Settings (`.env`, never committed)

Names only; copy `.env.example` to `.env` and fill in the values.

| Variable | Demo value or note |
|---|---|
| `ANTHROPIC_API_KEY` | The current key. Without one, or with an expired one, the demo still runs without AI and says why |
| `ANTHROPIC_WORKSPACE_ID` | Leave it out unless the key needs a workspace named on every request |
| `ADJUD_AI_MODE` | `live` (calls Claude) or `replay` (recorded answers, no API calls) |
| `ADJUD_AGENT_MODE` | `live`, so the Slack Agent answers with Claude |
| `NOTIFY_CHANNELS` | `outbox,smtp,slack` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` | In Docker: `mailpit`, `1025`. Without Docker: `localhost` |
| `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` | The demo workspace's tokens (`xoxb-…`, `xapp-…`) |

After changing `.env`, recreate the containers so they read it again (`up -d --force-recreate`, below).

## 2. Start (no more than 3 minutes before presenting)

```
docker compose --profile slack --profile mail down
docker compose run --rm runner python -m tools.reset_demo --preload
docker compose --profile slack --profile mail up -d --build --force-recreate
```

Check the logs say the key is set and Slack is connected:

```
docker compose logs runner slack | grep -E "ANTHROPIC_API_KEY|Bolt app is running"
```

Open the app (<http://localhost:8501>), Mailpit (<http://localhost:8025>) and the Slack demo workspace with the eight character channels. Every demo person signs with the password `demo`.

## 3. Click path (case DEMO01-0001, AE-001, site 101)

| Flow | Where | What to do |
|---|---|---|
| 1 Intake | Slack `#data-manager` | Type **import the AE file**: three cases, one record not eligible (ask **why is one record not a case?**) |
| 1 Upload | Slack `#site-user`, or the app as Priya Nair → *Documents* | Reply in the thread of DEMO01-0001's *documents requested* notice with the three files from `data/demo_uploads/documents/DEMO01-101-0001_AE-001/`, or upload them in the app |
| 1 Sign | App as Priya Nair → *Documents* | When every file shows *Verified* (about 10 s), review a redacted page, enter `demo`, **Sign and submit** |
| 2 Quality Check | Slack `#safety-specialist`, then the app as Dr. Anna Weber → *Quality check* | About 50 s with live AI: the notice says *suggested: pass*. Ask **what does the QC say for 0001?** in its thread, then **Open in the app**, check the narrative, enter `demo`, **Sign the pass and the narrative** |
| 3 Reviews | App as Dr. Daniel Okafor → *Adjudication* | Fill the form and **Sign my review**. Sign Dr. Lindqvist's with `docker compose run --rm runner python -m tools.make_flow3_fixtures --apply disputed --case DEMO01-0001` |
| 3 Adjudicator 3 | `#adjudicator-3` | Run the same command again |
| 3 Committee | App as Sofia Marques → *Committee*, then Dr. Okafor | Record the meeting (all three adjudicators, a decision on relatedness); Dr. Okafor signs the consensus |
| 4 Outcome | `#cec-coordinator`, app → *Case record* | About 30 s later: *adjudication complete*, the EDC export and its acknowledgement, case closed |
| 4 Re-adjudication (optional) | App as Sofia Marques → *Assignments* | Give a reason, `demo`, **Sign and start re-adjudication**; then `…make_flow3_fixtures --apply related --case DEMO01-0001`: the outcome is related, so `#pharmacovigilance` is told |

Afterwards, optionally: `docker compose run --rm runner python -m tools.verify_log` (all logs verified) and `docker compose run --rm runner python -m tools.notify_parity` (ends *CLEAN*).

## 4. If something fails during the demo

| Symptom | Do this |
|---|---|
| The Agent replies *ANTHROPIC_API_KEY invalid or expired* | Switch to `ADJUD_AI_MODE=replay` and `ADJUD_AGENT_MODE=off` in `.env` and recreate the containers. Replay has recorded answers for the demo's own documents; the Agent then answers with each person's tasks and buttons |
| A notice arrives as a DM instead of the character's channel | Only on the very first start with a new data folder. Reset and start again (section 2) |
| The cases appear before Rahul imports | The runner imports the waiting file by itself after 5 minutes. Carry on from the upload, or reset |
| Slack is down | Carry on from the app and the e-mails in Mailpit; nothing waits for Slack |

More in [slack-demo-runbook.md § 4](slack-demo-runbook.md#4-if-something-goes-wrong).

## 5. Known rough edges (11 Dec 2026)

- **The app pages were checked headless, not clicked by a person.** Every role's page loads without errors, including the site review, Quality check and adjudication form while each waits for its signature, and each signature was made through the same functions the buttons call. Click through once before presenting.
- **Not run on 11 Dec:** uploading the files in the Slack thread, the Agent editing the narrative, *why is one record not a case?*, and filling the adjudication form by hand. They passed in earlier runs and in the tests.
- **The live narrative may stay out of Slack.** On 11 Dec the PHI gate held the live draft from the Quality Check notice ("shown only in the app") because the name detector read the unit "ng/L" as a person's name. The live text changes each run, so it may or may not happen. The replay draft is shown in the notice every time: `ADJUD_AI_MODE=replay` with `ADJUD_AGENT_MODE=live` keeps the narrative in Slack and the Agent live.
- **Live AI is slower:** the Quality Check is ready about 50 s after the site signs (about 20 s in replay). One live run today made 6 calls for $0.18 (the QC suggestion, the narrative and two questions to the Agent); more Agent questions cost more.
- **The AI cost ledger (`data/ai/usage.jsonl`) is not cleared by a reset**, so its totals include earlier runs.
- **Site originals sent in Slack stay in Slack** (demo only; the app cannot delete them).
- **Adjudicator channels match the slots only when DEMO01-0001 is the first case assigned after a reset.**
- **Not built:** Teams, a live EDC connection, real logins, DICOM redaction, and the three-container AWS layout ([architecture.md](architecture.md) describes it; no code yet).
