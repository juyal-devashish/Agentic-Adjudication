<div align="center">

# Agentic Adjudication

**AI agents prepare clinical-trial adverse events for independent adjudication. Code checks every agent answer, and people sign.**

![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Status: proof of concept](https://img.shields.io/badge/status-proof%20of%20concept-orange)
![Synthetic data only](https://img.shields.io/badge/data-synthetic%20only-critical)
![AI: Claude](https://img.shields.io/badge/AI-Claude%20%28Anthropic%29-8A63D2)
![Storage: event sourced](https://img.shields.io/badge/storage-event%20sourced%2C%20hash%20chained-informational)

</div>

## How it works, in one page

**Who does each step:** the diagrams below, and every step with its trigger and actor in [docs/process.md](docs/process.md). There is also an [interactive diagram](https://claude.ai/artifact/9ewxNaSGeizjJe7mRJWyxG), which may need a claude.ai account.

- **The problem:** in a clinical trial, a panel of doctors confirms serious events such as heart attacks and strokes. Getting each case ready for them takes days of manual work.
- **What this does:** it prepares each case (collects the records, hides patient details, checks the package, drafts a summary) and then runs the doctors' review.
- **Who does what:** AI does the reading and writing. Code checks every AI answer before it is used. People approve every decision, and the doctors' medical review uses no AI.

> [!WARNING]
> **Synthetic data only.** Every patient, identifier, hospital and drug in this repository is invented. This is a proof of concept. It is not validated, makes no 21 CFR Part 11 or EU Annex 11 claim, and has no real authentication. Never use it with real patient data.

---

## Why

In a clinical trial, serious adverse events (AEs) such as heart attacks, strokes and deaths are confirmed by a **Clinical Events Committee** (CEC) of independent physicians. Before they can review a case, someone has to decide which AEs in the trial's EDC (electronic data capture system) need adjudication, chase the hospital site for discharge summaries, ECGs and lab results, black out every patient identifier, check that the package is complete, and write a neutral case narrative. Today this is mostly done by hand, in spreadsheets and e-mail.

**Agentic Adjudication automates that preparation**, on one rule:

> **Agents do the work between the people's steps. Deterministic code decides whether an agent's answer can be used. Anything that needs medical judgement is done and signed by a person.**

An AI answer is used only if it matches its schema, every quote it cites is found on the page it names, its confidence reaches the study's threshold and every rule check passes; otherwise it is shown with the reasons it failed. Even a usable answer only prepares a person's step: the Safety Specialist signs the quality check and the narrative on every case, and the site's submission and every adjudication decision are human electronic signatures.

## The four flows

A case passes through four flows, all built on `main`:

```mermaid
flowchart LR
    EDC[(EDC)] --> F1
    subgraph F1 [Flow 1 · Intake]
        direction TB
        A1[Eligibility rules] --> A2[Site uploads documents]
        A2 --> A3[Destructive de-identification<br/>verified from scratch]
        A3 --> A4[Site reviews and signs]
    end
    subgraph F2 [Flow 2 · QC and narrative]
        direction TB
        B1[Quality checks + AI Suggestion] --> B2[Hashed dossier<br/>and cited narrative draft]
        B2 --> B3[One review and signature<br/>by the Safety Specialist]
    end
    subgraph F3 [Flow 3 · Adjudication]
        direction TB
        C1[Blinded independent reviews] --> C2[Disagreement resolution<br/>and committee consensus]
    end
    subgraph F4 [Flow 4 · Outcome]
        D1[Final outcome<br/>returned to the EDC]
    end
    F1 -- flow2_manifest.json --> F2
    F2 -- flow3_manifest.json --> F3
    F3 --> F4
    F4 --> EDC
```

| | Flow | Status |
|---|---|---|
| 1 | **Intake:** rule-based case creation, document collection, de-identification, site sign-off | ✅ Built, demonstrated, passes its acceptance kit |
| 2 | **Quality check and narrative:** QC checks and agents, prepared for the Safety Specialist's signature, site queries, dossier, cited narrative | ✅ Built, evaluated live on the Claude API |
| 3 | **Adjudication:** adjudicators assigned by the Data Manager or by the study's rule, two blind reviews compared by code, a third adjudicator on disputed fields, committee consensus signed by the Chair, more data requested back through Flows 1–2 | ✅ Built; no AI |
| 4 | **Outcome:** the Chair's sign-off, each value traced to its signature, pharmacovigilance e-mail if related, CSV export acknowledged by a mock EDC, close, re-adjudication | ✅ Built |

## Who uses it

One sign-in, several studies: a person works in one study at a time, in the role that study gives them. The demo people are named after their roles; Adjudicator A chairs the committee.

| Role | Does |
|---|---|
| **Admin** | Adds people to the tool and gives each an access level. Is in no study and sees no cases |
| **Database Programmer** | Sets a study up: its forms (**Study forms**, the form builder), its **Study configuration** (a draft that a second Database Programmer approves, with an effective date) and its members. Sees no cases |
| **Data Manager** | Imports AE records, fills the AE form, assigns the adjudicators, and follows every case on the **Dashboard** |
| **Site user** | Uploads their own site's documents, checks the redactions, signs and submits, answers queries |
| **Safety Specialist** | Signs the quality check and the narrative on every case, or sends a query to the site |
| **CEC Coordinator** | Records the committee meeting, follows outcomes, starts a re-adjudication |
| **Adjudicator** | Reviews assigned cases blind and signs the adjudication form. The committee **Chair** also signs the consensus and every outcome |

**Access levels**, set by the Admin across the whole tool: *study manager* (may also create studies), *study editor* (works in their role) and *viewer* (reads and downloads only). Everyone has **Reports**: Excel downloads filtered to their role, each download recorded. Known gaps in blinding are listed under [Compliance and privacy](#compliance-and-privacy).

The guides for testers, one per role with a one-page quick start and PDFs, are in [docs/user-guide/](docs/user-guide/README.md).

## How a case moves

```mermaid
sequenceDiagram
    autonumber
    participant DM as Data Manager
    participant R as Runner (code)
    participant S as Site
    participant AG as Agents (Claude)
    participant G as Gates (code)
    participant SS as Safety Specialist
    DM->>R: AE file or "Pull from the EDC"
    R->>R: Eligibility rules (every "no" explained and logged)
    R->>S: E-mail: case number, task, link (no clinical content)
    S->>R: One ZIP in the case's upload folder
    R->>R: Remove identifiers, then verify the output from scratch
    S->>R: Review pages, draw boxes over misses, sign
    R->>R: Quality checks and the dossier
    R->>AG: AI Suggestion (documents needed, match with the EDC) and the narrative
    AG->>G: Findings and statements, each with quotes and confidence
    G-->>SS: One review: checks, findings, suggested outcome, narrative draft
    SS->>R: One signature: the pass with the narrative as edited, or a query to the site
    R->>R: Hashed package for adjudication
```

The step-by-step table, with the trigger, component and actor for each step, is in [docs/process.md](docs/process.md).

## Features

**Intake (Flow 1)**
- Eligibility rules written in YAML and evaluated declaratively (no `eval`). Every AE record is logged with the result of each rule, including the records that don't become cases.
- Idempotent imports. A changed EDC record stores a new snapshot and raises a flag; nothing is withdrawn silently.
- Sites can upload through the UI or drop **one ZIP per case** into an upload folder, which can be OneDrive-synced. Corrupt, encrypted, nested or oversized ZIPs are refused, with a reason.
- **Destructive de-identification** of PDFs, scans, photos and spreadsheets:
  - text is read from both the text layer and 300 dpi OCR (English and German);
  - identifiers are found by Presidio, custom rules and label context;
  - text and pixels are removed and metadata stripped;
  - the output file is then **re-read and checked from scratch**. Any finding left blocks signing.
- A **same-patient check** compares dates of birth and names across documents before redaction.
- In the site review, the site can keep a wrongly blacked-out item (a reason is required) or **drag a box** over anything that was missed.

**Quality check and narrative (Flow 2)**
- Six deterministic checks: readable, no identifiers left, document types, required documents by event type, same patient, and subject ID and onset date.
- An **AI Suggestion** on every case, ready before the Safety Specialist looks: which required documents are missing and which others would help, and a field-by-field match of the documents with the EDC (event term, onset, end, outcome, seriousness), each with its reasoning and quotes that code verifies. An agent also works out the type of any document that has no recognisable title.
- A **suggested outcome**, worked out by code, not AI: a query for a failed check, a missing required document or a verified mismatch, pre-filled for the Safety Specialist; a pass when all is clear; none when the event itself is not sure. A check that failed in code can only end in a query; an AI-found problem can be overruled with a reason. See [ADR 0001](docs/adr/0001-ai-is-decision-support-at-quality-check.md).
- A **dossier** in PDF form: cover, EDC summary, then the documents in checklist order, with the subject ID on every page, bookmarks, a page map and a SHA-256.
- A **narrative agent** drafts facts-only statements, each quoting a dossier page, before the review. Code checks that every quote is found and no forbidden wording (causality, relatedness, allocation) is used. The Safety Specialist edits it at the same stop and signs it with the QC pass; the Case record shows what changed from the draft.
- A versioned, hashed **Flow 3 handoff manifest**. It never lists anything from `documents/original/`.

**The Agent in Teams (optional, off by default)**
- Each person talks to one Claude **Agent** in Microsoft Teams, as whoever the chat names with *act as*. It acts as that person, with that role's tools only, and sees exactly what the person sees in the app. Each person's notices go to the chats bound to them.
- It does the steps that need no signature (import, pull, drafts); every signed step gets an *Open in the app* button. A PHI gate checks every reply before it is posted, and every turn goes to a hash-chained conversation log ([ADR 0011](docs/adr/0011-the-agent-in-teams-acts-as-a-person-named-in-the-chat.md), [ADR 0012](docs/adr/0012-teams-replaces-slack.md)).

**Platform**
- An **event-sourced audit trail**: each case's only source of truth is an append-only, hash-chained `events.jsonl`. Any edited line or modified file is detected, and the state is rebuilt by replaying events.
- **One AI gateway** with modes `off`, `replay` and `live`; nothing else in the code calls the API. The Quality Check agents act only through read-only local tools; the Agent in Teams can also take its person's unsigned steps (import, pull, drafts). Every call is recorded with its prompt version, input hash, tokens, cost and latency, and is subject to a budget cap.
- **Runs with AI off:** every step that needs judgement becomes a human task.
- **Study configuration, not code:** rules, de-identification policy, document checklist, AI switches, thresholds and the narrative template live in `data/config/<STUDY>/`. In the app, the Database Programmer changes a study's flow steps, qualification rules, assignment and AI settings as versioned drafts that a second Database Programmer approves; a case keeps the version it started with ([docs/study-configuration.md](docs/study-configuration.md)).
- **Form builder:** each study's AE, adjudication and safety assessment forms are built and published in the app; published versions never change ([docs/form-builder.md](docs/form-builder.md), [docs/adjudication-forms.md](docs/adjudication-forms.md)).
- **Several studies, kept apart:** each study has its own cases, members and logs; a person sees only the studies they belong to.
- **Dashboard:** the Data Manager's overview, every number read from the case logs: how many cases there are, which stage each is at, what is stuck, and each adjudicator's open work.
- **Reports:** 13 Excel reports (trackers, workflow, submissions, outcomes, queries, the audit log and user roles), filtered to each role ([docs/reports.md](docs/reports.md)).

## Screenshots

| Site review: redacted pages, draw a box, sign | Quality check: checks, AI Suggestion with verified quotes, suggested outcome |
|---|---|
| ![Site review](docs/images/site-review.png) | ![Quality check](docs/images/quality-check.png) |

<details>
<summary>AE import: every record explained</summary>

![AE import](docs/images/ae-import.png)

</details>

## Results

All results are on synthetic data.

**De-identification**, scored by the test kit's own harness on its synthetic corpus with OCR on (re-measured 2027-01-01, `tools.deid_check`, about 30 s; gate passed):

| Document type | Identifiers removed | Clinical content kept |
|---|---|---|
| Text PDFs (English and German) | **41 / 41** | **28 / 28** |
| Spreadsheet (hidden sheet and column, comments, properties) | 8 / 8 | 3 / 3 |
| Scans, image-only, rotated, mixed and mislabelled images | **100% on every variant** | 3 items scored "lost" by the harness's OCR (intact on visual check when first measured) |
| Encrypted, corrupt and unsupported files (DICOM included) | Rejected, no output | — |

**Agents, live on `claude-opus-5-5`** (measured 2026-11-12, not re-run since): 5 full runs over 6 kit cases and 5 QC scenarios. This measured the agents of that time: document type, event match and the narrative. Event match has since been replaced by the AI Suggestion, which has not been measured this way yet.

| | |
|---|---|
| Schema-valid answers | 40 / 40 |
| Cost | **≈ $0.30 per full demo run**, $0.02–0.06 per case (on Haiku 5.5: $0.014 per run) |
| Median latency | document type 4 s · event match 8 s · narrative 10 s |
| Repeatability | Document type and event verdicts identical in 5 of 5 runs; 25 / 25 narratives pass their citation check |

How these were measured: `tools/deid_check.py` and `tools/ai_eval.py`, with details in [docs/plan-mvp.md](docs/plan-mvp.md), step 22.

## Quick start

### Docker (recommended)

Tesseract (English and German) and the spaCy model are built into the image.

```bash
cp -n .env.example .env                                                  # optional settings (keeps an existing .env)
docker compose run --rm runner python -m tools.reset_demo --preload    # fresh demo data: an AE file for 3 cases (--all: whole kit)
docker compose up --build                                               # web app on http://localhost:8000
```

### Local

You need Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22 with npm (to build the web app) and Tesseract with English and German (`brew install tesseract tesseract-lang` on macOS; `tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu` on Debian or Ubuntu).

```bash
uv sync
uv run python -m tools.reset_demo --preload
uv run python -m adjud.runner &            # the only background process
(cd web && npm ci && npm run build)
uv run python -m adjud.api                 # web app on http://localhost:8000
```

Outside Docker, `.env` is not read by itself: to use it, run `uv run --env-file .env python -m ...`.

### Then

- Sign in by choosing a person; every password is `demo`, also for signatures. What to click, role by role, is in the one-page quick starts in [docs/user-guide/](docs/user-guide/README.md).
- After the reset, the Data Manager's Tasks page shows "1 AE file waiting to be imported". Import it from *AE import*, or wait: about 5 minutes after it starts, the runner imports it and the Cases page lists DEMO01-0001 to DEMO01-0003.
- AI is off by default, so no case shows an AI Suggestion. To see the recorded answers without an API key, set `ADJUD_AI_MODE=replay` in `.env` and restart. Known difference in the Docker image: DEMO01-0002 still shows no AI Suggestion there, because its recorded answers were made with macOS's OCR, which reads one scanned letter differently ([QA report](docs/testing/qa-report-2027-01-01.md), D-12).

## Configuration

| Setting | Where | Notes |
|---|---|---|
| AI mode | `ai.mode` in `data/config/DEMO01/study.yaml`, or `ADJUD_AI_MODE` in `.env` | `off` (default), `replay` (recorded answers, no API calls) or `live` |
| The Agent's AI mode | `ai.modes.teams_agent` in `study.yaml`, or `ADJUD_AGENT_MODE` in `.env` | `off` (default), `replay` or `live`, separate from the other agents: the Agent can run live while the Quality Check agents stay on `replay` |
| API key | `ANTHROPIC_API_KEY` in the environment or `.env` | Environment only, never in config or logs. `live` without a key falls back to `off` and says so |
| Model, effort, thresholds, budget, prices | `ai:` in `study.yaml` | Pinned `claude-opus-5-5`; minimum gate confidence 0.8 |
| Agent switches | `ai.functions` in `study.yaml` | `document_type`, `qc_suggestion`, `narrative` and `teams_agent` are on (`event_match` is retired and stays off); `phi_detection` (AI-1) is off by default because it sends **unredacted** synthetic page images |
| E-mail | `NOTIFY_CHANNELS=email` and `SMTP_*` (or `EMAIL_TRANSPORT=graph` / `flow`) in `.env` | `docker compose --profile mail up` starts Mailpit on http://localhost:8025; then set `SMTP_HOST=mailpit` and `SMTP_PORT=1025` |
| Teams (notices and the Agent; signing stays in the app) | `NOTIFY_CHANNELS=email,teams` in `.env`, plus the bot's `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID` (notices to each person's chats, and the Agent) or `TEAMS_WEBHOOK_URL` (notices only, through a Workflows webhook); `docker compose --profile teams up -d teams` starts the Agent | See [docs/demo-runbook.md](docs/demo-runbook.md), *Teams notices* and *The Agent in Teams* |
| Upload folders | `ADJUD_UPLOAD_DIR` | Where the runner keeps one folder per case waiting for documents or answering a query (default `data/uploads/`); can be a OneDrive-synced folder |
| Study rules and policies | `data/config/<STUDY>/*.yaml` | Eligibility, de-identification policy, document checklist, forbidden narrative wording. The app's **Study configuration** versions these per study |
| Every setting's name | `.env.example` | Names only; never commit values |

## Architecture

```mermaid
flowchart TB
    subgraph UI [Web app · human actions]
        P1[AE import] --- P2[Documents] --- P3[Quality check] --- P4[Case record]
    end
    subgraph Core [adjud · one codebase]
        ST[CaseStore<br/>lock · validate transition · hash chain · append]
        WF[workflow.py<br/>transition table + replay]
        RN[runner.py<br/>the only background process]
        DE[deid/ · OCR, detect, redact, verify]
        QC[qc.py + flow2.py]
        DO[dossier.py]
        subgraph AI [ai/]
            GW[gateway.py<br/>the only API client]
            TL[tools.py<br/>read-only]
            GT[gates.py<br/>code decides]
        end
    end
    FS[("data/cases/CASE_ID/<br/>events.jsonl, files by SHA-256")]
    UI --> ST
    RN --> DE & QC & DO
    QC --> GW
    GW --> TL
    GW --> CL[Claude API]
    QC --> GT
    ST --> WF
    ST --> FS
    RN --> ST
```

- **No database, no queue.** Each case is a folder. A case's state is replayed from its events and *is* the work queue; `case.json` is only a cache that `tools.rebuild_state` reproduces exactly. Files are written first (temp file and atomic rename), then the event that references them by path and SHA-256. Nothing is ever overwritten.
- **Several writers, one interface.** The web app (human actions), the runner (automatic steps) and the Agent in Teams (unsigned steps, as the person it acts for) all write through `CaseStore`, which locks the case, validates the transition and chains the hash. The store is an interface, so a database can replace it.
- **A stable boundary between flows.** Each flow reads only the hashed manifest written by the one before it.

The proposed production design is in [docs/architecture.md](docs/architecture.md) (AWS, Postgres, S3, Entra ID; not built). It keeps the same workflow table, gateway and gate contracts. What stands between this demo and production: [docs/testing/production-readiness.md](docs/testing/production-readiness.md).

## Repository layout

```text
adjud/              application package
  store.py          CaseStore: hash-chained logs, files by SHA-256
  workflow.py       states, transition table, replay
  intake.py rules.py edc_pull.py     Flow 1 intake and eligibility
  deid/             OCR, detection, redaction, verification, same-patient check
  documents.py review.py upload_folder.py handoff.py
  qc.py flow2.py dossier.py          Flow 2
  ai/               gateway, tools, gates, functions, versioned prompts
  flow3.py flow4.py                  Flows 3 and 4 (no AI)
  api/              the web app's API (FastAPI), one routes module per area
  studies.py study_config.py form_store.py reports.py dashboard.py
  agent/ teams_app/ the Agent in Teams: role tools, PHI gate, the bot
  runner.py notifier.py message.py   the background loop and every notice
web/                React web app (Vite, TypeScript, Mantine), served by adjud/api
tools/              reset_demo, verify_log, rebuild_state, deid_check, run_corpus,
                    ai_eval, make_flow2_fixtures, simulate_ai, drive_cases
tests/              our test suite (deterministic, never calls the API)
data/config/        study configuration and recorded AI answers (committed)
data/flow1-testkit/ synthetic corpus, ground truth, scoring harness, acceptance tests
docs/               process, build plan, specifications, UI design
```

## Development

```bash
uv run pytest                                                          # our tests (browser tests need web/dist)
uv run python -m pytest -p tests.kit_plugin data/flow1-testkit/tests   # 53 acceptance tests
uv run ruff check . && uv run ruff format --check .                   # lint and format
(cd web && npm run typecheck)                                          # the web app's types
uv run python -m tools.verify_log                                      # check every hash chain and file
uv run python -m tools.rebuild_state --check                           # case.json matches the events
uv run python -m tools.deid_check                                      # de-identification metrics (~30 s)
uv run python -m tools.ai_eval --mode replay                           # free dry run on recorded answers
uv run --env-file .env python -m tools.ai_eval --runs 5                # live agent evaluation (real API calls; needs ANTHROPIC_API_KEY, costs money)
```

- **Tests are deterministic:** seeded fake data, an injected clock, and recorded AI answers.
- **The test kit in `data/flow1-testkit/` is the acceptance test.** It is never edited to make a test pass.
- **Conventions for contributors and coding agents** are in [AGENTS.md](AGENTS.md). `git config core.hooksPath .githooks` turns on the pre-commit hook (lint, format, tests). CI runs them too, plus the web build and the fast part of the kit, on every push. It is red on one known test until [QA decision D-12](docs/testing/qa-report-2027-01-01.md) is settled: `test_agent_types_the_kit_letters_code_could_not` fails on Linux and passes on macOS, because OCR reads one kit scan differently.

## Documentation

| Document | Contents |
|---|---|
| [docs/process.md](docs/process.md) | Every step of Flows 1 to 4: trigger, component, actor, AI use |
| [docs/plan-mvp.md](docs/plan-mvp.md) | Build plan, autonomy model, decisions log, measured results |
| [docs/mvp-spec.md](docs/mvp-spec.md) | Storage design, Flow 2 states, AI rules |
| [docs/spec.md](docs/spec.md) | Full module specification (Flows 1–4), requirements and production architecture |
| [docs/ui-design-plan.md](docs/ui-design-plan.md) | Visual system and copy rules |
| [docs/user-guide/](docs/user-guide/README.md) | Guides and quick starts for every role, the UAT test script |
| [docs/demo-runbook.md](docs/demo-runbook.md) | Running the demo: settings, start, click path, rough edges |
| [docs/study-configuration.md](docs/study-configuration.md), [docs/form-builder.md](docs/form-builder.md), [docs/reports.md](docs/reports.md) | Study configuration versions, the form builder, the reports |
| [docs/architecture.md](docs/architecture.md) | The target architecture for the working model on AWS (not built) |
| [docs/testing/](docs/testing/) | Release checklist, production readiness, QA reports |

## Compliance and privacy

This repository demonstrates mechanics, not a validated system.

- **Audit trail and signatures:** the hash-chained audit trail and the signing step model what Part 11 / Annex 11 require, but are not validated against them.
- **Roles:** every API request is checked against the person's role and study, but the sign-in is a demo (anyone can choose anyone, one shared password), so nothing stops a person from signing in as someone else.
- **Known gaps** found by the [QA run of 2027-01-01](docs/testing/qa-report-2027-01-01.md), waiting for a decision:
  - blinding: the Latest Adjudication Outcome report shows signed answers before the outcome (D-02); an adjudicator taken off a review can still open the case (D-04); an adjudicator's Case record shows who the other reviewer is (D-10);
  - de-identification: identifiers typed into an uploaded file name are not checked (D-01); the German label "Versichertennummer" is not recognised (D-03); the site can keep a date of birth visible with a reason (D-05).
- **Before real data:** the system would need IT and privacy review, a restricted production setup, provider data-processing terms, and validation.
- **AI-1** sends unredacted page images to the AI provider. It is for synthetic data only and never replaces the rule-based detectors.

## License

© 2026 Devashish Juyal. All rights reserved: the code is published for viewing only, and using, copying or changing it needs written permission ([LICENSE](LICENSE)). Synthetic data only; see the compliance notes above before any real use.
