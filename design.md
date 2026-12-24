# Clinical Event Adjudication: system design

What the repository implements on branch `feat/teams-only` (24 Dec 2026), written as an
entry-level system design breakdown. Every claim names the file it comes from. *Inferred*
marks a conclusion I drew rather than read; **Unknown** lists what the code does not say.

Diagram: [design.png](design.png) (editable: [design.excalidraw](design.excalidraw)).

**What it is.** A proof of concept that takes an adverse event (AE) from a clinical trial's
data system through four flows: intake and de-identification (Flow 1), quality check and
narrative (Flow 2), blinded adjudication (Flow 3), and outcome and export (Flow 4)
(`AGENTS.md`, `adjud/workflow.py`). AI agents prepare work; code gates decide whether their
results can be used; people sign every medical judgement (`adjud/ai/gates.py`,
`adjud/flow2.py`). Synthetic data only (`AGENTS.md`).

**Who uses it.** The roles in `data/config/users.yaml`: site, data manager, safety
specialist, CEC coordinator, adjudicator (one may chair the committee), study admin and
database programmer. Each person's role comes from their membership of a study
(`adjud/studies.py`).

---

## 1. Functional requirements

1. **Users can bring AE records in and have cases created by rule.** A data manager imports
   an AE file, pulls from the EDC, or lets the runner pull on a schedule. Code evaluates
   each record against the study's YAML eligibility rules, creates a case for each eligible
   record and logs why every other record was refused (`adjud/intake.py`, `adjud/rules.py`,
   `adjud/edc_pull.py`, `adjud/runner.py`).
2. **Users can upload source documents and get them de-identified before anyone else sees
   them.** A site uploads files (in the app, or as one ZIP in a per-case folder). The
   system removes identifiers destructively, verifies the output from scratch, and lets the
   site review and sign the submission (`adjud/documents.py`, `adjud/deid/pipeline.py`,
   `adjud/upload_folder.py`, `adjud/api/routes_flow1.py`).
3. **Users can review, adjudicate and sign an outcome that is exported to the EDC.** A
   safety specialist signs the quality check and the AI-drafted narrative. Two blinded
   adjudicators sign answers that code compares; disputes go to Adjudicator 3, then to the
   committee. The chair signs off, and the runner exports a CSV (`adjud/flow2.py`,
   `adjud/flow3.py`, `adjud/flow4.py`).

Each person can also do the unsigned steps (import, pull, drafts, "what are my tasks?") by
chatting with the **Agent in Teams**. It acts as one person with that role's tools only
(`adjud/teams_app/agent.py`, `adjud/agent/tools.py`).

## 2. Non-functional requirements (with evidence in code)

| Requirement | Evidence |
|---|---|
| **Tamper-evident audit trail.** Every write is an append to a hash-chained log; edits are detectable | `adjud/chain.py` (SHA-256 `prev_hash`/`hash`), `adjud/integrity.py`, `tools/verify_log.py` |
| **No PHI leaves de-identification.** Redaction is destructive and re-verified; Teams text passes a PHI gate; notices carry no clinical content | `adjud/deid/pipeline.py` (verify from scratch, `blocked` on residuals), `adjud/agent/phi_gate.py`, `adjud/message.py` |
| **Crash-safe, re-runnable processing.** One lock per case; files are written before the event that references them; imports are idempotent on (study, subject, AE ID) | `adjud/store.py` docstring, `adjud/intake.py` (order of writes), `adjud/runner.py` ("safe to re-run after a crash") |
| **Works with AI off.** The modes are off, replay and live; there is a budget cap; gated results only prepare steps for people | `adjud/ai/gateway.py` (modes, `budget_usd`), `adjud/ai/gates.py`, `data/config/DEMO01/study.yaml` (`mode: "off"`) |
| **Studies kept apart.** Each study has its own store, runner and services; a case outside a person's studies returns 404 | `adjud/studies.py`, `adjud/runner.py` (`StudyRunners`), `adjud/api/access.py`. That file says this is "shown, not enforced against a determined user" |

There are no throughput, latency or availability targets in the code. The only scale fact
is one runner process for all studies (`adjud/runner.py`).

## 3. Core entities

