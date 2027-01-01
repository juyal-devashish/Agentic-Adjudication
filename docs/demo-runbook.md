# Demo runbook: Flows 1 to 4 in Docker

The script for presenting. Synthetic data only.

Last checked on 22 Dec 2026: the web app served from the Docker image, with e-mail in Mailpit and notices and the Agent in Teams. Slack was removed that day (P-73, ADR 0012). On 1 Jan 2027 the QA run built the image and ran a case in it from import through the two reviews, the Chair's sign-off and the export to closed, with notices to the console only (Teams, Mailpit and live AI not tried): [testing/qa-report-2027-01-01.md](testing/qa-report-2027-01-01.md).

## 1. Settings (`.env`, never committed)

Names only; copy `.env.example` to `.env` and fill in the values.

| Variable | Demo value or note |
|---|---|
| `ANTHROPIC_API_KEY` | The current key. Without one, or with an expired one, the demo still runs without AI and says why |
| `ANTHROPIC_WORKSPACE_ID` | Leave it out unless the key needs a workspace named on every request |
| `ADJUD_AI_MODE` | `live` (calls Claude) or `replay` (recorded answers, no API calls) |
| `ADJUD_AGENT_MODE` | `live`, so the Agent in Teams answers with Claude |
| `NOTIFY_CHANNELS` | `console,email,teams`; `console,email` without Teams ([teams-outlook-requirements.md](teams-outlook-requirements.md)). The outbox is always written; with `console` every notice is also in `data/outbox/console.log` |
| `TEAMS_WEBHOOK_URL`, `EMAIL_TRANSPORT`, `EMAIL_FLOW_URL`, `EMAIL_REDIRECT_TO` | Teams and Outlook (P-63); section 4 of the requirements. Keep `EMAIL_REDIRECT_TO` on your own address for any real mail |
| `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID` | The Agent's Teams bot (P-71), written by `teams app create`. With them, each person's notices go to the Teams chats bound to them (P-73) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` | In Docker: `mailpit`, `1025`. Without Docker: `localhost` |
| `ADJUD_EDC_WEBHOOK_TOKEN` | Only to show the EDC webhook (P-69): any long random string; the caller sends it in `X-Webhook-Token` |

After changing `.env`, recreate the containers so they read it again (`up -d --force-recreate`, below).

## 2. Start (no more than 3 minutes before presenting)

```
docker compose --profile teams --profile mail down
docker compose run --rm runner python -m tools.reset_demo --preload
docker compose --profile teams --profile mail up -d --build --force-recreate
```

Check the logs say the key is set and the bot is connected:

```
docker compose logs runner teams | grep -E "ANTHROPIC_API_KEY|notices go out|started successfully"
```

Open the web app (<http://localhost:8000>), Mailpit (<http://localhost:8025>) and Teams. In the bot's chat (or each role channel), type `act as <person>` once, so that person's notices arrive there (section 3, *The Agent in Teams*). Sign in by choosing a person; every demo person's password is `demo`. Links in Teams and e-mail open the web app on the right case and step; if the link was for someone else, the app offers to sign in as that person.

## 3. Click path (case DEMO01-0001, AE-001, site 101)

Everything below is done in the web app (<http://localhost:8000>). Sign in by choosing the person; the password is always `demo`. Each person's *My tasks* lists what waits for them, and **Open** goes straight to the step. Teams and e-mail notices open the same screens. Screens are in [screenshots/web-app/](screenshots/web-app/).

| Flow | Who signs in | What to do |
|---|---|---|
| AE form setup (optional, P-62) | Database Programmer (P-74) | *Study forms*: under the library, **Use this template** on "Adverse event", **Create the form**. Add or change a field (a repeated variable name is flagged), check *Preview*, **Save draft**, then **Publish version 1** with a reason. *Versions and history* shows the audit entries. Publish it before the reviews start if the adjudicators should read it |
| Adjudication form (optional, P-66) | Database Programmer | *Study forms* shows the adjudication form and the safety assessment form the reset published from the synthetic templates (version 1 each). **Open** "Event adjudication": each field's comparison ("the same", "dates within 1 day", "not compared") and "Shown only when". Change a question's wording or help, **Save draft**, **Publish version 2** with a reason. Rounds that start afterwards use version 2; a review already under way keeps its version |
| 1 Intake | Data Manager | *My tasks*: **Open** "1 AE file waiting". On *AE import*, **Import queued files**: 4 records, 3 new cases, 1 not eligible. Click the row of DEMO01-101-0007 to show why it is not a case. (Or in Teams, as the Data Manager: **import the AE file**) |
| 1 AE form (optional) | Data Manager | Open DEMO01-0001, *AE form* tab: the published form is filled from the EDC record, each value marked *from the EDC*. Fill the required *Action taken*, **Submit the AE form**. A later published version applies to other cases; this case keeps the version it was submitted with. The adjudicators read it as submitted when their reviews start |
| 1 Upload | Site user 101 (Larkfield General Hospital) | *My tasks*: **Open** "Upload the documents" for DEMO01-0001. Drop the three files from `data/demo_uploads/documents/DEMO01-101-0001_AE-001/` on the upload area. Identifiers are removed within about 10 s; the files show *Verified* |
| 1 Review and sign | Site user 101 | Pick a file in the *Files* panel. Each redaction is listed with its original text, type and line; choosing one outlines it on the page. Set *Keep redacted* or *Remove redaction* (removing needs a reason) and **Save decisions**; drag a box over anything missed to black it out. Then **Sign and submit**, password `demo` |
| 2 Quality check | Safety Specialist | About 20 s later (50 s with live AI) their task reads "Review the Quality Check and sign. Suggested: pass". Open it: the checks, the AI Suggestion with its quotes, the narrative beside the dossier. Edit the narrative if wanted, choose **Pass**, **Sign the pass and the narrative** |
| 3 Assign | Data Manager | About 10 s after the Quality Check signature, *My tasks* shows "Assign the adjudicators" (also an e-mail, and a Teams card). **Open** it: the *Assignments* tab. Choose **Adjudicator A**, **Add**, then **Adjudicator B**, **Add**. To show a change, **Take off** one and add them again: each choice and removal is in the *Case record*. An adjudicator from the case's site is never offered. **Start the reviews**: only now are the two notified and see the case |
| 3 Reviews | The two adjudicators in *My tasks* (Adjudicator A and Adjudicator B) | About 10 s later. Open "Your independent review": the AE form read-only (if submitted), the dossier and narrative, then the study's adjudication form, named with its version. Answer, **Sign my review**. Sign the other review the same way, choosing a different *Event classification* and a different answer to *Related to the study drug?*, so the reviews disagree |
| 3 Adjudicator 3 | Adjudicator C | Only the disputed questions are shown, without the earlier answers. Match one review on the classification and give a third answer on relatedness, so the committee is needed, and sign |
| 3 Committee | CEC Coordinator, then Adjudicator A (Chair) | CEC Coordinator: *Committee* tab, write a summary, decide the open question, **Record the meeting**. Adjudicator A: *My tasks* "Sign the committee's consensus", **Sign the consensus** |
| 4 Sign-off | Adjudicator A (committee Chair) | About 10 s after the consensus (or the agreeing reviews), *My tasks* shows "Sign off the outcome". **Open** it: the *Outcome* tab shows the outcome derived from the signed answers. **Sign off the outcome**, password `demo`. Anyone else (the CEC Coordinator, the Data Manager, Adjudicator B) sees the same outcome read-only, waiting for the Chair; nothing is exported before the sign-off |
| 4 Outcome | CEC Coordinator | About 30 s after the sign-off the case is *Closed*: the *Outcome* tab shows each final answer, who decided it and who signed, and the EDC export with its acknowledgement |
| 4 Re-adjudication (optional) | CEC Coordinator | *Assignments* tab: give a reason, **Sign and start re-adjudication**. Round 2 starts with the same adjudicators, without a new assignment; the Chair signs off its outcome again |
| People and access (P-75) | Admin, then Database Programmer | Signing in as the Admin opens *Admin*: everyone who can sign in with their access level (Study manager, Study editor or Viewer), and every study with its status and members. **Add a person** gives a new user ID, name, e-mail and access level (they sign in with `demo`); **Edit** changes a name, e-mail or access level. *Changes* lists each with who and when. The Admin is in no study and gives no study role. As the Database Programmer, *Study members*: **Change role** next to a member changes their role or site; add the new person to the study here. Sign in as *Data Manager (read only)*: the same screens, a read-only note, and every change refused |
| Reports (P-75) | Each role | *Reports* in the menu: the reports the role may download, each an `.xlsx` holding only what the role sees (a site its own site's Flow 1–2 rows, an adjudicator their own tasks; the Admin picks a study and gets the Audit Log and User Roles). The *Audit Log* lists every download. Specs: [reports.md](reports.md) |
| Second study (optional, P-67) | Database Programmer | *Studies*: **New study**, code `CARD02`, a name, protocol number and sponsor, copying the Demo Study's settings; **Create the study** opens its set-up. Under *Members*, add Data Manager as *Safety Specialist*, Site user 101 as *Site user* (site 101) and CEC Coordinator as *Data Manager*. Set *Status* to Active, **Save details**. The *Audit trail* lists each change with who and when. Then sign in as Data Manager: *Your studies* shows both studies, a different role in each; **Work in this study** on CARD02 changes the header and the tasks. The Safety Specialist, in the Demo Study only, sees one study and is refused CARD02's set-up |
| Dashboard | Data Manager | *Dashboard* in the menu (only the Data Manager has it): the headline counts, *Cases by stage* and the running totals of cases created and closed, all counted from the case records. Do it after the Quality Check or the reviews, so cases sit in several stages. Set *Stuck after (days)* to 0: every open case is listed under *Stuck cases*; click a case ID to open it. *Adjudicator workload* shows how many reviews each adjudicator holds, counts only. With several studies, *Study* filters to one. Sign in as the Safety Specialist: no *Dashboard* in the menu, and `/dashboard` says it is for the Data Manager. Screens: [screenshots/dashboard/](screenshots/dashboard/) |
| Study configuration (P-69) | Database Programmer, then Database Programmer 2 | *Study configuration* in the menu (only the Database Programmer has it, P-75). *Qualification rules*: the Demo Study's rules as rows (Serious, the preferred-term list, the group "treatment-emergent, or fatal"). *Assignment*: choose **Automatic: in turn (round-robin)**, **Save to the draft**. *Go-live check*: "Ready to go live" (or what must be fixed first); write why, **Submit version 1 for approval**. Sign in as Database Programmer 2: *Study configuration*, *Go-live check* shows the waiting version and its changes; **Approve version 1** (leave *Takes effect* empty for now, or give a later date to schedule it). *History*: the version with who submitted and who approved it, and each change with its old and new value. Then sign in as Site user 101: no *Study configuration* in the menu, and `/setup` is refused. New cases now get their adjudicators without the Data Manager; cases already open keep the settings they started with. Do this after the main click path, or reset afterwards: a reset removes the published versions |
| Blinding | Site user 101 | Open DEMO01-0001's *Case record*: the site sees "With adjudication" and no adjudicator, review or committee entry. An adjudicator sees only cases assigned to them |

### The demo records and what each shows

| Record | Case | What it shows |
|---|---|---|
| AE-001 Myocardial infarction, site 101 | DEMO01-0001 | The main path: the AI Suggestion finds everything matches, suggested *pass*, one signature with the narrative |
| AE-005 Myocardial infarction (fatal), site 102 | DEMO01-0002 | A poor scan the AI is unsure about: nothing pre-selected, the Safety Specialist decides |
| AE-006 Unstable angina, site 101 | DEMO01-0003 | No discharge summary or ECG: more documents needed, a query is suggested |
| AE-008 Myocardial infarction, not serious, site 101 | none | Not eligible: the rule it fails is explained |

Exceptions worth showing at the Quality Check:
- **Low confidence gets no suggestion.** As Site user 102, upload `data/demo_uploads/documents/DEMO01-102-0004_AE-005/` into DEMO01-0002 and sign. The AI is not sure about the poor scan or the event term, so nothing is pre-selected and the *Not sure* findings say why.
- **More documents needed.** As Site user 101, upload `data/demo_uploads/documents/DEMO01-101-0005_AE-006/` into DEMO01-0003 and sign. The untitled letter is typed as a clinic letter, so the discharge summary and ECG are missing and a query is suggested.
- **Prepared scenarios** (after a reset): upload one of `data/demo_uploads/flow2/` into DEMO01-0001 instead of the kit documents. `missing_document`, `wrong_patient` and `unreadable` arrive with a query proposed; `different_event` has the AI Suggestion quote the documents for an onset date months earlier.
- **AI off:** the page says there is no AI Suggestion, and the narrative starts from the template; it can be signed only once the template's [bracketed] instruction is replaced.

### Build a study from scratch (P-69, about 10 minutes)

Everything in the web app, as the Database Programmer; no code and no file edits. Any study code works; `RENAL04` here.

1. *Studies*: **New study**, code `RENAL04`, a name, protocol number and sponsor, copying the Demo Study's settings; **Create the study**.
2. On its page, *Members*: add Data Manager as *Data Manager*, Safety Specialist as *Safety Specialist*, Site user 101 as *Site user* (site 101), the CEC Coordinator, Database Programmer 2 as *Database Programmer* (who approves the configuration: a second person, CFG-02), and the three adjudicators (tick *Chairs the adjudication committee* for Adjudicator A).
3. Open the study (*Studies*, **Work in this study**). *Study forms*: from the library, **Use this template** on "Adverse event", **Create the form**, **Publish version 1** with a reason; the same for "Event adjudication".
4. *Study configuration*:
   - *Qualification rules*: keep the copied rules, or **Add a condition** (for example *Serious adverse event* is `Y`).
   - *Flow steps*: switch the *Chair's signature* off to let the outcome be derived without it; choose the adjudication form.
   - *Assignment*: **Automatic: by site or country pool**, **Add a pool** with site 101 and two adjudicators.
   - *AI governance*: on or off, with limits if wanted.
   - *EDC integration*: *Synthetic EDC*, **Every few minutes**, 10.
   - **Save to the draft** on each tab.
5. *Go-live check*: fix anything under *Must fix*, write why, **Submit version 1 for approval**. Then as Database Programmer 2, open `RENAL04` and **Approve version 1** on the same tab.
6. Within 10 minutes (or at once with *Pull AE records now* as the Data Manager on *AE import*), the synthetic EDC's records arrive as RENAL04 cases. Take one through the upload and the Quality Check as above: its adjudicators are assigned from the pool by the system, and the outcome is derived without the Chair if you switched that off.

### The two seeded studies (P-69)

After a reset, `docker compose run --rm runner python -m tools.seed_studies` (or `uv run python -m tools.seed_studies`) adds:

- **CARD02**: AI on with limits; adjudicators from the site's pool (UK: Adjudicators A and B; Germany: B and C); the Chair signs; EDC every 15 minutes.
- **NEURO03**: AI off; the Safety Specialist assigns by hand; serious AEs only; no Chair's signature; EDC once a day at 06:00 UTC.

In both, the Safety Specialist fills the study's safety assessment form at the Quality Check, signed with the pass and the narrative (P-70). Run the same case through both to show the difference: in CARD02 the case goes straight to review, while in NEURO03 it waits for the Safety Specialist and every AI step shows "AI is switched off for this study".

To fill the studies with data for every role, `uv run python -m tools.drive_cases` takes two cases waiting for documents (one per study where it can) through Flows 1-4 against the running app, each step as the person whose step it is (password from `ADJUD_DEMO_PASSWORD`, default `demo`); the runner does the automatic steps and sends the notices. Name cases to take those (`tools.drive_cases CARD02-0004 NEURO03-0004`); a case resumes from the step it is at. Keep back the cases you will show live.

Afterwards, optionally: `docker compose run --rm runner python -m tools.verify_log` (all logs verified).

### Teams notices (P-63, confirmed 18 Dec 2026)

**Once, in Teams with a Tech Observer work account** (a personal Microsoft account can't: Power Automate dropped them in July 2025):
1. Create a private team (here *AI Adjudication demo*) with only the people running the demo. Everyone in the channel sees every card, including the Safety Specialist's Quality Check link.
2. On the channel's **⋯**, choose **Workflows**, then the template **Send webhook alerts to a channel**. Name it, pick the team and channel, then **Add workflow**, and copy the URL. Treat it as a password.
3. In `.env`: `TEAMS_WEBHOOK_URL=<the URL>`, `EMAIL_REDIRECT_TO=<your address>`, and `teams` in `NOTIFY_CHANNELS`. Then `docker compose --profile mail up -d --force-recreate web runner`. The runner log says `notices go out through teams` for each study.

**To show it:** move any case one step (for example the site uploads a document). A card arrives within about 10 s: the task, *For:* the person, the case and *Open*. It goes to the chats bound to that person with *act as* when the bot is registered, else to this channel. On the case's Record, the notice shows *Sent* under e-mail and Teams. Cards' *Open* links go to `APP_BASE_URL`, so they open only on the machine running the demo unless that is a URL others can reach.

**If a card doesn't arrive:** the case's Record shows *Failed* with the reason (for example `Teams HTTP 401` for a wrong URL, `HTTP 404` for a deleted flow). Microsoft accepts a post before it builds the card, so a *Sent* notice with no card means the flow itself failed: open **Workflows → Adjudication notices → run history** in Teams.

### The Agent in Teams (P-71, ADR 0011)

The Agent's conversation, in Teams. Registered in the tenant and shown working on 22 Dec 2026 (app *Adjudication Agent*, socket mode, so no public URL is needed). The registration and its secret are in the tenant and in `.env`; the steps below are only for a new tenant or a new machine.

**Once:**
1. Install the Teams CLI (3.1.0 or later): `npm install -g @microsoft/teams.cli`, then `teams login` with the Tech Observer work account. Creating the app needs the Application Developer role in Entra ID and custom app upload turned on in Teams.
2. From the repository root: `teams app create --name "Adjudication Agent" --messaging-mode socket --env .env`. It writes `CLIENT_ID`, `CLIENT_SECRET` and `TENANT_ID` into `.env`.
3. Install it: `teams app package download <appId>` writes the app package (a zip). In Teams, **Apps → Manage your apps → Upload an app → Upload a custom app**, choose the zip, then **Add**. (The CLI's *Install in Teams* link can show *This app cannot be found*; the upload always works.)
4. Start the bot: `docker compose --profile teams up -d --build teams` (or `uv run --env-file .env python -m adjud.teams_app`). Its log shows *Teams app started successfully* and the sockets connecting. Run one copy only.
5. Optional, for several role views at once: add the app to the demo team and make a channel per role (*Site*, *Safety*, *Adjudication*). In a channel the bot sees only messages that @mention it, so start each one with `@Adjudication Agent`.

**To show it:** in the bot's own chat (under **Chat**, not the notices channel) type `act as data manager` (or any demo person by name, role or site: `act as site 101`, `act as safety in CARD02` for another study). Then ask "what are my tasks?" or "what's happening on DEMO01-0001?". Each reply is a card with *Open in the app* where a page fits. Unsigned steps (for example the data manager's pull) are done from the chat; signed ones open in the app. With `teams_agent: "off"` in `study.yaml` (the default) or no API key, it answers with the person's Tasks; set `ADJUD_AGENT_MODE=live` with a key for the conversation. A reply takes about 8 s for *act as* (the PHI check warming up) and about 11 s for a live answer that uses tools, within Teams' 25 s limit.

**If it doesn't answer:** check that you typed in the bot's chat, or @mentioned it in a channel. `teams app doctor <appId>` checks the registration. The bot needs to reply within 25 s, so a slow live answer can show as failed in Teams even though it is logged in `data/teams/conversations.jsonl`.

## 4. If something fails during the demo

| Symptom | Do this |
|---|---|
| The Agent replies *ANTHROPIC_API_KEY invalid or expired* | Switch to `ADJUD_AI_MODE=replay` and `ADJUD_AGENT_MODE=off` in `.env` and recreate the containers. Replay has recorded answers for the demo's own documents; the Agent then answers with each person's tasks and buttons |
| A notice arrives in the shared channel instead of the person's chat | Nobody has typed `act as <person>` in a chat since the bot started using chats (P-73). Do it once in the chat that should get them |
| The cases appear before the Data Manager imports | The runner imports the waiting file by itself after 5 minutes. Carry on from the upload, or reset |
| Teams is down | Carry on from the app and the e-mails in Mailpit; nothing waits for Teams |

## 5. Known rough edges (11 Dec 2026)

- **Several studies (16 Dec 2026, P-67).** No reset is needed: a data folder from before is recorded as the Demo Study the first time the app or the runner starts, with everyone's role from `users.yaml` (no case changes). A study created in the app starts with no cases and no forms; its Database Programmer publishes its forms, and its AE files go to `inbox/<CODE>/` or through *AE import*, but the mock EDC knows only the Demo Study's subjects, so its records are refused as unknown subjects. A reset removes every study created in the app. A notice's link opens the case in its own study. The Admin adds people to the tool in the app (P-75), and a study's Database Programmer adds them to the study. Settings are changed in *Study configuration* as a draft that a second Database Programmer approves (P-69).
- **Assignment by hand** (15 Dec 2026, P-65): only the first round is assigned by hand: after more data and for a re-adjudication the same adjudicators are reassigned automatically, and Adjudicator 3 is still chosen by code.
- **Reset the demo after updating to P-66** (15 Dec 2026). The adjudication form now comes from *Study forms*; a reset publishes the synthetic one. A data folder from before the update has none: *Start the reviews* is refused, and a re-adjudication waits in the runner, until the demo is reset or the Database Programmer publishes an adjudication form. Cases already under review keep their round's form.
- **Adjudicators read the whole AE form** (15 Dec 2026, P-66), including the investigator's causality if the form has it (the generic template does). Whether to hide such fields is an open question for Nirav ([adjudication-forms.md](adjudication-forms.md), assumption 9).
- **On a committee case the Chair signs twice** (15 Dec 2026): the consensus, then the outcome. The Chair now also sees every case once its outcome is ready, including cases they did not review.

- **Removing a redaction can make the check find neighbouring text** (15 Dec 2026). Once *St Aldric General Hospital* is shown in the clinic letter, the check after removal flags the line next to it, *Cardiology Outpatients*, as a place, and *Sign and submit* stays blocked until it is blacked out or the hospital name is redacted again. That is the existing from-scratch verification working; pick a non-identifier (such as a drug name read as a name) to demonstrate *Remove redaction*.
- **The web app was walked by a script in a browser, not yet by a person** (11 Dec 2026, replay AI, the Docker image): every step above from the import to the re-adjudication, every signature in the browser, with no page errors. Every link in that run's e-mails opened the right screen for its addressee. Click through once before presenting.
- **Demo sign-in, not real logins.** Anyone can choose anyone; the real tool will use single sign-on (Entra ID). The app refuses to start with `APP_ENV=production`.
- **Not run in Teams yet:** the Agent editing the narrative, and *why is one record not a case?*. They pass in the tests.
- **Live AI is slower:** the Quality Check is ready about 50 s after the site signs (about 20 s in replay). One live run today made 6 calls for $0.18 (the QC suggestion, the narrative and two questions to the Agent); more Agent questions cost more.
- **The AI cost ledger (`data/ai/usage.jsonl`) is not cleared by a reset**, so its totals include earlier runs.
- **Study configuration (P-69, 17 Dec 2026).** A version is submitted by one person and approved by another, optionally from a later date (CFG-02, 18 Dec 2026; the assumptions are listed for Nirav in [study-configuration.md](study-configuration.md) §6). A connected EDC (Medidata Rave, another API) is a stub that answers with the synthetic EDC. Turning AI on only allows it: the server's `ADJUD_AI_MODE` still decides between recorded and live answers. A study with no published version runs exactly as before.
- **Teams notices to each person's chat** (P-73, 22 Dec 2026): only to chats where someone typed `act as` that person; everyone else's go to the shared channel, which every member sees, the Safety Specialist's Quality Check link included. A chat switched to another person gets that person's notices from then on, and only for the study it was bound in (`act as … in CARD02` for another study's). A notice whose 3 Teams tries failed is not sent again once the problem is fixed.
- **Not built:** a live EDC connection, single sign-on, DICOM redaction, and the three-container AWS layout ([architecture.md](architecture.md) describes it; no code yet).
