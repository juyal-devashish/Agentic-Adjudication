# Plan — MVP: Flow 1 (Intake) + Flow 2 (QC and narrative), built around AI; Flows 3–4 since step 27

| | |
|---|---|
| **Goal** | A working proof of concept of Flows 1 and 2 in which AI agents do the work and people step in only where a signature has meaning or an agent cannot decide |
| **Starting point** | Flow 1 is built and demonstrated (steps 0–7 below). Kit 53/53, de-identification gate passed |
| **Behavior sources** | Flow 1: the code, its tests and the test kit (the Flow 1 spec and plan were retired after the demo; they are in git history before this plan). Flow 2: [mvp-spec.md](mvp-spec.md) §5.2, §8 (MVP-11 to MVP-15), §9 and [spec.md](spec.md) §6.3–6.4 (QC-, NAR- IDs), **as changed by the autonomy model (§2) and the decisions (§4)** |
| **Status** | Steps 8–26 done; live rehearsal outstanding. Step 27 (Flows 3 and 4, P-41 to P-53) and step 28 (Slack alongside e-mail, P-54; reliability bar outstanding) merged into `main` on 2026-11-17. Tick boxes as steps are completed and committed |

---

## 1. What we are building

> An AE file arrives → eligible records become cases, every "no" explained → the case gets its own upload folder and the site is e-mailed → the site drops one ZIP → identifiers are removed (rules plus an AI detector on scans) and verified by code → the site reviews, draws boxes over anything missed, and signs → **an AI agent runs QC**: required documents, readability, residual PHI, document type, documents match the subject and the event → the dossier is built → **an AI agent drafts the narrative**, every sentence cited and checked by code → the case is ready for adjudication (Flow 3) and the Safety Specialist is e-mailed. A person is asked only when an agent's result fails a code gate. Since step 27: two blind reviews, Adjudicator 3 and the committee settle the outcome, which is exported to the EDC; people adjudicate, code assigns and compares (P-41 to P-53; since P-65 the Data Manager assigns and the Chair signs off every outcome).

The project's aim is to **minimise the people needed in the whole process.** Every new step is designed agent-first. Since P-37, a step that needs a medical specialist's judgement stays with a person on every case; agents do the work before and between those steps and prepare each decision.

**Until the API key arrives** everything runs in one of two modes: AI off (deterministic checks, humans handle what needs judgement) or replay (recorded agent outputs, clearly labelled *simulated*). Switching to live is a config change plus an environment variable, not new code.

## 2. Autonomy model

This replaces the old rule "no AI in any handover". It is the design rule for every step below.

| Who | Does | Never does |
|---|---|---|
| **Agents** (Claude, through `adjud/ai/gateway.py`) | Read documents, classify, check against the EDC, find extra PHI, draft the narrative, propose a decision with reasons and citations. Agents act by **calling local tools** (our deterministic functions), never by touching files | Remove a PHI finding; change a signed or locked file; send unredacted content anywhere except the AI-1 detector on synthetic data |
| **Code gates** (deterministic) | Decide whether an agent's answer may be used: output valid against its schema, every citation found in the text, confidence at or above the study's threshold, every deterministic check passed. Pass → the answer fills in the QC check or becomes the narrative draft, shown to the Safety Specialist as a proposal. Fail → the answer is shown with the gate's reasons. Since P-37 no gate moves a case past a medical judgement | Accept an unverified citation or a schema-invalid output |
| **People** | Site: upload, review, draw boxes, **sign the submission** (kept by the meeting). Safety Specialist, **on every case** (P-37): sign the QC result or send the query, and edit and sign the narrative. Data manager: AE import | Work that needs no medical judgement and that code or an agent can do |

Rules that do not change:

- PHI verification after redaction is deterministic and blocking. AI can **add** findings, never remove them.
- An automated decision is recorded as an event (model, prompt version, input hash, output, gate result). It is **not an electronic signature**. Real use would need validation; the MVP demonstrates the mechanics only and claims no Part 11 / Annex 11 compliance.
- With AI off the workflow still completes: the steps that need judgement become human tasks.
- Synthetic data only. Unredacted content goes to the provider only for AI-1, only on synthetic data.

## 3. The test kit and our tests

The Flow 1 kit (`data/flow1-testkit/`) stays the acceptance test for Flow 1 and is never edited; run it with `-p tests.kit_plugin`. Flow 2 has no kit, so it gets our own seeded fixtures (step 13): a complete case, a missing required document, a document for the wrong patient, a document for a different event, and an unreadable page. Agent tests use **replay**: stored outputs keyed by input hash. Tests never call the API.

## 4. Decisions

Change any of these by editing this table first.

### Carried over from Flow 1

| # | Decision | Value |
|---|---|---|
| P-01 | Date policy | `dob_only`: clinical dates are kept |
| P-02 | PHI definition | Kit categories. Must-redact: patient name, DOB, MRN, insurance no., address, phone, e-mail, next of kin, case reference. Should-redact (reported, not gated): staff names and contacts, facilities |
| P-04 | Document languages | English and German (Tesseract `eng` + `deu`) |
| P-05 | Related EDC data | Demographics; all medical history; con meds ongoing at onset; labs in list within ±30 days |
| P-06 | AE import format | CSV (UTF-8, BOM allowed, comma only) and XLSX |
| P-07 | Study | One study, `DEMO01`; sites 101, 102, 104. *Revised by P-67: one platform with many studies; DEMO01 is the Demo Study* |
| P-08 | Python tooling | Python 3.12, `uv`, `ruff`, `pytest` |
| P-09 | Time in code | Clock injected everywhere |
| P-10 | Runner | One process; every step safe to re-run after a crash |
| P-12 | Uncoded AE | Not eligible |
| P-13 | Coded values | Trimmed, case-insensitive |
| P-14 | AE stops qualifying | Flag `no_longer_eligible`, never withdraw |
| P-15 | Older `last_modified` | Ignored as stale and logged; same timestamp with different content = changed |
| P-16 | Prior events | Strictly before onset, ≤ 365 days; PT match, else SOC |
| P-17 | Possible duplicates | Same subject and PT, overlapping or touching dates |
| P-18 | Mislabelled file | PNG named `.pdf` processed as an image with a warning |
| P-19 | Actors in events | People by user ID; automation as `system:<component>`; **agents as `agent:<function>`** |
| P-20 | Snapshots | Versioned, never overwritten |
| P-21 | Partly rejected uploads | Processed files go to site review; only an all-rejected run returns the case |
| P-22 | Identifiers in logs | Never. Findings by ID and masked text; site-added terms in a quarantined case file referenced by hash |

### New for this plan