| Entity | Where it lives | Key fields |
|---|---|---|
| **Event** (source of truth for a case) | `data/cases/<id>/events.jsonl` | `seq, at, case, actor, type, data, reason, signature, prev_hash, hash` (`adjud/events.py`) |
| **CaseState** (cache, rebuilt by replay) | `data/cases/<id>/case.json` | `case_id, state, state_since, seq, last_hash, study, subject, ae_id, flags` (`adjud/workflow.py`) |
| **Artifact** (a file an event points to) | `data/cases/<id>/documents/{original,redacted,reports}`, `dossier/`, `narrative/`, `handoff/flow2_manifest.json`, `handoff/flow3_manifest.json` | relative path + SHA-256 in the event (`adjud/store.py`, `adjud/handoff.py`) |
| **Evaluation** (every AE record, case or not) | `data/intake/evaluations.jsonl` | `key, outcome, eligible, failed_rules, rule_set, rule_version, last_modified, record_hash` (`adjud/intake.py`) |
| **Study and Member** | `data/studies/studies.jsonl` | the study's details; the member's role, site, chair flag (`adjud/studies.py`) |
| **Person** (identity only) | `data/config/users.yaml` | id, name, e-mail, bcrypt password hash (`adjud/signatures.py`) |
| **Form** (AE and adjudication forms) | `data/forms/<STUDY>/forms.jsonl` | drafts, published versions and why (`adjud/form_store.py`) |
| **Notification** | `data/outbox/*.json`, `data/outbox/delivery.jsonl` | `id, study, case_id, to, template, subject, link, created_at` (`adjud/notify.py`, `adjud/delivery.py`) |
| **AI call and cost** | `data/cases/<id>/ai/`, `data/ai/usage.jsonl` | function, mode, model, prompt version, input hash, output, valid, tokens, cost (`adjud/ai/gateway.py`) |
| **Agent turn and action** | `data/teams/conversations.jsonl`, `data/teams/actions.jsonl` | `teams_user`, the person acted for, kind, the action and its result (`adjud/teams_app/logs.py`) |
| **Study config** | `data/config/<STUDY>/` | `study.yaml`, `eligibility_rules.yaml`, `deid_policy.yaml`, `document_checklist.yaml`, `related_data.yaml`, `narrative_template.md` |

A case moves through 18 states, from `EVENT_CREATED` to `CLOSED` or `WITHDRAWN`. Nine of
them are *automatic*, so the runner moves the case on (`AUTOMATIC_STATES` in
`adjud/workflow.py`).

## 4. API (main endpoints)

Every route is under `/api`, served by FastAPI in `adjud/api/`. There are about 80 in all;
these are the ones the flows hinge on.

| Endpoint | Purpose | File |
|---|---|---|
| `POST /api/session` | Demo sign-in: pick a person; checks the bcrypt hash | `routes_core.py` |
| `GET /api/tasks` | The signed-in person's tasks in their current study | `routes_core.py` |
| `GET /api/cases/{id}` and `/timeline` | The case and its event history | `routes_core.py` |
| `POST /api/import/file`, `POST /api/import/pull` | Flow 1: import an AE file, or pull from the EDC | `routes_flow1.py` |
| `POST /api/cases/{id}/documents` | Flow 1: the site uploads documents (→ `DEIDENTIFYING`) | `routes_flow1.py` |
| `POST /api/cases/{id}/submit` | Flow 1: the site signs and submits | `routes_flow1.py` |
| `GET /api/cases/{id}/qc`; `POST .../qc/pass`, `.../qc/query` | Flow 2: the Quality Check; one signature passes it with the narrative, or sends a Site Query | `routes_flow2.py` |
| `POST /api/cases/{id}/assignments/start` | Flow 3: open the reviews for the chosen adjudicators | `routes_flow34.py` |
| `POST /api/cases/{id}/review/sign` | Flow 3: an adjudicator signs their answers | `routes_flow34.py` |
| `POST /api/cases/{id}/committee/consensus` | Flow 3: the chair signs the committee's decisions | `routes_flow34.py` |
| `POST /api/cases/{id}/outcome/sign-off` | Flow 4: the chair signs off the derived outcome | `routes_flow34.py` |
| `POST /api/edc/{study}/webhook` | The EDC asks for a pull (token in a header) | `routes_config.py` |

