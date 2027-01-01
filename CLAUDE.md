# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

AGENTS.md (imported above) holds the shared rules for all agents: stack, git workflow, correctness rules, testing, AI-call limits and commands. This file adds only the big picture you need before touching code.

## Repository state

Check the plan's ticked boxes for progress. `adjud/` is our implementation; `data/flow1-testkit/adjud/` is the kit's *reference* intake code, kept only so the kit is self-contained. Don't import from it or edit it.

## Which document governs what

The project builds **Flows 1 to 4** on `main`: Flows 3 and 4 (adjudication, outcome, export, re-adjudication) are plan P-41 to P-53, step 27.

| Document | Use it for |
|---|---|
| [docs/plan-mvp.md](docs/plan-mvp.md) | What to build next: step order, the autonomy model (§2), decisions taken (P-01 onwards), done criteria. Wins over the specs where they differ. Check which boxes are ticked before starting work |
| Code, `tests/` and [data/flow1-testkit/](data/flow1-testkit/README.md) | Flow 1 behavior (its spec was retired after the demo; see git history before `docs/plan-mvp.md`). The kit holds the acceptance tests, the synthetic corpus with ground truth and the scoring harness |
| [docs/mvp-spec.md](docs/mvp-spec.md) | Storage design (§4), Flow 2 states (§5.2), requirements MVP-11 to MVP-15 (§8), AI rules (§9). For Flows 3–4 the plan's P-41 to P-53 and spec.md §6.5–6.8 apply |
| [docs/spec.md](docs/spec.md) | Flow 2 requirements (§6.3 QC-, §6.4 NAR-), background and requirement IDs. Don't build its production stack |
| [docs/ui-design-plan.md](docs/ui-design-plan.md) | The UI's visual system and copy rules |

## Architecture

**Event-sourced case folders, no database.** Every case is `data/cases/<id>/`. Its only source of truth is a hash-chained, append-only `events.jsonl`; `case.json` is a cache rebuilt by replaying events through the workflow table. Artifacts (original, working and redacted documents, reports, source snapshots, the handoff manifest) are separate files, referenced from events by relative path + SHA-256. Records that never become cases go to a separate hash-chained log, `data/intake/evaluations.jsonl`, so every "not eligible" result stays auditable. The Agent in Teams' actions go to a third, `data/teams/actions.jsonl`, and its turns to a fourth, `data/teams/conversations.jsonl` (P-71; the removed Slack app's pair under `data/slack/` is still verified as history, P-73). Each study's AE forms (drafts, published versions and why, P-62) go to a fifth, `data/forms/<STUDY>/forms.jsonl`. The studies and who is a member of each in which role (P-67) go to a sixth, `data/studies/studies.jsonl`, as do the people the Admin adds and their access levels (P-75). Every report downloaded goes to a seventh, `data/reports/downloads.jsonl`, and each study's configuration versions (P-69) to an eighth, `data/studies/<STUDY>/config.jsonl`. The rebuild and verify tools must cover every log.

**Many studies, kept apart (P-67).** A person signs in once and works in one of their studies at a time, in the role that study gives them. Each study has its own `FileCaseStore(study=...)`, which lists and opens only that study's cases; every flow object, the runner (`StudyRunners`, one `Runner` per study), notices and the API's `Services` are built on it. People in a study come from `adjud/studies.people()`: identities from `users.yaml`, roles from the register. Never build a store without its study, or read roles from `users.yaml` directly, in code that serves a study.

**Several writers, one interface.** The web app (`web/`, through its API `adjud/api/`, P-61) appends human actions such as uploads, corrections and signatures. The Agent in Teams (`adjud/teams_app/`) appends only unsigned steps, as the person it acts for (the data manager's import and pull, the Safety Specialist's drafts). The single `runner` loop (`adjud/runner.py`) imports from `inbox/`, runs every case sitting in an automatic state (`DEIDENTIFYING`, handoffs, the Flow 2 agent steps, the Flow 3–4 comparison and export) and sends notices. All go through `CaseStore` (`adjud/store.py`), which locks, validates the transition, chains the hash and appends. The case's state *is* the queue; there is no job system. `adjud/workflow.py` owns the transition table and `replay()`.

