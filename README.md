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

**[See the diagram: who does each step →](https://claude.ai/artifact/9ewxNaSGeizjJe7mRJWyxG)**

- **The problem:** in a clinical trial, a panel of doctors confirms serious events such as heart attacks and strokes. Getting each case ready for them takes days of manual work.
- **What this does:** it prepares each case (collects the records, hides patient details, checks the package, drafts a summary) and then runs the doctors' review.
- **Who does what:** AI does the reading and writing. Code checks every AI answer before it is used. People approve every decision, and the doctors' medical review uses no AI.

> [!WARNING]
> **Synthetic data only.** Every patient, identifier, hospital and drug in this repository is invented. This is a proof of concept. It is not validated, makes no 21 CFR Part 11 or EU Annex 11 claim, and has no real authentication. Never use it with real patient data.

---

## Why

In a clinical trial, serious adverse events (AEs) such as heart attacks, strokes and deaths are confirmed by a **Clinical Events Committee** of independent physicians. Before they can review a case, someone has to:

- decide which AEs need adjudication;
- chase the hospital site for discharge summaries, ECGs and lab results;
- black out every patient identifier;
- check that the package is complete and consistent;
- write a neutral case narrative.

Today this is mostly done by hand, in spreadsheets and e-mail, and it takes days of work per case.

**Agentic Adjudication automates that preparation.** It is built on one rule:

> **Agents do the work between the people's steps. Deterministic code decides whether an agent's answer can be used. Anything that needs medical judgement is done and signed by a person.**

An AI answer never moves a case on its own. It must match its schema, every quote it cites must be found on the page it names, its confidence must reach the study's threshold, and every rule check must pass; otherwise it is shown with the reasons it failed. A usable answer prepares the person's step: the Safety Specialist signs the quality check (or the query to the site) and the narrative on every case. The site's submission and every adjudication decision stay human electronic signatures.

## Product vision

The full module covers four flows. `main` implements all four end to end; **Flows 3 and 4** are plan P-41 to P-53.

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
| 3 | **Adjudication:** the Data Manager assigns the adjudicators (P-65), two blind reviews compared by code, Adjudicator 3 on disputed fields, committee consensus signed by the Chair, more data back through Flows 1–2 | ✅ Built; no AI (P-49) |
| 4 | **Outcome:** each value traced to its signature, pharmacovigilance e-mail if related, CSV export acknowledged by a mock EDC, close, re-adjudication | ✅ Built |

## How a case moves

```mermaid
sequenceDiagram
    autonumber
    participant DM as Data manager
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
- An **AI Suggestion** on every case, ready before the Safety Specialist looks: which required documents are missing and which others would help, and a field-by-field match of the documents with the EDC (event term, onset, end, outcome, seriousness), each with its reasoning and quotes that code verifies. An agent also types letters with no title.
- A **suggested outcome**, worked out by code, not AI: a query for a failed check, a missing required document or a verified mismatch, pre-filled for the Safety Specialist; a pass when all is clear; none when the event itself is not sure. A check that failed in code can only end in a query; an AI-found problem can be overruled with a reason. See [ADR 0001](docs/adr/0001-ai-is-decision-support-at-quality-check.md).
- A **dossier** in PDF form: cover, EDC summary, then the documents in checklist order, with the subject ID on every page, bookmarks, a page map and a SHA-256.
- A **narrative agent** drafts facts-only statements, each quoting a dossier page, before the review. Code checks that every quote is found and no forbidden wording (causality, relatedness, allocation) is used. The Safety Specialist edits it at the same stop and signs it with the QC pass; the Case record shows what changed from the draft.
- A versioned, hashed **Flow 3 handoff manifest**. It never lists anything from `documents/original/`.

**The Agent in Teams (P-58, P-71)**
- Each person talks to one Claude **Agent** in Microsoft Teams, as whoever the chat names with *act as*. It acts as that person, with that role's tools only, and sees exactly what the person sees in the app. Each person's notices go to the chats bound to them (P-73).
- It does the steps that need no signature (import, pull, drafts); every signed step gets an *Open in the app* button. A PHI gate checks every reply before it is posted, and every turn goes to a hash-chained conversation log ([ADR 0011](docs/adr/0011-the-agent-in-teams-acts-as-a-person-named-in-the-chat.md), [ADR 0012](docs/adr/0012-teams-replaces-slack.md)).

**Platform**
- An **event-sourced audit trail**: each case's only source of truth is an append-only, hash-chained `events.jsonl`. Any edited line or modified file is detected, and the state is rebuilt by replaying events.
- **One AI gateway** with modes `off`, `replay` and `live`; nothing else in the code calls the API. Agents act only through read-only local tools. Every call is recorded with its prompt version, input hash, tokens, cost and latency, and is subject to a budget cap.
- **Runs with AI off:** every step that needs judgement becomes a human task.
- **Study configuration, not code:** rules, de-identification policy, document checklist, AI switches, thresholds and the narrative template live in `data/config/<STUDY>/`.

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

**De-identification**, scored by the test kit's own harness on its synthetic corpus with OCR on:

| Document type | Identifiers removed | Clinical content kept |
|---|---|---|
| Text PDFs (English and German) | **41 / 41** | **28 / 28** |
| Spreadsheet (hidden sheet and column, comments, properties) | 8 / 8 | 3 / 3 |
| Scans, image-only, rotated, mixed and mislabelled images | **100% on every variant** (reference tool: 0–40%) | 3 items scored "lost" by the harness's OCR, intact on visual check |
| Encrypted, corrupt and unsupported files | Rejected, no output | — |

**Agents, live on `claude-opus-5-5`**: 5 full runs over 6 kit cases and 5 QC scenarios:

| | |
|---|---|
| Schema-valid answers | 40 / 40 |
| Cost | **≈ $0.30 per full demo run**, $0.02–0.06 per case (on Haiku 5.5: $0.014 per run) |
| Median latency | document type 4 s · event match 8 s · narrative 10 s |
| Repeatability | Document type and event verdicts identical in 5 of 5 runs; 25 / 25 narratives pass their citation check |
| Proposals | 4 of 6 kit cases get a pass proposal and one a query for missing documents; one gets no proposal because the agent's confidence on a poor-quality scan was 0.6–0.7. (Measured before P-37, when a pass proposal moved the case on its own; the Safety Specialist now signs every case) |
| Bug found by the evaluation | Citations from scanned pages were not being verified correctly. Fixed: 25 / 25 narratives pass |

How these were measured: `tools/deid_check.py` and `tools/ai_eval.py`, with details in [docs/plan-mvp.md](docs/plan-mvp.md), step 22.

## Quick start

### Docker (recommended)

Tesseract (English and German) and the spaCy model are built into the image.

```bash
cp -n .env.example .env                                                  # optional settings (keeps an existing .env)
docker compose run --rm runner python -m tools.reset_demo --preload    # fresh demo data: 3 cases (--all: whole kit)
docker compose up --build                                               # web app on http://localhost:8000
```

### Local

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and Tesseract (`brew install tesseract tesseract-lang`).

```bash
uv sync
uv run python -m tools.reset_demo --preload
uv run python -m adjud.runner &            # the only background process
(cd web && npm ci && npm run build)
uv run python -m adjud.api                 # web app on http://localhost:8000
```

Sign in by choosing a person; every demo person's password is `demo`, also for signatures.

## Configuration

| Setting | Where | Notes |
|---|---|---|
| AI mode | `ai.mode` in `data/config/DEMO01/study.yaml`, or `ADJUD_AI_MODE` in `.env` | `off` (default), `replay` (recorded answers, no API calls) or `live` |
| The Agent's AI mode | `ai.modes.teams_agent` in `study.yaml`, or `ADJUD_AGENT_MODE` in `.env` | `off` (default), `replay` or `live`. Its own mode: the Agent can run live while the Quality Check agents stay on `replay` (P-58) |
| API key | `ANTHROPIC_API_KEY` in the environment or `.env` | Environment only, never in config or logs. `live` without a key falls back to `off` and says so |
| Model, effort, thresholds, budget, prices | `ai:` in `study.yaml` | Pinned `claude-opus-5-5`; minimum gate confidence 0.8 |
| Agent switches | `ai.functions` | `document_type`, `qc_suggestion`, `narrative` (`event_match` retired by P-39); `phi_detection` (AI-1) is off by default because it sends **unredacted** synthetic page images |
| E-mail | `SMTP_*` in `.env` | `docker compose --profile mail up` starts Mailpit on http://localhost:8025 |
| Teams (notices and the Agent; signing stays in the app) | `NOTIFY_CHANNELS=smtp,teams`, `TEAMS_WEBHOOK_URL`, and the bot's `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID` in `.env`; `docker compose --profile teams up -d teams` | See [docs/demo-runbook.md](docs/demo-runbook.md), *Teams notices* and *The Agent in Teams* |
| Upload folders | `ADJUD_UPLOAD_DIR` | One folder per case waiting for documents |
| Study rules and policies | `data/config/DEMO01/*.yaml` | Eligibility, de-identification policy, document checklist, forbidden narrative wording |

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
- **Two writers, one interface.** The UI (human actions) and the runner (automatic steps) both write through `CaseStore`, which locks the case, validates the transition and chains the hash. The store is an interface, so a database can replace it.
- **A stable boundary between flows.** Each flow reads only the hashed manifest written by the one before it.

The production target in [docs/spec.md](docs/spec.md) §8 is FastAPI, PostgreSQL, object storage with immutability locks, a job queue, Entra ID and an isolated de-identification worker. It keeps the same workflow table, gateway and gate contracts.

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
  runner.py mailer.py notify.py
web/                React web app, served by adjud/api
tools/              reset_demo, verify_log, rebuild_state, deid_check, run_corpus,
                    ai_eval, make_flow2_fixtures, simulate_ai, drive_cases
tests/              our test suite (deterministic, never calls the API)
data/config/        study configuration and recorded AI answers (committed)
data/flow1-testkit/ synthetic corpus, ground truth, scoring harness, acceptance tests
docs/               process, build plan, specifications, UI design
```

## Development

```bash
uv run pytest                                                          # our tests
uv run python -m pytest -p tests.kit_plugin data/flow1-testkit/tests   # 53 acceptance tests
uv run ruff check . && uv run ruff format --check .                   # lint and format
uv run python -m tools.verify_log                                      # check every hash chain and file
uv run python -m tools.deid_check                                      # de-identification metrics (~45 s)
uv run --env-file .env python -m tools.ai_eval --runs 5                # live agent evaluation (real API calls)
uv run python -m tools.ai_eval --mode replay                           # free dry run on recorded answers
```

- **Tests are deterministic:** seeded fake data, an injected clock, and recorded AI answers.
- **The test kit in `data/flow1-testkit/` is the acceptance test.** It is never edited to make a test pass.
- **Conventions for contributors and coding agents** are in [AGENTS.md](AGENTS.md).

## Documentation

| Document | Contents |
|---|---|
| [docs/process.md](docs/process.md) | Every step of Flows 1 to 4: trigger, component, actor, AI use |
| [docs/plan-mvp.md](docs/plan-mvp.md) | Build plan, autonomy model, decisions log, measured results |
| [docs/mvp-spec.md](docs/mvp-spec.md) | Storage design, Flow 2 states, AI rules |
| [docs/spec.md](docs/spec.md) | Full module specification (Flows 1–4), requirements and production architecture |
| [docs/ui-design-plan.md](docs/ui-design-plan.md) | Visual system and copy rules |

## Compliance and privacy

This repository demonstrates mechanics, not a validated system.

- **Audit trail and signatures:** the hash-chained audit trail and the signing step model what Part 11 / Annex 11 require, but are not validated against them.
- **Roles:** blinding and roles are shown in the UI, not enforced.
- **Before real data:** the system would need IT and privacy review, a restricted production setup, provider data-processing terms, and validation.
- **AI-1** sends unredacted page images to the AI provider. It is for synthetic data only and never replaces the rule-based detectors.

## License

[MIT](LICENSE) © 2026 Devashish Juyal. Synthetic data only; see the compliance notes above before any real use.