Signing routes take the person's password in the request body (`routes_flow2.py`,
`adjud/signatures.py`). Every path outside `/api` serves the built React app
(`adjud/api/app.py`).

## 5. High-level design

Three processes run one Docker image (`docker-compose.yml`, `Dockerfile`): **web**, the API
plus the React build; **runner**, the background loop; and **teams**, the Agent's bot,
under the `teams` profile. All three mount the same `data/` folder. There is no database
and no queue: *a case's state is its queue* (`CLAUDE.md`, `adjud/runner.py`). Mailpit is an
optional local mailbox (`mail` profile).

**FR1: AE records become cases**
1. A file reaches `data/inbox/`: the data manager uploads it, the EDC pull writes it from
   the mock EDC (`data/edc_mock/`, CSV files), or the webhook asks for a pull
   (`adjud/edc.py`, `adjud/edc_pull.py`, `routes_config.py`).
2. The runner's tick tells the data manager a file is waiting, then imports it, or the data
   manager imports it on demand (`adjud/runner.py` `announce_waiting_files`,
   `import_inbox`).
3. `IntakePipeline` validates each row and evaluates the YAML rules declaratively (no
   `eval`). It appends an Evaluation for every record and creates a case with an
   `EVENT_CREATED` event for each eligible one (`adjud/intake.py`, `adjud/rules.py`).
4. In the same import, intake pulls the related EDC data and prior events. The
   `edc.related_data_pulled` event moves the case to `AWAITING_DOCUMENTS`, and the site is
   notified (`adjud/intake.py`, `adjud/workflow.py`).

**FR2: documents are de-identified, reviewed and signed**
1. The site uploads files in the app, or drops a ZIP in `data/uploads/<case>/`, which the
   runner imports once it stops changing. Originals are stored, and an event moves the case
   to `DEIDENTIFYING` (`adjud/documents.py`, `adjud/upload_folder.py`).
2. On its next tick the runner (or "Remove identifiers now" in the app) runs the
   de-identification library in-process (`adjud/deid/`). It validates by content, takes
   text from both the text layer and OCR, detects (Presidio, regex, label rules, optional
   AI-1), redacts destructively, scrubs metadata and verifies the output from scratch.
   A file with any residual is `blocked` (`adjud/deid/pipeline.py`).
3. The site reviews the redacted previews, adds or removes redactions and signs. The runner
   then writes `handoff/flow2_manifest.json`, which lists only redacted files and source
   snapshots, with hashes (`adjud/handoff.py`).

**FR3: QC, adjudication, outcome**
1. The runner starts the QC from the manifest. It runs deterministic checks, then the AI
   Suggestion, builds the dossier PDF and drafts the narrative, all before the safety
   specialist looks (`adjud/flow2.py`, `adjud/qc.py`, `adjud/dossier.py`). Each AI result
   goes through the gateway and a gate (`adjud/ai/gateway.py`, `adjud/ai/gates.py`).
2. The safety specialist signs once (QC pass and narrative) or sends a Site Query back
   through Flow 1. The runner writes `handoff/flow3_manifest.json` (`adjud/flow2.py`).
3. The data manager picks the adjudicators. Each one signs blinded answers from the study's
   published adjudication form. The runner compares them and routes disagreements to
   Adjudicator 3, then the committee (`adjud/flow3.py`). No AI takes part in Flows 3–4.
4. The chair signs off. The runner derives the outcome, writes a CSV to `data/exports/edc/`
   and writes the mock EDC's acknowledgement, which closes the case (`adjud/flow4.py`).

**Across all flows: notices and the Agent in Teams**
- Every notice is queued in `data/outbox/` with the case ID, task and link. The runner's
  Notifier delivers it through the channels in `NOTIFY_CHANNELS`: console, e-mail (SMTP,
  Microsoft Graph or Power Automate) and Teams (bot to each bound chat, else a Workflows
  webhook). Each try is recorded in `delivery.jsonl` (`adjud/notifier.py`,
  `adjud/mailer.py`, `adjud/microsoft.py`, `adjud/message.py`).