**Teams is where work is done in conversation; the app keeps signatures** (P-58, P-71, P-73, ADR 0005, ADR 0011, ADR 0012). Each person talks to one Agent in Teams (`adjud/teams_app/agent.py`), acting for whoever the chat names with *act as*: Claude through the gateway, acting as that person with only that role's tools (`adjud/agent/tools.py`, enforced in code). Teams may carry anything without PHI: every text the Agent posts passes the PHI gate (`adjud/agent/phi_gate.py`, the de-identification detectors) or is held with *Open in the app*. Signed steps and the screens Teams cannot show stay in the app, reached by *Open in the app*. Each person's Tasks come from one place, `Workspace.tasks` in `adjud/agent/workspace.py`. Notices go through one Notifier (`adjud/notifier.py`, P-63): the console by default, e-mail (SMTP, Microsoft Graph or a Power Automate flow) and Teams: with the bot registered, to each chat bound to the person by *act as* (P-73), else through a Workflows webhook. One composer, `adjud/message.py`, writes every notice: case ID, task and link, and a narrative link only for a Safety Specialist ([docs/teams-outlook-requirements.md](docs/teams-outlook-requirements.md)). The whole workflow must still run from the app and e-mail with Teams off and AI off.

**De-identification pipeline:** store original → validate by content → normalise (images to PDF pages) → extract text from **both** the text layer and 300 dpi OCR of every page → detect (Presidio, custom regex, label-context rules, optional known values, optional AI-1) → apply `deid_policy.yaml` (allow-list, date policy, default `dob_only`) → destructive redaction (text pages: PyMuPDF `apply_redactions`; scanned pages: flatten into an image-only page) → `scrub()` metadata → **verify from scratch** on the output file → render previews. Any residual finding blocks submission.

**Boundary between flows.** Flow 1 ends by writing `handoff/flow2_manifest.json`: redacted files, source snapshots and their hashes, and never anything from `documents/original/`. Flow 2 reads only that manifest. Keep that contract stable. Flow 2 ends the same way with `handoff/flow3_manifest.json`.

**AI layer (plan §2, step 12).** Agents run only through `adjud/ai/gateway.py` (modes `off` / `replay` / `live`) and act by calling local tools in `adjud/ai/tools.py`. `adjud/ai/gates.py` decides whether an agent result can be used. Used results prepare the Safety Specialist's one Quality Check stop: the AI Suggestion, the dossier and the narrative draft are ready before the review, and one signature covers the pass and the narrative, or a Site Query (plan P-37, P-39, ADR 0001); no gate moves a case past a medical judgement. Domain terms are in `GLOSSARY.md`. Every call is logged per case (an Agent turn about no case under `data/ai/calls/<date>/`) and in the cost ledger `data/ai/usage.jsonl`. Each function may have its own mode (`ai.modes`; `ADJUD_AGENT_MODE` for the Agent in Teams).

**Measurement is a deliverable.** The kit's `tools/make_synthetic.py` writes seeded fake PHI plus a ground-truth file. `tools/deid_check.py` scores recall, over-redaction, metadata residuals and time per page into `data/metrics/`. Text-layer PDFs must reach 100% removal. Results for scans, spreadsheets and DICOM are reported, not gated, so they can't be tuned toward a target.

**Config drives study behavior.** Everything study-specific lives in `data/config/<STUDY>/`. Eligibility rules are interpreted declaratively from YAML; other files cover which related EDC data to pull, the de-identification policy, AI switches and form definitions.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for juyal-devashish/Agentic-Adjudication (gh CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