| # | Decision | Value | Source |
|---|---|---|---|
| P-23 | Scope | Flows 1 and 2. Flow 2 ends at `READY_FOR_ADJUDICATION` with a handoff manifest for Flow 3. *Extended by P-41: Flows 3 and 4 on branch `flow3-4`* | User |
| P-24 | Autonomy | Agents act, code gates decide, people handle exceptions (§2). *Narrowed by P-37: steps that need medical judgement are always done by a person* | User |
| P-25 | AE import role | **Data manager** replaces study admin (import and manual entry). The study admin role is removed | Meeting, user |
| P-26 | Model | Pinned in `study.yaml`. First `claude-haiku-5-5` (small, tested on a personal key); since 2026-11-12 `claude-opus-5-5`, the originally intended model, on the company key: every narrative passes its gate (Haiku 18 of 25), at about 20 times the cost (step 22 results) | Checklist |
| P-27 | AI provider modes | `off` / `replay` / `live` in `study.yaml`. `live` also needs `ANTHROPIC_API_KEY`; without it the gateway falls back to `off` and says so | Plan |
| P-28 | Cost control | Every call logs input and output tokens; prices per million tokens are entered in `study.yaml` from the pricing page at go-live; a budget cap (`ai.budget_usd`) stops live calls when reached | Checklist |
| P-29 | E-mail | Bare minimum: SMTP via environment variables (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`); Outlook through `smtp.office365.com:587` if the presenter's tenant allows SMTP AUTH, otherwise Mailpit. Not configured → outbox only, as today. Body: case ID, task, link; never clinical content | User |
| P-30 | Manual redaction | The site drags a box on the page preview (Streamlit's box selection on a Plotly chart). The box applies to that page of that file; text and pixels under it are removed and verification re-runs. Spreadsheets keep "black out this text" | User |
| P-31 | Upload flow | On case creation the runner makes `uploads/<case-id>/`. The site drops **one ZIP**; a complete ZIP is the "upload finished" signal (code, not AI). The folder can sit in a OneDrive-synced directory (`ADJUD_UPLOAD_DIR`) to stand in for SharePoint. The UI upload stays as a second route | Meeting |
| P-32 | Same-patient check | Deterministic first: identifiers learned from each document of a case (name, DOB, MRN) must agree across documents; event term and dates must appear near the EDC onset. The AI agent adds a judgement with citations for unclear cases. A mismatch is a QC finding, not a block on upload | Demo discussion |
| P-33 | Flow 2 sign-offs | ~~QC pass and narrative approval are automated decisions when every gate passes~~ *Superseded by P-37* | P-24 |
| P-34 | "Pull data from EDC" | A demo tab that copies the mock EDC export into the import queue. No integration | Meeting (optional) |
| P-35 | No redaction tracker | No separate list of redacted or mapped values; the approval process and the audit log are enough; the site keeps its original | Meeting |
| P-36 | QC pass without AI | ~~When every check passes, QC passes automatically; a clear failure sends a query automatically~~ *Superseded by P-37*. Still true: only what code cannot tell goes to the QC agent | Plan (P-24) |
| P-38 | Document type at upload | The site no longer picks a type when uploading. When a file is processed, code reads the title on its first redacted page (the same title check QC uses) and tags it, e.g. *Discharge or death summary*, *ECG report*, *Laboratory results*. The site can correct the tag during its review (`document.labelled`, state unchanged); a corrected tag is handed to Flow 2 as the site's label, an automatic one is not, so QC and the agents get the same inputs as before. A document without a recognisable title stays untagged until QC, where the document-type agent answers | User (2026-11-15) |
| P-37 | Manual steps stay manual | Every step the deck marks as manual, and anything that needs a medical specialist's judgement, is done by a person on every case. AI covers the work between them. In Flow 2 every case stops twice for the Safety Specialist: **QC review** (the checks and the agents' answers are a proposal, shown pre-selected; the Safety Specialist signs the pass or sends the query, spec QC-05 to QC-07) and **narrative review** (the AI or template draft is pre-filled; the Safety Specialist edits and signs it, NAR-04). No query goes to the site without the Safety Specialist's signature. A signed pass is refused while a required check has failed, so a clear failure still always becomes a query, as before. Cases on disk with the earlier automated `qc.passed` or `narrative.approved` still replay. Why a person decides: [ADR 0001](adr/0001-ai-is-decision-support-at-quality-check.md). *The two stops become one by P-39* | User (2026-11-15, after talking to his manager) |
| P-40 | The Assistant: a guided chat in front of the workflow | *Superseded by P-56 (hidden), then P-58: the Agent in Slack replaces it and its code is deleted (step 32).* Everyone lands on an *Assistant* page in the app: a chat with starter buttons, slash actions (`/tasks`, `/status`, `/qc`, `/why`, `/import`) and plain questions. **Code answers** from the case records, quoting what the AI already wrote (labelled); it makes no API call, so it works with AI off, on replay or live and costs nothing. Every manual step is a button to its page; the Assistant never signs, submits, passes QC or sends a query (ADR 0001). Its one action is the data manager's import, recorded as that person. Updates on the person's cases appear in the chat as they happen. Chosen over LibreChat for Friday's demo: no new server, MongoDB or second AI path; the same tools can move behind an MCP server for LibreChat later ([chat-layer-plan.md](archive/chat-layer-plan.md)) | Demo review 2026-11-16; user (2026-11-17, option A) |
| P-39 | Narrative and AI Suggestion before the Quality Check | The dossier, the Narrative Draft and the AI Suggestion are all prepared before the Safety Specialist's Quality Check, so the specialist reviews documents, findings and narrative together at **one stop** and signs once: a pass signs the QC result and the edited Narrative together; a Site Query drops the draft (a new dossier version and draft follow the site's answer). The AI Suggestion (`qc_suggestion_v1`, every case) gives separate Findings: Required Documents missing and documents that would help (advisory), and a field-by-field match with the EDC (event term, onset, end, outcome, seriousness), each with reasoning and verified quotes. Code, not AI, derives the Suggested Outcome: query if a check failed or a gated Finding shows a mismatch; pass if every check passed and the event term and onset Findings are sure (doubt on end date, outcome or seriousness is shown but does not hold a pass back; decided 2026-11-17 when the recorded answers rated \"discharged home\" against \"Recovered\" at 0.60); none otherwise. A pass against an AI-found problem needs a reason. Queries go to the site only; a data-manager route is later. `event_match_v1` leaves QC; earlier cases still replay through `NARRATIVE_REVIEW`. Terms in `GLOSSARY.md`, rationale in ADR 0001 | Demo review, Nirav Darji and Nabin GC (2026-11-16) |
| P-41 | Flows 3 and 4 are built | Supersedes P-23's scope, on branch `flow3-4`. The full path: assignment, two blind reviews, comparison by code, Adjudicator 3 on the disputed fields, the committee, more data, outcome, export, close and re-adjudication. **Not built:** due dates, reminders and escalation (ASN-06, ADJ-11), specialty matching (ASN-04), declared conflicts beyond the site, unavailability (ASN-08), digests, per-study workflow variants (ADJ-14) | User (2026-11-17, Q1) |
| P-42 | People for Flows 3–4 | A CEC Coordinator (Tech Observer staff) and three Adjudicators, external clinicians at hospitals that are not study sites; one of them chairs the committee (`chair: true` in `users.yaml`). Fictional, password `demo` | User (Q2) |
| P-43 | Adjudication form | `data/config/DEMO01/forms/mi_v1.yaml`: event confirmed (exact), MI type 1–5 shown only if confirmed (exact), event date (±1 day), related to the study drug (exact), rationale (free text, not compared). A copy is stored in the case when the round starts, so the version is fixed for the round (ADJ-01). *Revised by P-66: the form is the study's published adjudication form from the form builder; the MI form is a library template* | User (Q3) |
| P-44 | Assignment | The runner assigns Adjudicators 1 and 2 by round-robin over the pool (rotated by the number of first assignments study-wide), never one whose `affiliated_sites` include the case's site (ASN-03, ACC-06). Adjudicator 3 is the next in rotation who is neither. The Coordinator can reassign an open review, with a reason (ASN-02, ASN-07). *Revised by P-65: the Data Manager assigns Adjudicators 1 and 2 by hand; Adjudicator 3 is still the next in rotation* | User (Q4) |
| P-45 | Blinding | An adjudicator sees only cases assigned to them and never another review's answers; Adjudicator 3 sees only the disputed fields, not the earlier answers (Q-04). Sites see nothing of Flows 3–4: no adjudicator names, events or e-mails (ACC-04). Shown, not enforced: roles are simulated | User (Q5) |
| P-46 | Drafts and signatures | A draft is saved for its author only; a reassigned review starts empty. A signed review never changes; signing is checked before anything is written | Spec ADJ-04, ASN-07 |
| P-47 | More data | An assigned adjudicator (in review) or the Coordinator (for the committee) asks, **signed**, so no query reaches a site without a person's signature (ADR 0001); the site gets a query with no names. The answer goes through Flow 1 and the Quality Check again (D-06), a new Flow 3 package is written, and both adjudicators review again; earlier signed reviews stay, superseded (Q-05). After the committee asked, the case returns to the committee (Q-06) | User (Q6) |
| P-48 | Committee | The meeting is held outside the tool and recorded by the Coordinator: date, attendees, summary, a decision per open field. Code checks the quorum (`adjudication.quorum`, with the Chair present); the **Chair signs** the consensus (ADJ-10, ADJ-12, Q-14) | User (Q7) |
| P-49 | No AI in Flows 3–4 | Adjudicators review the dossier and the narrative signed at the Quality Check; AI proposes nothing on the form (ADJ-03, ADR 0001). Code assigns, compares, derives and exports; people adjudicate and sign. *Revised by P-65: the Data Manager assigns, and the Chair signs off each outcome before export* | User (Q10) |
| P-50 | Outcome and export | Code derives each final value (agreed: Adjudicator 1's answer; resolved: Adjudicator 3's; committee: the signed consensus) and records the signed form, field and signature it came from, with the derivation version `outcome-v1` (OUT-01, OUT-02). *Related to the study drug = related* e-mails the pharmacovigilance mailbox in `study.yaml`, no clinical content (OUT-03, Q-07). The CSV goes to `exports/edc/`; a mock EDC checks its hash and acknowledges; only then the case closes and the Coordinator and Safety Specialist are told (OUT-04, OUT-06, OUT-07) | User (Q8) |
| P-51 | Re-adjudication | Only the Coordinator, signed, with a reason, on a closed case. Round n+1 with the same adjudicators (RDJ-06); nothing earlier changes; the old outcome shows as superseded and the new export says it is a correction (RDJ-01 to RDJ-04, Q-08) | User (Q9) |
| P-52 | Demo data for Flow 3 | The short demo stays. `tools/make_flow3_fixtures.py` writes `agree` and `disputed` answer sets (staged by the reset in `demo_uploads/flow3/`) and can sign a case's open reviews with them as the assigned demo adjudicators | User (Q12) |
| P-53 | Pages and the Assistant | New pages *Assignments* (Coordinator), *Adjudication* (an adjudicator's form) and *Committee* (Coordinator records, Chair signs); the Case record gains *Adjudication and outcome*. The Assistant lists the new roles' tasks and reports each Flow 3–4 step, blinded as P-45 | User (Q11) |
| P-54 | Slack | *Replaced by P-55; its Delivery Attempt records and parity report are kept.* An extra notification Channel next to the outbox and e-mail, opt-in through `NOTIFY_CHANNELS` (unset: as before). One demo channel through an incoming webhook (`SLACK_WEBHOOK_URL`, environment only), all templates, same content and link as e-mail. Delivery Attempts recorded per Channel; 3 tries, one per tick, 10 s timeout; a failure never blocks the workflow or e-mail. Becomes a default candidate only after 5 consecutive full demo runs with 0 failed Slack attempts and a clean `tools.notify_parity` report (ADR 0002). Branch `notify/slack` from `flow3-4` | User |
| P-55 | Slack app | Slack is where work starts; the app is where it is read and signed (ADR 0003, supersedes ADR 0002). Clinical Content never leaves the app (ADR 0004). A Bolt app over Socket Mode (`adjud/slack_app/`, its own process; `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`). One command `/adj` (`tasks`, `cases`, `status`, `import`, `pull`, `act-as`, `help`), replies visible only to the caller. App Home per role with Tasks and *Open in the app* buttons. Notices as DMs with an *Open in the app* button, replacing the webhook. Slack actions in a hash-chained `data/slack/actions.jsonl`. Demo: one Slack account Acting As each person. E-mail and every app screen stay. **Friday slice:** app and process, `act-as`/`tasks`/`cases`/`status`/`import`, App Home for every role with the data manager's import button, DMs, the actions log, fake-client tests, manifest, run sheet. **After Friday:** assignments table and Reassign form, `pull`, one-word suggested outcome on App Home, real Slack user mapping, the Assistant-retirement bar | User |
| P-56 | Slack replaces the Assistant | The Assistant page (P-40) is hidden: it leaves every menu and landing page, and each role lands on its own work page (data manager *AE import*, site *Documents*, Safety Specialist *Quality check*, CEC Coordinator *Assignments*, adjudicator *Adjudication*). Slack is where work starts; signatures and Clinical Content stay in the app, and every step Slack cannot do has *Open in the app* (ADR 0003, ADR 0004 unchanged). Slack gains the Safety Specialist's suggested outcome as one word (*pass*, *query* or *none*) on App Home and in `/adj status`, "N records are not a case" with *Open AE import* for the data manager, and `/adj pull`. `/qc` and `/why` have no Slack form: the AI Suggestion and the rules a record failed are Clinical Content, so Slack links to the page instead; plain-English questions are dropped. Live updates arrive only as Slack DMs; the e-mail pop-ups in the app stay. So the app never depends on Slack, each landing page opens with a plain *Your tasks* list built from the same Tasks as App Home. The Assistant's code and tests stay until ADR 0003's bar is met (3 consecutive full demo runs driven from Slack, `tools.notify_parity` clean after each); then it is deleted (step 30). *Revised by P-58: the Assistant is deleted without waiting for that bar, since the Agent in Slack replaces it; the rule that kept the AI Suggestion and failed rules out of Slack is replaced by ADR 0005's PHI line.* | User (2026-11-18) |
| P-57 | The Slack demo | *Its Out list and content rule are revised by P-58; the demo itself keeps working. P-60 extends it through Flows 3 and 4.* One case, DEMO01-0001, through Flows 1 and 2 and stopping at the adjudicators' Assignment (the start of Flow 3): the Data Manager imports from their App Home; the site user's DM asks for documents and opens the Documents page; the site user uploads, checks the redacted pages and signs in the app; the Safety Specialist's DMs open the Quality check page, where they sign once; the case is assigned to Adjudicators 1 and 2 and each gets a DM, and the demo ends there. Every DM also goes out as e-mail. Slack **guides**: each DM says what the recipient does next, in their Task's words, worked out when it is sent ("Nothing more for you on this case now." when nothing waits). The Assignment takes two runner passes after the Quality Check signature (the Flow 3 package, then the Assignment), so 10–20 s at the 10 s tick; measured 20.2 s live. With `scripts/slack-demo.sh` the demo runs in its own folder, `data/demo`, so `./data` is untouched; with Docker it uses `./data` of a fresh clone (the containers find the kit and config there). Either way it is reset as a whole: a case's hash-chained events, and the intake and Slack logs that name it, are never cut. **Out:** Slack Workflows and Agents (surfacing case details or narratives in Slack is Clinical Content, ADR 0004); uploading in Slack (later); Teams (needs IT approval). "No subject PHI in Slack" is the meeting's assumption, not an approval; the demo keeps the stricter Clinical Content rule (ADR 0004). Nirav runs it alone from `slack-demo-runbook.md` (removed with the Slack app in 5599a5c; in git history) | Meeting notes; user (2026-11-18) |
| P-58 | The Slack Agent | Slack stops only notifying and linking: everyone talks to one **Agent**, Claude in the Slack app's Messages tab with Slack's agent experience (manifest `features.agent_view`; events `message.im`, `app_home_opened` on the messages tab, `app_context_changed`, `agent_session_stopped`, `agent_session_title_changed`, `file_shared`; the session status is set to processing while the Agent works and back to active after it replies). Edits and bot messages are ignored, so each message gets one reply. Socket Mode stays. **Who:** the Agent acts as the person whose `slack_user_id` in `users.yaml` matches the Slack user, or as the current Acting As person (Q1); it sees exactly what that person sees in the app, enforced in its tools, not its prompt (Q5): a site only its own cases, adjudicators blind to each other, unredacted files only for the site that uploaded them. **Content:** anything without PHI may go to Slack; never anything from `documents/original/` or an unverified file (Q2, Q9, ADR 0005, superseding ADR 0004). This moves the line for Slack only: e-mail keeps case ID, task and link, no Clinical Content (P-29, P-50). Demo exception: with synthetic data a site may attach **original** documents in Slack to upload them; the original stays in Slack, which is recorded, and a delete is tried and its result recorded, never blocking the upload (Q8). Slack stands in for Teams; real data waits for Teams or a Slack plan with a BAA. **AI:** the Agent is Claude through `adjud/ai/gateway.py` only, with prompt `slack_agent_v1`, and its own mode (`ai.modes.slack_agent`, overridden by `ADJUD_AGENT_MODE`; default off) so it runs live while the Quality Check agents stay on replay and Flow 2 is identical every run; `ADJUD_AI_MODE` keeps its meaning for the other functions (Q3, Q14). Budget $100. Every call is logged and costed as before; calls about no case are saved under `data/ai/calls/`. **Tools by role (Q11):** data manager: waiting files, why a record is not a case, case status; acts: import, pull. Site: its cases, required documents, redaction results per file, query text; acts: uploads the files attached in the Conversation. Safety Specialist: Checks, the AI Suggestion, the Dossier summary, the Narrative Draft; acts: edits the Narrative Draft and drafts a Site Query, both unsigned and opening the Quality check page pre-filled. Everyone: their Tasks and case status from `Workspace.tasks` / `Workspace.status`. Flows 3–4 roles get Tasks and status only. **Signatures** never in Slack (Q4): every signed step gets *Open in the app*. **Notices become Conversations (Q12):** each DM notice starts a thread, and a reply in it reaches the Agent with that case as context; the notice keeps its buttons. **Site Query (Q13):** the Safety Specialist drafts it with the Agent and signs in the app (ADR 0001); the site's DM then carries the query text and the site answers by uploading files in that Conversation. **PHI gate (Q17):** every reply is checked before posting with the de-identification detectors (patterns, labels, NER, addresses, the case's known values); users' and sites' names are allowed; anything found holds the reply back with "That answer may contain identifiers; open it in the app." and *Open in the app*. **Records (Q18):** every turn goes to the hash-chained `data/slack/conversations.jsonl` (Slack user, person acted as, case, tools called, the reply or that it was held back); actions are ordinary case events as that person; `tools.verify_log` and the demo reset cover the log. **The Assistant is deleted (Q16).** **Demo channels:** one public Slack channel per character, named by role (`study.yaml: slack_character_channels`); anyone in it takes that person's part, simulated like Acting As; real use keeps one Slack account per person and the Messages tab (user, 2026-11-18). Demo scope: Flows 1 and 2 on Friday; the P-57 demo keeps working, and with Slack and AI off the whole workflow still runs from the app and e-mail | User (2026-11-18) |
| P-59 | Nirav's review of the demo | **The narrative in the Safety Specialist's notice:** the Slack notice *A quality check needs your review* carries the narrative as it stands (the Safety Specialist's latest unsigned edit, else the AI or template draft, labelled), so nobody has to ask the Agent for it; it passes the PHI gate first, and a held narrative is replaced by a line saying it is shown only in the app (ADR 0005). The e-mail is unchanged (no Clinical Content). **The narrative is kept:** each edit on the Quality check page is saved as an unsigned draft (`narrative.draft_edited`, `via: app`), so a refresh, a new tab from Slack or switching to the query keeps it; after a Site Query the next round starts from the Safety Specialist's latest narrative draft instead of a new AI draft; with no edit, and only the study template in the new round (no recorded AI answer for the site's new documents), it starts from the earlier round's AI draft, labelled, with a reminder that its dossier page references are to that round's dossier. The signature records what was carried as the draft it compares with (`carried_from_round`), so an unchanged carried narrative is not shown as the Safety Specialist's edit. The narrative box sits in the *Narrative* section above *Your decision* and stays there whatever is chosen (Nirav's second review: a box removed while *query* was chosen came back empty on *pass*). This replaces P-58's rule that drafts never carry over to a later round; a query draft still belongs to its round. One signature still covers the pass and the narrative (P-39). **Not done: building the dossier after the signature.** The QC agents and the narrative cite dossier pages, and their citations are verified against it before the review (P-37, P-39), so the dossier must exist first. Nirav called this optional; it stays as it is | Nirav's review, 2026-11-19 |
| P-60 | The demo runs through all four flows | The Slack demo (P-57) no longer stops at the Assignment: DEMO01-0001 goes on to the two reviews, Adjudicator 3, the committee, the Chair's consensus, the outcome, the export with the mock EDC's acknowledgement, and a re-adjudication (runbook steps 8 to 14). **Character channels** for everyone in it: `#cec-coordinator` (CEC Coordinator), `#adjudicator-3` (Adjudicator C) and `#pharmacovigilance` (the mailbox's notice of a related outcome; nobody to talk to there), as well as the five of P-58, so no Flows 3–4 notice waits for Acting As. The committee notice opens the Committee page; the Coordinator's Task *Record the committee meeting* ends once a meeting with quorum is recorded. `scripts/slack-demo.sh answers agree|disputed|related [CASE]` signs the open reviews with a prepared answer set in the demo's own folder; `related` shows the pharmacovigilance notice. Signing stays in the app (ADR 0003): the Agent gives Flows 3–4 people their notices, Tasks and status, not their signed steps. `tests/test_slack_demo.py::test_the_demo_case_runs_through_all_four_flows` runs the whole route | User (2026-11-20) |
| P-61 | A web app replaces the Streamlit screens | Nirav (11 Dec 2026): the demo "didn't look like a web app"; the next one is for the adjudication team and senior management, so it must look and behave like the final tool, before Christmas. **Option (b)**: a React app (`web/`: Vite, TypeScript, Mantine) over a thin FastAPI layer (`adjud/api/`), not a restyled Streamlit. The API calls the same workflow functions as the Streamlit pages, so the workflow, the store, the audit trail and Slack are unchanged; it is a fourth writer through `CaseStore` beside the Streamlit UI, the runner and the Slack app. **Sign-in** is a demo form: choose a synthetic person, password `demo`; it refuses to start with `APP_ENV=production` (IT's single sign-on, Entra ID, comes later). Sign-out ends the session; signing re-enters the password in a dialog that says what the signature means. **Access** is decided in the API, not the screen: every case route goes through `Workspace.cases` (a site sees its own cases, an adjudicator only assigned ones), only the site writes its documents, only redacted output is ever served, and the JSON a site gets carries no Flows 3–4 state, events or names (`adjud/timeline.py`, shared with the Streamlit record). Roles are still simulated. **Screens:** My tasks (Slack's Tasks), Cases with filters, one case screen with the cover sheet, the rail, the next step and tabs per role (Documents, Quality check, My review, Assignments, Committee, Outcome, Case record), and AE import. Old links (`/documents?role=…&case=…`) open the same step, so Slack and e-mail keep working; Docker Compose points `APP_BASE_URL` at the web app (`:8000`). Streamlit stays on `:8501` as a fallback until the web app has been through a demo. No paid service: it runs in Docker on the presenter's machine | Nirav, 11 Dec 2026; user (option b, 11 Dec 2026) |
| P-62 | AE form builder | Nirav (11 Dec 2026): the team first needs to build each study's AE form, filled from the EDC, from a form library. **The Study Administrator returns** (partly reversing P-25) to build and publish forms only; it sees no case. The Data Manager fills a case's form; the Safety Specialist and CEC Coordinator read it. Published versions never change; a case keeps the version it was first submitted with (a copy in the case, as P-43). Design and the assumptions to check against Nirav's sample forms: [form-builder.md](form-builder.md) | Nirav, user |
| P-63 | Teams and Outlook replace Slack for notices | Nirav (14 Dec 2026): the Slack trial ends around 17 Dec; notices move to Microsoft Teams, with e-mail through Outlook. **One Notifier, one adapter per Channel** (`adjud/notifier.py`): `console` (notices in `outbox/console.log` and the runner log; the default, so the demo runs with nothing set up), `email` over SMTP, Microsoft Graph `sendMail` from a shared mailbox, or a Power Automate flow, `teams` through a Workflows webhook (Office 365 Connectors were retired in May 2026), and `slack`, only when listed. `NOTIFY_CHANNELS` chooses; settings come from the environment. **One composer** (`adjud/message.py`) writes every notice for every Channel except Slack's richer DM (ADR 0005): case ID, task and link, no clinical content. Everyone keeps a link to their own page; a link to a page that shows the Narrative (the Quality Check) goes only to a Safety Specialist, in Slack too (user, 15 Dec 2026, over the IT doc's stricter "case ID only"). Failures are Delivery Attempts as before (P-54). Options, IT asks and the test plan: [teams-outlook-requirements.md](teams-outlook-requirements.md) | Nirav, user |
| P-64 | The site reviews each redaction with its original text | Nirav (14 Dec 2026): the site must see what each redaction hides, its type and where it is, and keep or remove it. **The site sees the text; no one else does.** The text is never stored: the de-identification report keeps only masked text and offsets, and `adjud/redaction_review.py` reads the text again from the original file on request (text layer, or the same OCR for scanned pages and images), only through the site-only `GET/POST /cases/{id}/documents/{name}/redactions` (a test proves every other role is refused). A decision is a `redactions.reviewed` event with ids, types, places and the reason, never the text; removing a redaction needs a reason and goes through the existing `redactions.changed`, so the file is de-identified and verified again. The de-identification code is unchanged. The same review brought a compact type and spacing scale, the case ID as each case's heading with status and study, the AE form data in a grid, and a files panel on case screens. Screenshots in [screenshots/clinical-ui/](archive/screenshots/clinical-ui/) | Nirav |
| P-65 | Assignment by hand, the Chair's sign-off, the Database Programmer | Nirav (14 Dec 2026). **Assignment:** a first round's Adjudicators 1 and 2 are chosen by the Data Manager (the Safety Specialist too where `adjudication.safety_specialist_assigns` is on), each choice and removal an event, and the reviews start, with the notices, only when two are chosen; never from the case's site, never the same person twice. More data and re-adjudication keep the same people automatically; Adjudicator 3 is still chosen by code; the Coordinator still reassigns open reviews. Supersedes P-44's round-robin for Adjudicators 1 and 2. **Sign-off:** every outcome waits in `OUTCOME` for the committee Chair (`chair: true`), and only the Chair, to sign the outcome file as derived (`outcome.signed`); derivation, the PV e-mail and the export follow it. Others read it. **Database Programmer:** a role with exactly the Study Administrator's access, both from `adjud/roles.py`. Where these depart from ASN-01, ASN-02, ADJ-09 and OUT-01 to OUT-04: [spec-differences-2026-12-14.md](spec-differences-2026-12-14.md) | Nirav, 14 Dec 2026 |
| P-66 | Adjudication and safety assessment forms from the form builder | Nirav (14 Dec 2026). The adjudicators' questions come only from the study's published **adjudication form**, built in the form builder by the Database Programmer or Study Administrator; the config file `forms/mi_v1.yaml` is removed. A form has a kind (AE, adjudication, safety assessment) fixed at creation, and a study uses the form of each kind published most recently. Adjudication fields carry a comparator and an optional `show_if`; publishing refuses anything code cannot compare, any field filled from case data (ADJ-03), and a form without the study's pharmacovigilance answer. A round copies the form (ADJ-01, as P-43) and pins the case's AE form as last submitted, which adjudicators read read-only on their review (reversing form-builder.md A6). The demo reset publishes synthetic templates until the real forms arrive. No AI in Flows 3–4 (P-49 unchanged). Design and assumptions to confirm: [adjudication-forms.md](adjudication-forms.md) | Nirav, 14 Dec 2026 |
| P-67 | One platform, many studies | Nirav (14 Dec 2026) asked for one link per study or one platform where an administrator creates studies and gives people roles per study; he prefers the platform for dashboards per study. Compared in [study-setup-options.md](study-setup-options.md); **the platform**. A **study register** (`data/studies/studies.jsonl`, hash-chained) records each study (code, name, protocol number, sponsor, status, the study its settings were copied from) and each member's role in it (a site user's site, an adjudicator who chairs); every creation and membership change is an entry (AUD-03). People stay in `users.yaml`; their role comes from their membership, so a person can hold a different role in each study (production requirements §4). Each study's store lists and opens only its cases, and every list, task, notice, signature, import queue and runner step is built on it (USR-01). After sign-in a person in several studies chooses one on *Your studies*, which shows their role, open tasks and cases by status in each. Who may create a study: a Study Administrator or Database Programmer of any study (assumption for Nirav). A new study copies another's settings folder; settings are shown, not edited, in the app (CFG-01). A data folder from before is recorded as the Demo Study at the first start; no case changes. The Slack app and the Streamlit fallback stay on the Demo Study | Nirav (14 Dec 2026); user (16 Dec 2026) |
| P-68 | The Data Manager's dashboard | Nirav (16 Dec 2026): the Data Manager "drives everything" in a study and needs a dashboard of how many cases there are and which stage each is at, with charts; *Your studies* (P-67) is not it. **Only the Data Manager** opens it (the menu, and 403 from the API for every other role, the set-up roles included), over the studies where they are the Data Manager, one or all. Headline counts (total, open, awaiting safety assessment, adjudication required, awaiting adjudicator, pending signature, signed, reviewed not adjudicated), cases by stage (each case in exactly one of nine stages), cases created and closed as running totals, cases stuck longer than a chosen number of days with links, and each adjudicator's open reviews (counts only, RPT-03). Every number is replayed from the case logs, defined once in `adjud/dashboard.py`. "Awaiting safety assessment" is the Safety Specialist's Quality Check, as no separate safety assessment step exists yet; "reviewed, not adjudicated" stays 0 until a study's flow lets a case close without adjudication. Charts: Mantine's chart package (recharts), loaded only with the dashboard. Part of RPT-01 | Nirav, 16 Dec 2026 |
| P-69 | Each study set up in the app, versioned | Devashish (December 2026): the Database Programmer sets up and changes a study's whole flow from the app's screens, without code. This **reverses P-67's "settings shown, not edited"** for five sections: qualification rules, flow steps (the Chair's signature and "adjudication required?" can be switched; the safety assessment and adjudication cannot; the order is fixed), adjudicator assignment (by hand by the chosen roles, round-robin, fewest open reviews, by rule, by site or country pool; always two per case; never an adjudicator from the case's site), AI governance (on or off, calls and tokens a month for the study and each person; off or 0 means no call in any mode, the manual path, and a logged block) and EDC integration (synthetic adapter or a stub, environment variable names only, field mapping, on demand, every N minutes, daily or by webhook). Edited as a draft and published as a version with a reason by the Study Administrator or Database Programmer; every member reads the version in force. Each version and change is an entry in a hash-chained log per study (`data/studies/<STUDY>/config.jsonl`). A case keeps the version it was created on unless the Database Programmer moves it, with a reason, audited on the case and in the log (CFG-02, except its second approver: open question). Before a first version a study runs on its folder, unchanged. A case from any source is checked against the AE form's fields (missing or extra). Details and open questions: [study-configuration.md](study-configuration.md) | Devashish, December 2026 |
| P-70 | Nirav's open questions answered by assumption | Devashish (18 Dec 2026): build on best guesses instead of waiting. Where the specification speaks it decides: a configuration version needs **a second person's approval and an effective date** (CFG-02), the **CEC Coordinator** may assign by hand (ASN-02), two adjudicators stay (ADJ-14 allows one or two). Where it is silent, today's behaviour stays (whose AI limit, replay counted, AI mode from the server, no re-test of old records, fixed step order, no limit on moving cases). Two further guesses: the Safety Specialist **fills the safety assessment form** at the Quality Check stop under the same signature (P-66), and a case the "adjudication required?" rules say needs no adjudication **waits for the Safety Specialist's signature** to close (P-37) instead of closing by code. The dashboard tiles mean what P-68 says; every Teams notice goes to the one shared channel. Each assumption is listed for Nirav to overturn in [study-configuration.md](study-configuration.md) §6 | Devashish, 18 Dec 2026 (assumed, pending Nirav) |
| P-71 | The Agent in Teams | Devashish (18 Dec 2026): assume a Teams app can be installed in the demo tenant and build the Slack Agent's conversation in Teams now. The same Agent, tools, PHI gate and unsigned-steps-only rule; each chat or channel acts for the person named by **act as** (one account plays every role, so roles and blinding are shown, not enforced); Socket Mode (preview) so no public address; no files; its own AI function `teams_agent` and logs under `data/teams/`. [ADR 0011](adr/0011-the-agent-in-teams-acts-as-a-person-named-in-the-chat.md) | Devashish, 18 Dec 2026 |
| P-72 | The Streamlit fallback removed; the demo prepared for its final run | Devashish (22 Dec 2026): review the codebase for the final demo and deployment, remove the Streamlit UI if nothing depends on it, keep Slack's code but leave it out of the checks, leave the Teams work as it is. Deployment means the Docker Compose demo; the AWS layout stays on hold. Nothing in production imported the Streamlit UI, so it, its tests and its two dependencies went; its three backend checks became API or plain tests | Devashish, 22 Dec 2026 |
| P-73 | Slack removed; Teams notices to each person's chat | Devashish (22 Dec 2026): remove every part of Slack, keeping or moving what the Agent in Teams and the app need; send notices as the bot to each person's own chat. The shared parts move to `adjud/agent/` (Tasks and cases, role tools, PHI gate). When the bot is registered, each card goes to every chat bound to its person with **act as**, which now records the chat's Teams address; anyone else's goes to the Workflows webhook. Old Slack records stay as history: still named in the timeline and still verified. [ADR 0012](adr/0012-teams-replaces-slack.md) |
| P-74 | Admin and Database Programmer split (replaced by P-75) | Nirav Darji (30 Dec 2026): rename the Study Administrator **Admin**, the tool's administrator for user profiles and assigning roles; the **Database Programmer** is the study admin, who gives access to studies and manages them. This replaces P-65's shared access. **Admin:** a *People* screen with everyone's name and e-mail (edited, never created; the password stays) and their role in every study, across the tool, so the Admin need not be a member of a study to change a role there; also approves or rejects a configuration version (CFG-02), so a study with one Database Programmer still has a second approver. No forms, no study creation, no study details or members. **Database Programmer:** creates studies, adds and removes members (choosing their first role), edits details and configuration, builds forms, approves another's version. Profile changes are `person.updated` entries in the hash-chained study register, applied over `users.yaml`, which is never written. The role id stays `study_admin` so existing registers replay. Access in `adjud/roles.py` |
| P-75 | Access levels, the tool Admin and reports | Nirav Darji (30 Dec 2026), replacing P-74. **Access levels**, given by the Admin to each person: *study manager* (creates studies, edits their details), *study editor* (works inside a study), *viewer* (reads and downloads only). The level caps the study role, server-side: one gate on every API router refuses every change to a viewer, and the Agent gives a viewer no acting tool. **Admin**: a flag on the person (`tool_admin`), in no study: adds people (they sign in with the demo password), edits name, e-mail and access level, sees every study with its status and members; gives no study role, opens no Study configuration, has no Study forms. The old `study_admin` role replays but grants nothing and makes no one a member. **Database Programmer**: the only one who adds people to a study and gives or changes their role and site; Study configuration, reading included, is theirs only, and a second Database Programmer approves a version (CFG-02). **Navigation**: the Data Manager's Dashboard first; Reports for every role. **Reports** (docs/reports.md): thirteen `.xlsx` reports, `<Study>_<Report Name>_yyyy-MM-dd.xlsx`, headers as specified, labels not codes, one date format; each holds only what the role sees; every download is in the hash-chained `data/reports/downloads.jsonl`. User Timing is not built: no task start, end or inactivity is recorded. Override and comment columns stay empty: the tool has neither. The role-by-report matrix was not checked against the UAT workbook's "Rights and Roles testing" sheet, which was not available |

## 5. How we work

- One step at a time, in order. Each step lists deliverables and **done when**. A step is done only when its criteria pass on a clean checkout.
- A branch per step; commit and push after every file edited; merge to `main` when the step is done (see [AGENTS.md](../AGENTS.md)).
- After every step run our tests and the whole Flow 1 kit.
- Tests never call an AI API. Synthetic data only.

---

## 6. Steps

### Steps 0–7 — Flow 1 ✅

Storage, intake, de-identification (text PDFs, spreadsheets, scans), site review and signing, handoff, the redesigned UI, demo hardening. Kit 53/53; every image variant beats the oracle. Details are in git history (`docs/plan-mvp-flow-one.md` before this plan).

### Step 8 — Scope and documents

- [x] This plan; Flow 1 spec, plan and test-case documents removed; AGENTS.md, CLAUDE.md, README and code references updated

### Step 9 — Data manager role (P-25) ✅

- [x] `data_manager` role and a demo user in `users.yaml`; `study_admin` removed
- [x] AE import, manual entry and "Import queued files" only for the data manager; UI tests updated
- [x] Kit tests still green (the kit's own `users.yaml` is not ours and is not changed)

**Done when:** only the data manager sees the import controls, and every test passes.

### Step 10 — E-mail notifications (P-29) ✅

- [x] `adjud/mailer.py`: send each queued notification by SMTP when configured; record `notification.sent` or `notification.failed` (no retry storm: one attempt per runner tick, at most 3)
- [x] User e-mail addresses in `users.yaml`; `.env.example` lists the SMTP variable names
- [x] Fix the notification link (`/review` → `/documents` or `/record`)
- [x] Tests with a fake SMTP server; one manual send to Mailpit or Outlook

**Done when:** creating a case sends the site an e-mail with only the case ID, task and link.

**Result:** 11 e-mails delivered to Mailpit from one runner pass. E-mail links name the case, not the person, so a `role=site&case=…` link now opens the case as a user of the case's own site.

### Step 11 — Draw a box (P-30) ✅

- [x] Drag a box on the page preview; it is shown before it is applied
- [x] `redactions.changed` carries `boxes: [{file, page, rect}]` in PDF coordinates; the re-run applies them (text pages: redaction annotation; image pages: black out pixels) and verification re-runs
- [x] Boxes from earlier runs are kept on later runs, like added terms
- [x] Tests: a box over text removes it from the text layer; a box on a scan removes the pixels

**Done when:** the site can cover a handwritten name on a scan and still sign.

**Result:** `streamlit-image-coordinates` does not work with Streamlit 1.67, so the preview is a Plotly chart with Streamlit's own box selection (`ui/boxdraw.py`). Checked in a real browser: drag, button, event with page fractions, re-run. Boxes cannot be removed yet; a wrong box needs the file uploaded again.

### Step 12 — AI foundation (P-26 to P-28) ✅

- [x] `adjud/ai/gateway.py`: the only module that imports the Anthropic SDK; modes `off` / `replay` / `live`; pinned model from `study.yaml`; tool-use loop so agents call local tools
- [x] `adjud/ai/tools.py`: the local tools agents may call (read page text, OCR a page, look up EDC fields, list case documents, *propose* a finding or decision). No tool writes a transition
- [x] Prompts as versioned files in `adjud/ai/prompts/`; a JSON schema per function; up to 2 retries, then continue without AI and say so
- [x] Every call saved to `cases/<id>/ai/` (function, mode, model, prompt version, input hash, output, valid, tokens, cost, latency), failures included; usage ledger `data/ai/usage.jsonl`; budget cap
- [x] `adjud/ai/gates.py`: the code gate (schema, citations, confidence, deterministic checks) → transition or exception task
- [x] Replay fixtures labelled `simulated` until real outputs are recorded; the UI shows "Simulated AI" or "AI" on every agent result
- [x] UI: an "AI activity" panel on the case record (what each agent did, its gate result, its cost); a study-wide usage and cost view

**Done when:** a dummy agent function runs end to end in replay mode through a gate, and with AI off the workflow is unchanged.

**Result:** the first real function, document type (AI-2), runs through the gateway in all three modes, tested with a scripted fake client (tool loop, schema retries, refusal, budget cap, records, chained ledger) and checked against the installed SDK's request types. The gateway uses a manual tool loop rather than the beta tool runner, so replay and off modes and the per-call record share one path. Pinned: `anthropic==1.17.0`. Not yet wired into the workflow; that is step 15. Not run against the live API: no key yet.

### Step 13 — Flow 2 workflow ✅

- [x] States after `SUBMITTED`: `QC_CHECKS` (auto) → `QC_REVIEW` (exception only) / `QUERY_OPEN` (back to the site) → `NARRATIVE` (auto) → `NARRATIVE_REVIEW` (exception only) → `READY_FOR_ADJUDICATION`. Withdrawal stays out of scope
- [x] Flow 2 reads only `handoff/flow2_manifest.json` (the Flow 1 contract does not change)
- [x] `QUERY_OPEN` → new upload → `DEIDENTIFYING`: more documents go through Flow 1 again
- [x] Rebuild and verify tools cover the new states

- [x] Safety Specialist actions, signed: pass the QC, send a query (reason codes + message), complete and sign the narrative (template draft from the EDC record); a "Quality check" page for them; the site sees the query and can upload again

**Done when:** a submitted case moves through every Flow 2 state with AI off, people handling every judgement step.

**Result:** `tests/test_flow2.py` runs the whole path, including a query that sends the case back through Flow 1 (upload, de-identification, signature, `flow2_manifest_v2.json`) before QC passes and the narrative is signed. Each resubmission gets a new manifest version, so a handed-off manifest is never overwritten. The QC round has no checks yet (step 14), so it always asks the Safety Specialist.

### Step 14 — QC checks: deterministic layer (QC-01, QC-02, P-32) ✅

- [x] `tools/make_flow2_fixtures.py`: seeded synthetic cases for QC (complete, missing document, wrong patient, different event, unreadable page), built from the kit's documents and Faker; never edits the kit
- [x] `data/config/DEMO01/document_checklist.yaml`: required documents per event type
- [x] Checks: required documents present, every file readable with page counts, no residual PHI, subject ID and onset date found, **same patient across documents**, event term and dates match the EDC
- [x] Results written as `qc/checks_v<n>.json` with an event; a failed required check opens a query to the site automatically, with reason codes

**Done when:** each Flow 2 fixture gets the expected check results with AI off.

**Result:** all five fixtures get their expected decision (`tests/test_qc.py`). On the kit's own cases: AE-001, -002, -003 and -007 pass with nobody involved; AE-005 and AE-006 each have a letter without a recognisable title, so they go to review (the QC agent's job in step 15). A first version typed documents by the first keyword anywhere on the page and mistyped two kit letters ("Catheter Laboratory" in a letterhead); types now come only from title lines and whole words. The same-patient comparison runs during de-identification and stores only verdicts; no false conflict on the corpus. The de-identification gate still passes.

### Step 15 — QC agent (AI-2, document–event match) ✅

- [x] Agent functions: document type (AI-2) for documents without a recognisable title; event match ("do these documents describe this AE?") with quotes. AI-3 (field-by-field EDC consistency) is left out: the event match covers what QC needs from it
- [x] Gate: valid answer, confidence ≥ threshold, every quote found on its page, the type on the study's list, the verdict not "unclear" → the answer fills in the unknown check, and the round then passes or queries the site with actor `agent:qc`; otherwise the gate's reasons go to the Safety Specialist (`ai.gate` event each time)
- [x] Safety Specialist exception page: the agent's proposals with their source (AI / Simulated AI) and whether code accepted them, override with reason, sign pass or fail
- [x] Simulated replays for every agent input of the demo cases (`tools/simulate_ai.py`, three answers); `ADJUD_AI_MODE=replay` switches a demo to them without editing config

**Done when:** in replay mode the complete case passes QC with no person involved, and each faulty case ends in the right exception or query.

**Result:** in replay mode the agent types kit AE-005's GP summary letter (the case then passes with nobody involved) and AE-006's clinic letter (the case gets a query for the missing discharge summary and ECG), and spots that the "different event" fixture is a hip fracture (query `wrong_event`). A doctored answer whose quote is not on the page is refused by the gate and goes to the Safety Specialist. The complete fixture needs no agent at all.

### Step 16 — Dossier (QC-04, QC-08) ✅

- [x] Dossier PDF: cover, EDC summary, prior similar events, redacted documents in checklist order, bookmarks, subject ID on every page; hashed and versioned
- [x] Locked once QC passes; later changes only through a new version

**Done when:** every passed case has a hashed dossier and changing a file afterwards is refused.

**Result:** `adjud/dossier.py` builds `dossier/dossier_v<n>.pdf` at the start of the narrative step, once per passed QC round, from the manifest only, with a page map (which document starts where) for the narrative agent to cite. Documents are already locked by the workflow after signing; the dossier file is never overwritten, and editing it is caught by `verify_log` (tested). Download on the Quality check page.

### Step 17 — Narrative agent (AI-4, NAR-01 to NAR-06) ✅

- [x] Agent drafts a facts-only narrative; every sentence cites a dossier page or EDC field; code checks every citation
- [x] Gate: all citations verified, no forbidden wording (diagnosis, causality, adjudication, blinded fields) → `narrative.approved` by `agent:narrative`; otherwise `NARRATIVE_REVIEW` for the Safety Specialist (editor, AI text labelled, edits tracked, sign)
- [x] AI off: the template is filled from EDC fields and goes to `NARRATIVE_REVIEW`

**Done when:** in replay mode a complete case reaches a frozen, cited narrative with no person involved.

**Result:** the agent reads the dossier through a `read_dossier_page` tool and returns statements, each with a dossier page and a quote. The gate checks every quote on its page, a minimum number of statements, and the study's forbidden-wording list in `study.yaml` (cause, relatedness, adjudication, allocation). In replay mode five of the six kit cases and the complete fixture reach `READY_FOR_ADJUDICATION` with only the site's people in the audit trail; AE-006 waits on its query. The simulated narratives are mechanical (EDC facts plus one statement per document, from each case's own dossier) and labelled "Simulated AI"; real ones come with the key (step 22).

### Step 18 — Handoff to Flow 3 ✅

- [x] `READY_FOR_ADJUDICATION` writes `handoff/flow3_manifest.json`: dossier, narrative, QC results, with hashes
- [x] E-mail to the Safety Specialist: "Case ready for adjudication" (and the existing "Documents received")

**Done when:** the Flow 3 manifest verifies and contains nothing from `documents/original/`.

**Result:** the runner writes `handoff/flow3_manifest.json` once per case (dossier with its page map, narrative with who approved it and whether the AI was simulated, QC results, the Flow 2 manifest, each with its hash) and notifies the Safety Specialist. Shown on the case record.

### Step 19 — Per-case folder and ZIP upload (P-31) ✅

- [x] Runner creates `uploads/<case-id>/` on case creation (under `ADJUD_UPLOAD_DIR` when set); the e-mail names the folder
- [x] A ZIP in the folder is imported once it is complete (size stable, archive valid); its files go through `upload()` exactly as UI uploads do; the ZIP is moved to `processed/`
- [x] Rejected ZIPs (corrupt, encrypted, nested archives, path traversal) get a reason and a notification
- [x] Tests (`tests/test_upload_folder.py`), including `ADJUD_UPLOAD_DIR` pointing elsewhere
- [ ] Manual run with the folder inside a real OneDrive-synced directory (left to the presenter: it syncs files to their account)

**Done when:** dropping one ZIP takes a case from "documents requested" to site review with nobody opening the UI.

**Result:** done and tested, except the real OneDrive run. A ZIP is taken once its size and time stamp have not changed for one runner tick (about 10 s). Folders exist for cases waiting for documents or answering a query; the e-mails for those tasks name the folder. `runner --once` makes one pass, so it never takes a ZIP it has just seen.

### Step 20 — AI-1: AI finds PHI on scans and images ✅

- [x] Agent looks at page images and *adds* findings (never removes); its findings go through the same redaction and verification
- [x] Synthetic data only; off unless `functions.phi_detection` is switched on
- [ ] `tools.deid_check` with AI off vs on: moved to step 22, because it needs live calls (ask first: more than ~10). Simulated AI-1 answers on the scored corpus would make the recall figures meaningless, so none are written

**Done when:** replay shows AI-1 findings redacted and verified; the live comparison waits for the key.

**Result:** on every OCR'd page the agent gets the unredacted page image (downscaled, its hash in the input) and returns strings with categories; each is located in the page's OCR text, blacked out with detector `ai`, and passed to verification as a term that must be gone. An identifier OCR cannot place becomes a warning for the site. Tested with a scripted client: a made-up name no rule catches is removed from a scan.

### Step 21 — "Pull data from EDC" tab (P-34, optional) ✅

- [x] A button on the import page that exports the mock EDC's AE table (without its `H-` history records, set in `study.yaml`) into the queue and imports it, labelled as a demo stand-in; pulling again only adds or updates

### Step 22 — Go live with the API key ✅

- [x] Key in the environment only (`.env`, gitignored; `ADJUD_AI_MODE=live`); prices checked ($0.10 / $0.50 per MTok, Haiku 5.5); budget cap $1 while testing on a personal key
- [x] Record real outputs for every fixture and replace the simulated replays; measure cost per case and repeatability (5 runs per function): `tools.ai_eval --runs 5 --record`
- [x] `tools.deid_check` with AI-1 off vs on, live (`--ai`)
- [x] Re-run the full demo live; report cost (each `ai_eval` run is the full demo: 6 kit cases and 5 Flow 2 scenarios)

**Done when:** the full Flows 1+2 demo runs live with measured cost per case.

**Result** (2026-11-09, `claude-haiku-5-5`, 5 live runs, `data/metrics/ai_eval/`):

- 40 agent calls, all schema-valid; total $0.072, about $0.014 per full demo run. Mean cost per case: $0.001–0.004 (narrative ≈ $0.0025, 14 s median; document type $0.0006, 3 s; event match $0.0009, 5 s).
- Outcomes as expected in 5/5 runs for every case except kit AE-005: the agent types its poor-quality GP letter as a discharge summary but with confidence 0.55–0.60 in every run, so the gate sends it to the Safety Specialist (the simulated answer had assumed 0.86). The answer itself is consistent; the gate does its job. With the citation fix below, 4 of 6 kit cases reach adjudication with only the site's signature (AE-005 to review, AE-006 queried for missing documents).
- Found by the evaluation and fixed: narrative quotes from **scanned** documents always failed the citation gate, because the dossier footer gave the image-only page a text layer and its OCR text was never read (AE-002 in 5/5 runs, AE-007 in 2/5). Dossier pages now carry their source page's text; re-checked, citation failures on the 25 live narratives fall from 7 to 0.
- Repeatability: document type and event verdicts identical in 5/5 runs. Narrative wording varies run to run (expected); gate outcome now identical once the fix applies.
- AI-1 (7 scanned pages, $0.0039): identical scores to AI off, because the rule-based detectors already remove 100% on every scan variant; the agent found the same identifiers (including on the German letter) and flagged no clinical content. It adds a second, independent reader rather than measurable recall on this corpus.

**Result on Opus** (2026-11-12, `claude-opus-5-5`, company key and workspace, 5 live runs, `data/metrics/ai_eval/`; replays re-recorded from these answers, Haiku's removed):

- 40 agent calls, all schema-valid; total $1.48, about $0.30 per full demo run. Mean cost per case $0.02–0.06 (narrative ≈ $0.046, 10 s median; document type $0.018, 4 s; event match $0.028, 8 s).
- Narratives: 25 of 25 pass the citation gate (Haiku: 18 of 25 before the fix).
- Outcomes as expected in 5/5 runs except kit AE-005 (document type confidence 0.6–0.7, so the Safety Specialist reviews, as with Haiku) and the `different_event` fixture in 1 of 5 runs (event-match confidence 0.75: to the Safety Specialist rather than an automatic query). 4 of 6 kit cases reach adjudication with only the site's signature.
- Repeatability: no inconsistent verdicts across the 5 runs. Spending cap raised to $10 for the company key.

- Limitation seen in the first live narrative: the gate checks that each quote is on its page, not that the quote supports every fact in the statement (a statement may add a second value from the same page). Open: tighten (one quote per fact, or numbers in the statement must appear in its quote).

### Step 23 — Process document and demo ✅ (live rehearsal outstanding)

- [x] `docs/process.md`: each step with trigger, component, who or what does it, and where AI and the API are used
- [x] Demo script for Flows 1+2 (README) and an automated rehearsal in replay mode (`tests/test_demo_script.py`)
- [ ] Live rehearsal by the presenter

**Result:** screenshots of every page, including the Quality check page and the eight-step rail, at desktop and phone width (`tools/screenshots.py`, now in replay mode). They showed one misleading message, "AI is off" in replay mode when no answer was recorded; fallbacks now give the gateway's own reason.

### Step 24 — Safety Specialist signs every case (P-37) ✅

- [x] Plan: P-37 recorded, §2 rewritten
- [x] QC: the round's outcome (pass, query or unclear) is stored as a proposal; the case always goes to `QC_REVIEW`; no unsigned query; no signed pass while a required check has failed
- [x] Narrative: the AI draft (gate result shown) or the template always goes to `NARRATIVE_REVIEW`
- [x] Quality check page: decision and query reasons pre-selected from the proposal; wording says what the AI did, not that it decided
- [x] Tests, fixtures' expected proposals, `tools.ai_eval`, docs (AGENTS.md, CLAUDE.md, process, demo guide, README) updated

**Done when:** in replay mode no case reaches `READY_FOR_ADJUDICATION` without `qc.signed_pass` and `narrative.signed`, every `query.opened` carries a signature, and the full kit and test suite pass.

**Result** (2026-11-15): every QC round now ends at QC review with a proposal; queries carry the Safety Specialist's signature; a check failed in code cannot be signed as passed; every narrative is signed by a person, and a signed AI draft keeps its simulated label. The replay demo reaches adjudication with three signatures (site, QC, narrative). The recorded agent answers still match, because the agents' inputs did not change. Full test suite and kit green; the 11 cases already on disk rebuild unchanged.

### Step 25 — One Quality Check with the narrative and the AI Suggestion (P-39)

- [x] Decisions: P-39, ADR 0001, `GLOSSARY.md`
- [x] Workflow: dossier and Narrative Draft built before QC review; one signed pass covers QC and the Narrative
- [x] `qc_suggestion_v1`: Findings with reasoning and quotes, gated in code; Suggested Outcome derived in code
- [x] Quality check page: findings, suggested outcome, narrative editor, one signature; Case record shows the Narrative Edit
- [x] Stored answers and tests: clean pass, more documents, mismatch, not sure
- [x] Docs: process, demo guide, README, screenshots

**Done when:** in replay mode every case stops once for the Safety Specialist with the narrative and the AI Suggestion on screen, no case reaches `READY_FOR_ADJUDICATION` without one signature covering QC and the narrative, the four suggestion scenarios have tests, and the full kit and test suite pass.

**Result** (2026-11-17): the QC round now builds the dossier, gets the AI Suggestion (`qc_suggestion_v1`) and drafts the narrative before the Safety Specialist looks; one `quality_check.signed` covers the pass and the narrative as edited, and the Case record shows the Narrative Edit. Live answers recorded with `tools.record_ai` ($0.89 in all, over three recordings: keying on the documents' text hash first broke between runs, then broke again when the site edited a redaction, so the AI Suggestion is now keyed on the documents' names and types, as the narrative is, and its quotes are still checked against the real text): AE-001 and `complete` → suggested pass, AE-006 → query (discharge summary and ECG missing; lab results would help), `different_event` → query (onset 02/11/2025 against 2026-03-14), AE-005 → none (event term and onset not sure). The recorded answers rated "discharged home" against "Recovered" at 0.60, so only the event term and onset must be sure for a suggested pass (recorded in P-39). Full test suite and the kit (53) green; `verify_log` and `rebuild_state --check` clean. Cases from before P-39 still replay; one waiting at QC review from before P-39 cannot be signed and needs a demo reset.

### Step 26 — The Assistant (P-40) ✅

- [x] Decision P-40 and [chat-layer-plan.md](archive/chat-layer-plan.md) (option A)
- [x] `ui/assistant.py`: tasks per role and site, case status, quality-check summary, eligibility reasons, the data manager's import, live updates; buttons to the page for each manual step
- [x] Assistant page, the first page for every role; tests (`tests/test_assistant.py`)
- [x] Run sheet scenes

**Done when:** each role lands on the Assistant, sees only its own cases, can import (data manager only), ask why a record is not a case, get the quality-check summary, and reach every manual step by a button; nothing is signed from the chat; full suite and kit pass.

### Step 27 — Flows 3 and 4 (P-41 to P-53) ✅

- [x] States, transitions and notifications for Flows 3–4 (`adjud/workflow.py`, `adjud/notify.py`; e-mail to one person or a mailbox)
- [x] The form and its comparators (`adjud/forms.py`, `forms/mi_v1.yaml`)
- [x] Flow 3 (`adjud/flow3.py`): assignment, drafts, signed reviews, comparison, Adjudicator 3, more data, reassignment, committee meeting and the Chair's consensus
- [x] Flow 4 (`adjud/flow4.py`): outcome with provenance, pharmacovigilance e-mail, CSV export, mock EDC acknowledgement, close, re-adjudication
- [x] Runner steps; a new Flow 3 package after more data; blinding in the UI, toasts and Assistant
- [x] Pages: Assignments, Adjudication, Committee; *Adjudication and outcome* on the Case record
- [x] Tests (`tests/test_flow3.py`, `tests/test_ui_flow3.py`) and the demo answer sets (`tools/make_flow3_fixtures.py`)

**Done when:** a case goes from ready for adjudication to closed by agreement, through Adjudicator 3, and through the committee; more data comes back through Flow 1 and the Quality Check; a re-adjudication supersedes the old outcome; every final value names the signature it came from; the site sees nothing of it; full suite and kit pass; `verify_log` and `rebuild_state --check` clean.

### Step 28 — Slack alongside e-mail (P-54, ADR 0002); replaced by step 29

- [x] Delivery Attempts per Channel (`adjud/delivery.py`); e-mail unchanged in behaviour
- [x] Slack Channel (`adjud/slack.py`), `NOTIFY_CHANNELS`, runner runs each Channel on its own
- [x] The case record shows Slack Delivery Attempts; e-mail pop-ups stay e-mail only
- [x] Parity report (`tools/notify_parity.py`)
- [x] Docs: `.env.example`, run sheet "Trying Slack", README line
- [ ] Reliability bar (`slack-test-plan.md` (removed with the Slack app in 5599a5c; in git history)): 5 consecutive full demo runs, 0 failed Slack attempts, clean parity (results recorded here)

**Done when:** with `NOTIFY_CHANNELS` unset nothing changes (full suite and kit pass); with Slack on, every Notification created after the switch is posted once or recorded as failed, e-mail is never held up, and tests use a fake Slack only.

### Step 29 — Slack app: where work starts (P-55, ADR 0003, ADR 0004) on branch `feat/slack-workflow`

- [x] Manifest for the demo workspace (`docs/slack-app-manifest.yaml`)
- [x] `adjud/slack_app/`: Socket Mode app, Acting As, the Slack actions log
- [x] `/adj act-as`, `tasks`, `cases`, `status`, `import`, `help` (replies visible only to the caller)
- [x] App Home per role: Tasks with *Open in the app*; the data manager's *Import queued files*
- [x] Notices as DMs with *Open in the app*, replacing the webhook
- [x] Tests with a fake Slack client, including a check of every payload against ADR 0004's forbidden list
- [x] Run sheet: setting up and showing the Slack app

**Done when:** in the demo workspace, acting as each role, App Home lists that person's Tasks and opens the right page in the app; `/adj import` creates cases and DMs arrive with working buttons; no payload carries Clinical Content; with Slack off nothing changes; full suite and kit pass; `verify_log` covers the Slack actions log.

### Step 30 — Slack replaces the Assistant (P-56) on branch `feat/retire-assistant`

- [x] The Assistant leaves every menu and landing page; each role lands on its own work page
- [x] *Your tasks* at the top of each landing page, from the same Tasks as App Home
- [x] Slack: the suggested outcome as one word for the Safety Specialist, "N records are not a case" with *Open AE import*, `/adj pull`; each with fake-client tests and the Clinical Content check
- [x] Run sheet rewritten Slack-first; retirement-run checklist in `slack-test-plan.md` (removed with the Slack app in 5599a5c; in git history)
- [x] ~~Retirement bar (ADR 0003): 3 consecutive full demo runs driven from Slack, `tools.notify_parity` clean after each~~ Not run: P-58's Slack Agent replaced the Assistant instead (step 32)
- [x] Then delete `ui/assistant.py`, `ui/views/assistant.py` and their tests (done by P-58, Q16)

**Done when:** no role sees the Assistant; each landing page lists that person's Tasks with buttons to the right page and case; the new Slack payloads pass the Clinical Content check; with Slack off the whole workflow still runs from the app and e-mail; full suite and kit pass.

### Step 31 — The Slack demo (P-57) on branch `feat/slack-demo`

- [x] The Safety Specialist's QC notices open the Quality check page
- [x] Every DM says what the recipient does next (their Task, worked out when sent)
- [x] A reset of a separate demo folder copies the committed config; `scripts/slack-demo.sh start|stop`
- [x] End-to-end test with a fake Slack client: the Slack import to the Assignment, each tick's DMs, the Clinical Content check
- [x] One live timed run with the real Slack app: Assignment and its DMs 20.2 s after the QC signature, `tools.notify_parity` clean
- [x] Runbook for running it alone: `slack-demo-runbook.md` (removed with the Slack app in 5599a5c; in git history)
- [ ] Nirav runs it on his own machine from the runbook (Docker path)

**Done when:** the demo runs from the Slack import to the Assignment from the runbook alone, on a second machine; full suite and kit pass.

### Step 32 — The Slack Agent (P-58, ADR 0003, ADR 0005) on branch `feat/slack-agent`

- [x] Records: ADR 0005 (supersedes ADR 0004), ADR 0003 revised, GLOSSARY (Agent, Conversation, Clinical Content), P-58, the installed manifest in `slack-app-manifest.yaml` (removed with the Slack app in 5599a5c; in git history)
- [x] The Agent's own AI mode (`ai.modes.slack_agent`, `ADJUD_AGENT_MODE`, default off), budget $100, a conversation entry point in the gateway and prompt `slack_agent_v1`; tests with a fake client and replay (calls about no case are saved to `data/ai/calls/`, referenced from the usage ledger and checked by `tools.verify_log`)
- [x] Role-scoped tools, enforced in code (Q5, Q11), reading only redacted outputs, EDC snapshots and case records (read tools; the acting tools come with the unsigned actions below)
- [x] The PHI gate on every reply (Q17), users' and sites' names allowed; tests with the kit's seeded PHI (all 92 must-redact values held; `study.yaml: slack_phi_gate.allow` for ordinary words NER takes for a name)
- [x] The conversation log `data/slack/conversations.jsonl` (Q18), covered by `tools.verify_log` and the demo reset
- [x] Slack's agent events and session status; edits and bot messages ignored; with the Agent's AI off, code answers with the person's Tasks
- [x] Unsigned actions: import and pull; the site's upload of attached files (the original stays in Slack, delete tried and recorded); the Narrative Draft and draft Site Query that open the Quality check page pre-filled (events `narrative.draft_edited` and `query.drafted`, valid only in QC review and never moving the case; files come with the `file_share` message, `file_shared` is only acknowledged)
- [x] Notices as Conversations (Q12); the Site Query text in the site's DM, answered by upload (Q13); *Open in the app* for every signed step
- [x] Tests: ADR 0004's content checks replaced by "no PHI in any Slack payload"; role limits; uploads; the full run from import to Assignment
- [x] The Assistant deleted (Q16) and step 30 closed with a note
- [x] AGENTS.md, CLAUDE.md and README brought in line with ADR 0005 (they still cite ADR 0004 for Slack; their "no clinical content" rule stays for e-mail)
- [x] Demo: one public channel per character, named by role (`#data-manager`, `#site-user`, `#safety-specialist`, `#adjudicator-1`, `#adjudicator-2`; `study.yaml: slack_character_channels`), so one Slack account works without switching person: the app creates and joins them, their notices go there, and the Agent there acts as the channel's person (user, 2026-11-18, after the live run found Acting As confusing; simulated like Acting As; unmapped people and refused channels fall back to DMs)
- [x] A live run on the demo workspace (2026-11-18: in the role channels, import to the adjudicators' Assignment, one reply per message, nothing held wrongly after the gate fixes, `tools.notify_parity` clean); runbook updated; merged into `main`

**Done when:** in the demo workspace each role can ask the Agent about its work and do its unsigned steps in Slack, and every signed step opens the right page in the app; no Slack payload carries the kit's seeded PHI; the P-57 demo still runs; with Slack and AI off the whole workflow runs from the app and e-mail; full suite and kit pass.


### Step 33 — AE form builder (P-62) on branch `feat/form-builder`

- [x] Design note [form-builder.md](form-builder.md), GLOSSARY (AE form, Form library)
- [x] Form model, checks, filling from case data; the library with three synthetic templates
- [x] The study's forms log (drafts, versions, reasons), covered by `tools.verify_log` and the demo reset
- [x] The Study Administrator role (forms only, no cases); the builder's API
- [x] The case's AE form: filled from the snapshot, validated on submit, bound to its version; event `ae_form.submitted`
- [x] Builder and case screens in the web app; walked in a browser
- [x] Tests: variable names, versioning (v2 leaves v1 cases on v1), audit entries, tampering, filling, role limits

**Done when:** the Study Administrator builds a form from scratch or from the library and publishes it for DEMO01, and a Flow 1 case shows that form filled from its data; a new version leaves earlier cases on theirs; every change is in a verified log; full suite and kit pass.

---

### Step 34 — Teams and Outlook notices (P-63) on branch `feat/teams-outlook`

- [x] Research: delivery options for a work tenant and a personal account, costs, sources (checked 15 Dec 2026)
- [x] One composer for every notice; the narrative link only for a Safety Specialist (also in Slack)
- [x] The Notifier: Channels chosen by `NOTIFY_CHANNELS`; one failing or crashing never stops another
- [x] Adapters: console (default), e-mail over SMTP, Graph or a flow, Teams through a Workflows webhook, Slack kept
- [x] Tests with fakes for every adapter: content, who gets what, failures recorded and retried at most 3 times
- [x] Flows 1 to 4 walked in a browser with Slack off and the console adapter only
- [x] [teams-outlook-requirements.md](teams-outlook-requirements.md): recommendation, what IT is asked for, test plan, e-mail to Nirav
- [ ] A Teams card and an e-mail arrive in a test tenant with real URLs and settings in `.env` (needs a tenant: section 5 of the requirements)

**Done when:** the demo runs end to end with Slack off (console), a Teams message and an e-mail arrive in a test account once real settings are in `.env`, and the requirements and the e-mail to Nirav are written.

### Step 35 — Redaction review and a denser case screen (P-64) on branch `feat/clinical-ui`

- [x] The site sees each redaction's original text, type and page and line (or sheet and cell), re-read on request and never stored
- [x] Keep redacted or remove redaction per item, a reason to remove, shown text can be redacted again; decisions are case events without the text
- [x] Only the site can get the text: tested for every other role, another site and no sign-in
- [x] The redacted page outlines the chosen item; numbered list beside it
- [x] One compact type and spacing scale in `theme.ts` and `styles.css`
- [x] Case ID as the heading with status and study; AE form data in a grid with folding long text; AE form fields in pairs
- [x] Files panel on the right of case screens for site, Safety Specialist and Data Manager
- [x] No horizontal scrolling at 1366x768; before and after screenshots of every changed screen

**Done when:** the site can review, keep or remove every redaction with its text in the web app, every other role is refused the text, the audit log verifies and rebuilds, and the screenshots are in `docs/archive/screenshots/clinical-ui/`.

### Step 36 — Assignment by hand, the Chair's sign-off, the Database Programmer (P-65) on branch `feat/assign-and-chair-signoff`

- [x] Database Programmer role and synthetic user `dbp.omar`, with the Study Administrator's access from one mapping (`adjud/roles.py`)
- [x] The Data Manager chooses a case's adjudicators, can take one off, and starts the reviews when two are chosen; the Safety Specialist too when the study setting is on
- [x] Every choice, removal and start is a case event; unassigned cases reach no adjudicator; the new adjudicators are notified
- [x] The committee Chair, and only the Chair, signs off every outcome before export; others read it
- [x] Tests: role access, assignment allowed and refused by role, unassigned cases hidden, only the Chair signs, audit entries; demo runbooks updated
- [x] The differences from the requirements listed for Nirav ([spec-differences-2026-12-14.md](spec-differences-2026-12-14.md))

**Done when:** a Data Manager assigns adjudicators by hand on a synthetic case, they are notified and adjudicate it, only the Chair can sign it off, and the full suite and kit pass.

### Step 37 — Adjudication and safety assessment forms from the form builder (P-66) on branch `feat/adjudication-forms-clean`

- [x] Report where the questions came from (a committed config file, not AI) and what the specs allow AI in Flow 3 (nothing): [adjudication-forms.md](adjudication-forms.md) §1
- [x] Typed forms (AE, adjudication, safety assessment); one in use per kind; only the study set-up roles build and publish them
- [x] Adjudication fields' comparator and condition in the builder; publishing checks them
- [x] Flow 3 takes the questions only from the published adjudication form; `forms/mi_v1.yaml` and `Form.load` removed
- [x] The adjudicator's review: case header, the AE form read-only (pinned in the round), the dossier and narrative, the form with help text; the form version on each signed review
- [x] The committee's notes are the form's uncompared fields; the PV answer is checked at publish and round start
- [x] Library templates for adjudication and safety assessment; the demo reset publishes them; the demo answer sets answer the generic form
- [x] Tests: form-type permissions, publish checks, rendering from the published version, the pinned AE form, blinding, stored responses, audit entries, Flow 3 end to end on the generic form
- [x] Assumptions to confirm with Nirav: [adjudication-forms.md](adjudication-forms.md) §3

**Done when:** the adjudicator's questions come only from a study form built in the form builder, Flow 3 completes on a synthetic case, and the full suite and kit pass.

### Step 38 — One platform, many studies (P-67) on branch `feat/studies`

- [x] Compare one link per study with one platform; recommend one: [study-setup-options.md](study-setup-options.md)
- [x] The study register (hash-chained): studies, members and their roles per study, the audit entries; verified by `tools.verify_log`
- [x] A folder from before becomes the Demo Study, members as in `users.yaml`, no case changed
- [x] Each study's store holds only its cases; flows, signatures, notices, tasks, import queues and the runner work per study
- [x] The API works on the session's study; a case link opens its own study for a member
- [x] *Your studies* with each study's role, tasks and cases by status; creating a study; its set-up screen (details, members, settings, audit trail)
- [x] Tests: only members see a study, roles per study (at sign-in, signing, notices), no case crossing studies, the runner per study, the audited register, the reset
- [x] Runbook: the second study's click path and rough edges

**Done when:** an admin creates a second synthetic study, adds people with different roles, and each person sees only their studies; the demo path still runs; full suite and kit pass.

### Step 39 — The Data Manager's dashboard (P-68) on branch `feat/dm-dashboard`

- [x] Counts, stages, created and closed per day, stuck cases and adjudicator workload, all from the case logs (`adjud/dashboard.py`)
- [x] Only the Data Manager, over their studies with a study filter; 403 for every other role
- [x] The screen: headline counts, a bar chart by stage, a line chart of running totals, stuck cases linking to each case, workload counts; empty states with no cases
- [x] Tests: counts against cases seeded in known states on known days, the stuck-days setting, the study filter, access refused for other roles; in a browser, the menu entry and one click to a stuck case
- [x] Runbook step and screenshots ([screenshots/dashboard/](screenshots/dashboard/))

**Done when:** a Data Manager sees accurate charts and counts for the seeded synthetic study, can click through to stuck cases, and no other role can open the dashboard.

### Step 40 — Each study's configuration, set up in the app (P-69) on branch `feat/study-configuration`

- [x] The configuration model, its draft, versions and hash-chained log per study (`adjud/study_config.py`); cases pin their version; audited migration
- [x] Qualification on intake from the version in force; the source-consistency check for file, EDC and manual entry (`adjud/intake.py`)
- [x] Flows 3 and 4 follow the case's version: assignment strategies, "adjudication required?", the Chair's signature, the adjudication form per step (`adjud/flow3.py`, `adjud/flow4.py`)
- [x] AI governance checked in the gateway before any call, blocks logged (`adjud/ai/gateway.py`)
- [x] EDC: synthetic adapter and stub, field mapping, the runner's schedule, the webhook (`adjud/edc_pull.py`, `adjud/runner.py`)
- [x] The go-live check (`adjud/study_setup.py`), the API (`adjud/api/routes_config.py`) and the *Study configuration* screen with its tabs, publish bar and history; read-only for other roles
- [x] Two seeded studies that run differently (`tools/seed_studies.py`)
- [x] Tests: each assignment strategy, qualification rules, AI off / limit 0 / limit reached with no call made, versioning and migration, the configuration audit trail, source consistency, the EDC schedule and webhook, a study built from scratch, the seeded studies; in a browser, publishing a version and the read-only view
- [x] [study-configuration.md](study-configuration.md) and the runbook's "build a study from scratch"

**Done when:** a Database Programmer creates a new synthetic study from scratch in the UI (forms, flow, rules, assignment, AI off/on, EDC frequency), a case goes through it following those settings, and the two seeded studies behave differently as configured.

### Step 41 — Nirav's open questions answered by assumption (P-70) on branch `feat/assumed-answers`

- [x] "Adjudication required?": a case the rules say needs no adjudication waits for the Safety Specialist, who signs that it closes or sends it to adjudication, each with a reason (`Flow3.confirm_not_required`, `send_to_adjudication`; the *Adjudication needed?* tab)
- [x] The CEC Coordinator can be chosen to assign by hand (ASN-02): a choice under *Who assigns by hand*; they get the task and the notice
- [x] A configuration version is approved by a second person and takes effect from its effective date (CFG-02): `ConfigStore.submit`, `approve`, `reject`, `withdraw`; the *Go-live check* tab's submit bar and waiting submission; both names and the date in *History*
- [x] The Safety Specialist fills the study's safety assessment form at the Quality Check stop, under its one signature, when the configuration names the form on the safety assessment step (`Flow2.assessment_form`; `safety/assessment_vN.json` in the Flow 3 manifest); both seeded studies name it
- [x] The assumptions recorded for Nirav in [study-configuration.md](study-configuration.md) §6

**Done when:** each assumption that needs code works in the app and its tests, and §6 lists every assumption for Nirav to confirm or overturn.

### Step 42 — The Agent in Teams (P-71) on branch `feat/teams-bot`

- [x] The Teams Agent as its own AI function with its own prompt and mode (`teams_agent`; `converse(..., fn=)`)
- [x] `adjud/teams_app`: *act as* per chat or channel, the person's role tools, the PHI gate, replies as Adaptive Cards with *Open in the app*, files refused
- [x] Hash-chained `data/teams/conversations.jsonl` and `actions.jsonl`, covered by `verify_log` and cleared by `reset_demo`
- [x] Replay and AI-off tests (`tests/test_teams_agent.py`); the `teams` Compose profile; the runbook's set-up
- [x] Registered in the tenant (`teams login`, `teams app create`, the package uploaded in Teams) and a conversation shown in Teams (22 Dec 2026: *act as* and a live answer with tools in about 11 s)

**Done when:** a person bound with *act as* in a Teams chat gets their Tasks, an unsigned step done for them, and *Open in the app* for a signed one.

### Step 43 — Final demo preparation (P-72) on branch `chore/final-demo-prep`

- [x] Streamlit fallback removed (`ui/`, `.streamlit/`, the `ui` service, `streamlit` and `plotly`); notice links default to the web app on :8000
- [x] Four functions nothing called removed; stale docs folded into the runbook or removed; two stale worktrees removed
- [x] Compose: one shared image, a health check and restart policy on `web`; `.env.example` lists every setting the code reads; `httpx` a runtime dependency
- [x] Verified: the full suite and the kit; two new cases (CARD02-0005, NEURO03-0005) through Flows 1-4 in the rebuilt containers; every log verified and every case rebuilt

**Done when:** `docker compose up --build` brings up the demo from the repository and a case completes Flows 1-4 in it.

### Step 44 — Slack removed, Teams notices per chat (P-73) on branch `feat/teams-only`

- [x] `adjud/slack_app/`, the `slack` Channel and service, `slack_agent` and its prompt, `slack-bolt`, `tools.notify_parity`, the Slack scripts, settings and documents removed; the shared parts in `adjud/agent/` with their tests
- [x] Old Slack records kept as history: their timeline words, the `data/slack/` logs verified, the old PHI gate setting read
- [x] *act as* keeps the chat's Teams address; the runner posts each person's card to their bound chats through the bot, else the webhook (`TeamsBotChannel`); the token goes only to the Bot Framework
- [ ] Verified in the rebuilt containers: a notice in a bound Teams chat

**Done when:** no code depends on Slack, the suite and the kit pass, and a notice reaches a chat bound with *act as*.

### Step 45 — Access levels, the tool Admin and reports (P-75) on branch `feat/access-and-reports`

- [x] Access levels (study manager, study editor, viewer) set by the Admin and recorded in the study register; a viewer refused every change by the API and the Agent
- [x] The Admin in no study: the admin area with people, access levels and every study with its members; no study role, no Study configuration
- [x] Only the Database Programmer adds members and gives or changes roles and sites; Study configuration theirs only; a second Database Programmer approves
- [x] Navigation per role, with Reports for everyone; the seed has a second Database Programmer and a read-only Data Manager
- [x] Thirteen reports with a spec each (docs/reports.md), limited to what the role sees, every download audited; tests for the headers, file names, words, dates and rows
- [ ] Each role signed in and each report downloaded in the rebuilt containers (Nabin)

**Done when:** each role sees only its menu and its reports, a refused action is refused by the API as well as hidden, and every report passes its format tests.

### Step 46 — Unattended QA run before the test round (2027-01-01) on branch `qa/2027-01-01`

- [x] Two rounds of passes A to M on synthetic stages (paths, permissions, screens, de-identification, failure and tampering, configuration, reports, AI gates, security, deployment, volume), then a third round with the final gate (results in the QA report)
- [x] S1 to S3 bugs against documented rules fixed, each with a test that failed first; decisions left to Devashish listed in the QA report
- [x] Dead code, broken links and stale settings cleaned; README, runbook, release checklist and production readiness brought in line with the code; CI for lint, types, tests and the fast kit subset
- [ ] Decisions taken and the test environment rebuilt from `main` (Nabin)

**Done when:** the QA report's final gate is green on one commit, and [docs/testing/](testing/) holds the report, the release checklist and the production-readiness table.

---

## 7. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| The API key is delayed | Agents cannot be shown live | Replay mode, clearly labelled simulated; everything else is built and tested |
| Company tenant blocks SMTP AUTH for Outlook | No e-mail from the presenter's account | Mailpit; or a Microsoft Graph app registration through IT |
| Small model too weak for QC or narrative | Many exceptions; people needed again | Measure the exception rate per function; raise the model per function by config (P-26) |
| Automated approvals read as e-signatures | Regulatory misunderstanding | Events and UI say "automated decision"; no compliance claim |
| AI-1 sends unredacted images | Real PHI could leave if real data is used | Synthetic only; AI-1 off by default; IT input before any real data |
| Costs grow during testing | Budget surprise | Usage ledger, budget cap, cost per case on the AI activity view |
| Box drawing relies on the web app's own canvas code | Behaviour changes on a browser or library upgrade | Click through the site review once after an upgrade (no browser test draws a box yet); pinned versions in `web/package-lock.json` |