- In Teams, a person chats with the bot over Socket Mode. The Agent works out whom it acts
  for ("act as …"), calls Claude through `Gateway.converse` with that role's tools, passes
  every reply through the PHI gate and answers with an Adaptive Card that has *Open in the
  app* (`adjud/teams_app/app.py`, `adjud/teams_app/agent.py`, `adjud/agent/`).

## 6. Deep dives

### 6.1 Event-sourced case folders on plain files, no database
**What.** A case is a folder. Its only truth is `events.jsonl`, append-only and hash-chained.
`case.json` is a cache that `replay()` rebuilds through the transition table. Artifacts are
written first, atomically and never overwritten; the event that references them by SHA-256
comes second. The same `ChainedLog` backs the intake, studies, forms and Teams logs
(`adjud/store.py`, `adjud/chain.py`, `adjud/workflow.py`, `adjud/integrity.py`).

**Why.** Audit is the product: `tools/verify_log.py` detects any edited event or modified
file, and `tools/rebuild_state.py --check` proves the cache matches the log. There is no
server to run, and the state of each case is visible on disk.

**Trade-offs.**
- No queries across cases: listing reads every folder.
- One runner, and per-case file locks on a shared volume, so scaling out means a real
  store.
- The `CaseStore` interface exists so a database can replace `FileCaseStore` later
  (`adjud/store.py`, `AGENTS.md`).

### 6.2 "Agents act, code gates, people sign"
**What.** Every Claude call goes through one module, `adjud/ai/gateway.py`, the only file
that imports the Anthropic SDK. It has three modes:
- *off*: no call.
- *replay*: recorded outputs keyed by input hash, so tests never call the API.
- *live*: real calls, with a budget cap.

Outputs are schema-validated and retried. `adjud/ai/gates.py` uses a result only if its
schema is valid, every citation is found on the page it names and its confidence is at or
above the study's threshold. Used results only *prepare* the safety specialist's single
signed stop (`adjud/flow2.py`). The Agent in Teams' tools enforce the role in code, and it
does only unsigned steps (`adjud/agent/tools.py`).

**Why.** Fewer people are needed, while no medical judgement or signature is ever
automated. The whole workflow still runs with AI off (the committed `study.yaml` has
`mode: "off"`).

**Trade-offs.**
- The gate checks form (schema, citations, confidence), not clinical correctness, so a
  person must still review everything.
- Live calls cost money and add latency (about 11 s per Teams reply, per
  `docs/demo-runbook.md`). Replay needs recorded outputs for every input.
- Hand-written replays are labelled *simulated* (`adjud/ai/gateway.py`).

### 6.3 Destructive de-identification with independent verification, as a hard boundary
**What.** PHI is removed before any downstream role sees a document:
- Text is extracted from both the text layer and 300 dpi OCR.
- Several detectors run, and the study's `deid_policy.yaml` is applied.
- Text pages are redacted with PyMuPDF `apply_redactions`; scanned pages are flattened to
  images. Then metadata is scrubbed.
- Detection runs again on the output file. Any finding blocks submission
  (`adjud/deid/pipeline.py`, `adjud/deid/pdf.py`, `adjud/deid/policy.py`).

The Flow 2 manifest never lists `documents/original/` (`adjud/handoff.py`). Notices and Teams
text follow the same rule (`adjud/message.py`, `adjud/agent/phi_gate.py`).

**Why.** A covered-up rectangle leaves the text underneath. Verifying from scratch catches
what the first pass missed. AI may add findings but never remove them.

**Trade-offs.**
- OCR on every page is slow (`tools/deid_check.py` reports time per page).
- Over-redaction is possible and is measured, not gated.
- Only text-layer PDFs have a hard 100% target; scans, spreadsheets and DICOM are reported
  only (`AGENTS.md`).
- AI-1, if switched on, sends unredacted page images to the provider, so it is limited to
  synthetic data (`adjud/documents.py` `_ai_phi`).

---

## The diagram, box by box

There are 11 boxes, one more than the target of about 10. I kept them because merging any
two would hide a real boundary.

| Box | Repo source | Grouped into it |
|---|---|---|
| Web browser | `web/src/` (React, Vite, Mantine) | Every screen |
| Microsoft Teams | `adjud/teams_app/app.py` (the activities it receives) | 1:1 chats and channels |
| web | `docker-compose.yml` service `web`, `adjud/api/` | All 8 route modules, sign-in, the built `web/dist` |
| teams | service `teams` (profile `teams`), `adjud/teams_app/`, `adjud/agent/` | Workspace, role tools, PHI gate, chat bindings |
| runner | service `runner`, `adjud/runner.py` | Intake, the de-identification library (`adjud/deid/`), upload folders, EDC pull, Flows 2–4 steps, the Notifier |
| CaseStore + ChainedLog | `adjud/store.py`, `adjud/chain.py`, `adjud/workflow.py` | The transition table, replay, and the studies, forms and Teams logs that use `ChainedLog` |
| AI Gateway | `adjud/ai/gateway.py`, `adjud/ai/gates.py`, `adjud/ai/functions.py` | Prompts, replays, the budget |
| E-mail and Microsoft 365 | `adjud/mailer.py`, `adjud/microsoft.py`, service `mailpit` | SMTP, Graph, Power Automate, Teams Bot Connector, Workflows webhook |
| data/cases/<id>/ | `adjud/store.py`, `adjud/paths.py` | Events, case.json, documents, dossier, narrative, handoff, ai |
| data/ logs and files | `adjud/paths.py`, `adjud/intake.py`, `adjud/studies.py`, `adjud/form_store.py`, `adjud/teams_app/logs.py`, `adjud/edc.py`, `adjud/notify.py` | Every other folder under `data/`, including the mock EDC |
| Anthropic API | `adjud/ai/gateway.py` (the only `anthropic` import) | |

Two simplifications in the arrows:
- **"automatic steps, imports, export".** The runner's arrow into CaseStore also stands for
  the runner reading `inbox/`, `uploads/` and `edc_mock/`, and writing `outbox/` and
  `exports/edc/`, directly by path (`adjud/paths.py`, `adjud/upload_folder.py`,
  `adjud/flow4.py`).
- **web to the AI Gateway is not drawn.** The web process calls the gateway only when the
  site presses "Remove identifiers now" with AI-1 switched on (`routes_flow1.py`
  `process_now` → `adjud/documents.py` `_ai_phi`).

Teams cards that reach a chat come back to the Teams box on the left; that return loop is
left out to keep the flow left to right.

## Not built yet (suggestions, not in the diagram)

- A database behind `CaseStore` and a job queue, for more than one runner.
- Real sign-in (SSO) and enforced access; today sign-in picks a synthetic person
  (`adjud/api/access.py`, `adjud/api/app.py` refuses `APP_ENV=production`).
- A real EDC connection: the Medidata Rave setting is a stub that falls back to the mock
  EDC (`adjud/edc_pull.py`); export is a file only (P-50 in `docs/plan-mvp.md`).
- Validated electronic signatures (Part 11 / Annex 11): not claimed (`AGENTS.md`).
- The three-container AWS split is not on this branch.

## Where docs and code disagree

1. **Model size.** `AGENTS.md` says the pinned model is "a small model by default", but
   `data/config/DEMO01/study.yaml` pins `claude-opus-5-5`. Decision P-26 in
   `docs/plan-mvp.md` records the switch from Haiku to Opus on 2026-11-12, so `AGENTS.md`
   is out of date.
2. **Webhook location.** `adjud/edc_pull.py` says the EDC webhook is in
   `adjud/api/routes_edc.py`; that file does not exist. The route is in
   `adjud/api/routes_config.py`.
3. **Which logs use `ChainedLog`.** The `adjud/chain.py` docstring names only the case
   events and the intake log; the studies, forms and Teams logs use it too.
4. **Leftover folder.** `ui/` holds only an untracked `__pycache__`; it is not a component.

## Unknown

- **Deployment beyond Docker Compose on one machine.** No other infrastructure files are on
  this branch.
- **Load, latency or availability targets:** none in code or config.
- **Teams notices to a person's own chat.** They are built and unit-tested
  (`adjud/microsoft.py` `TeamsBotChannel`), but no card has yet been seen arriving in a
  bound chat live (Step 44, unticked, in `docs/plan-mvp.md`).
- **Teams Socket Mode outside the demo tenant.** It is marked preview, for development
  (`adjud/teams_app/__main__.py`).
- **Real AI accuracy beyond the plan's recorded step-22 results.** Not re-measured here.
