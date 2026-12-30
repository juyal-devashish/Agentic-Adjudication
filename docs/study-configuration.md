# Study configuration (P-69)

How a study is set up and changed from the app's own screens, without code. This covers the
configuration model, what each setting changes in the engine, the defaults, how it maps to the
specification, and the questions still open for Nirav.

Synthetic data only. The mechanics are shown; nothing here is validated (no Part 11 / Annex 11
claim).

## 1. Who does what

| Role | On *Study configuration* |
|---|---|
| Database Programmer | Edit the draft tab by tab, see the go-live check, submit a version with a reason, approve or reject a version someone else submitted (CFG-02), move a case in progress to another version |
| Admin (P-74) | Read the version in force and approve or reject a submitted version (CFG-02); never edit or submit |
| Everyone else in the study | Read the version in force, its history and every change. No edit controls |

A Database Programmer creates a study under *Studies* (P-67), adds its
members, builds its forms under *Study forms* (P-62, P-66), then sets it up here.

## 2. The model

One configuration per study, in five sections (`adjud/study_config.py`, Pydantic models,
`extra=forbid`):

| Section | Holds |
|---|---|
| `qualification` | Which AE records become cases: `match` (all / any), `rules` (the declarative rule nodes of `adjud/rules.py`), `lists` (named code lists) |
| `flow` | The four steps after intake and de-identification, in fixed order, each on or off and with its form; the "adjudication required?" rules |
| `assignment` | The strategy, who assigns by hand, adjudicators per case, pools, site countries, pool rules, the default pool |
| `ai` | On or off; calls and tokens a month for the study and for each person |
| `edc` | The source system, the *names* of the environment variables for its connection, the field mapping, and when to pull |

### Storage and audit

Everything is under `data/studies/<STUDY>/`:

- `config.jsonl`: the hash-chained log, checked by `tools.verify_log` like every other log.
  - `config.draft_saved`: who, when, the section, and each setting's old and new value.
  - `config.submitted`: a draft sent for approval, with the reason and the changes.
  - `config.published`: the approved version, the reason, the changes since the previous
    version, who submitted it, who approved it and, when set, its effective date.
  - `config.rejected` (with the reason) and `config.withdrawn`: a submission that did not
    become a version; the draft stays for its author.
  - `config.case_migrated`: a case moved to another version, with the reason.
- `config/draft_NNNN.json`, `config/submitted_NNNN.json` and `config/vN.json`: each draft,
  submission and version, written once and never overwritten, referenced from the log by path
  and SHA-256.

### Versions and cases in progress

- Before the first version, a study runs on its configuration folder
  (`data/config/<STUDY>/`), exactly as it did before P-69. The draft starts from those
  settings; see the defaults in §4.
- A version needs two people (CFG-02, P-70, P-74): a Database Programmer submits the
  draft with a reason, and the Admin or another Database Programmer approves it or rejects it with a
  reason; the author can withdraw it. One submission waits at a time. The screen warns when
  the study has only one person who could approve.
- The approver may set an effective date and time (UTC). Until then the version before stays
  in force for new cases; *History* marks the new one *scheduled*. Without a date it is in
  force at once.
- A case created while a version is in force records it (`config_version` on `case.created`)
  and keeps it. Approving version 2 changes nothing for that case.
- The Database Programmer can move a case to another version on the *History* tab, with a
  reason. This writes a `flow.migrated` event on the case and a `config.case_migrated` entry in
  the configuration log. The move applies from the case's next step on.

Which version each part of the engine reads:

| Part | Version read |
|---|---|
| Qualification at import | The version in force at the time of the import (new and changed records) |
| Flow steps, assignment, the adjudication form | The case's own version |
| AI governance | The version in force at the moment of the call. It is a spend control, so it applies to every case at once |
| EDC pulls and schedule | The version in force |

## 3. What each setting does in the engine

### 3.1 Forms

The study's AE, adjudication and safety assessment forms are built and published under *Study
forms*; the *Forms* tab lists them. Each flow step that uses a form names it (§3.2). With no
form named, the adjudication step uses the latest published adjudication form, as before. The
safety assessment step uses a form only when it names one (P-70, Nirav's Q8): the Safety
Specialist then fills it at the Quality Check, and the one signature that passes QC and the
narrative covers the answers too (`safety/assessment_vN.json`, listed in the Flow 3 manifest).
With none named the Quality Check is as before.

### 3.2 Flow steps

The order is fixed: safety assessment, adjudication required?, adjudication, Chair's signature.

| Step | Can be switched off? | Effect |
|---|---|---|
| Safety assessment (the Safety Specialist's Quality Check) | No: the Safety Specialist signs every case (P-37) | Its form is recorded. The Quality Check screen still uses the document checklist, not this form (open question 8) |
| Adjudication required? | Yes (off by default) | When on, the runner tests the case (AE record, demographics, the qualification code lists) against the step's rules once the case is ready for adjudication (`Flow3.decide_required`). The result is logged as `adjudication.required_checked`. A case that fails the rules is not closed by code (P-70): the Safety Specialist gets a task and a notice, and on the case's *Adjudication needed?* tab either signs that it needs no adjudication (`adjudication.not_required`, with a reason; the case closes and the dashboard counts it as "reviewed, not adjudicated") or sends it to adjudication anyway (`adjudication.required_overridden`, with a reason) |
| Adjudication | No | The adjudicators answer the form the step names (`Flow3.study_form`). The form is fixed for the round, as before (ADJ-01) |
| Chair's signature | Yes | When off, the outcome is derived from the signed answers and exported without the Chair's sign-off (`Flow4.derive_outcome`, `signed_off: null`). No sign-off notice goes to the Chair |

### 3.3 Qualification rules

The rules editor writes the same declarative rules the eligibility file used: a condition tests
one field (equals, not equals, in or not in a code list, filled in, a date on or after or before
another field's date, or within N days of it), and groups combine conditions with all or any.
There is no `eval`. Each import logs the rule set (`<STUDY>-QUAL`) and its version with every
record's result in `data/intake/evaluations.jsonl` (`IntakePipeline.qualification`).

### 3.4 Assignment

| Strategy | Who picks (`Flow3.candidates`, `Flow3.auto_assign`) |
|---|---|
| By hand | The roles chosen (Data Manager, Safety Specialist, or both) on the *Assignments* tab, as before |
| In turn (round-robin) | The runner, in pool order, starting one further on for each case assigned |
| Fewest open reviews | The runner: the adjudicators with the fewest open reviews in the study, counts only |
| By rule | The runner: the first rule the AE record matches (field is value) chooses a pool, else the default pool |
| By site or country pool | The runner: the pool listing the case's site, or its country (via *Country of each site*) |

In every strategy:

- An adjudicator affiliated with the case's site is never chosen (ASN-03).
- Each case has two adjudicators, because the engine compares two independent reviews (open
  question 2).
- An automatic choice is an event by `system:assignment`, never a signature.
- When a pool has fewer than two eligible adjudicators, the case is flagged `assign_by_hand`
  and the Data Manager is asked to assign it.

### 3.5 AI governance

`Gateway.blocked()` in `adjud/ai/gateway.py` runs before any AI call, in every mode. The call is
blocked when:

- AI is off for the study;
- a limit is 0;
- or the month's calls or tokens have reached a limit (for the study, or for the person a
  Agent turn acts for).

A published "off" wins over `ADJUD_AI_MODE`. When a call is blocked:

- the step takes its manual path, which every AI step already has: the Safety Specialist writes
  the narrative, a person reads the documents;
- the note says why, e.g. "AI is switched off for this study; continuing without AI";
- the block is logged as a ledger line with mode `blocked` in `data/ai/usage.jsonl` and an
  `ai.blocked` event on the case.

How the limits count:

- Every ledger line now names its study, and an Agent turn names its person.
- Calls and tokens count per calendar month (UTC), from the ledger.
- Replayed answers count as calls, because they stand in for live ones. Blocked attempts don't
  count.
- Runner calls (the Quality Check agents) count toward the study's limit only.

Turning AI on allows it. Whether it runs recorded (`replay`) or `live` answers is still the
server's setting (`study.yaml` `ai.mode`, or `ADJUD_AI_MODE`). The go-live check warns when AI
is allowed but the server runs it off.

### 3.6 EDC integration

`adjud/edc_pull.py`, the runner and `adjud/api/routes_config.py` handle this.

| Setting | Effect |
|---|---|
| Source system | *Synthetic EDC*: the mock EDC (`data/edc_mock/`). A study other than the Demo Study gets its own synthetic subjects (the Demo Study's, under its code) at its first pull. *Medidata Rave* / *another EDC with an API*: a stub. Pulls are refused until the named environment variables are set, then the synthetic EDC answers in their place. *No connection*: pulls are refused, and records come only by file upload |
| Connection | The names of the environment variables (e.g. `RAVE_URL`, `RAVE_SECRET`). The values stay in `.env` and are never read into the configuration, the log or the screen |
| Field mapping | An EDC field mapped to an AE form variable is renamed, on pull, to the import column that variable is filled from (`ae.<column>` on the published AE form) |
| When to pull | *Only when someone pulls* (the Data Manager's **Pull AE records now** on *AE import*); *Every N minutes* or *Once a day at HH:MM UTC* (the runner, `Runner.scheduled_pull`); *Live, when the EDC calls us*: `POST /api/edc/<STUDY>/webhook` with header `X-Webhook-Token` equal to `ADJUD_EDC_WEBHOOK_TOKEN` |

Pulls go to the study's own import queue (`inbox/<STUDY>/` for any study but the first). Before
this, every pull went to the first study's queue.

### 3.7 The same fields whatever the source

Every case is checked against the study's published AE form, whether it came from a file, an
EDC pull or manual entry (`IntakePipeline.source_check`). The check flags:

- a form field whose source column is absent, or that is required and empty (*missing*);
- a column neither the form nor the import template knows (*extra*).

A flagged case gets a `case.flagged` event (`source_fields`) with its origin, the form version
and the lists.

### 3.8 The go-live check

`adjud/study_setup.py` checks the draft together with the study's forms and members. A
*must fix* finding blocks submitting and approving a version:

- no published AE or adjudication form;
- a step naming a form that is not published;
- "adjudication required?" on without rules;
- fewer than two adjudicators;
- nobody holds the role that assigns by hand;
- pools without adjudicators, or with someone who is not an adjudicator in the study;
- the Chair's signature on with no Chair;
- a connected EDC without the names of its address and secret variables;
- a field mapped to a variable that is not on the AE form.

A *check* finding only warns:

- no qualification rules;
- a pool too small;
- a site in no pool;
- no default pool;
- AI off, or allowed while the server runs it off;
- connection variables or the webhook token not set yet.

## 4. Defaults (before anything is published)

| Setting | Default |
|---|---|
| Qualification | The study's `eligibility_rules.yaml` |
| Flow | All steps on except "adjudication required?" |
| Assignment | By hand, by the Data Manager (and the Safety Specialist if `study.yaml` `adjudication.safety_specialist_assigns`) |
| AI | On if the server runs AI (`ADJUD_AI_MODE`, else `study.yaml` `ai.mode`, is not `off`), so a demo with recorded or live AI keeps it in its first version; no limits beyond the budget in `study.yaml` |
| EDC | The synthetic EDC; pulled only on demand; *every N minutes* starts at `inbox_poll_minutes` |

## 5. Against the specification

| Requirement | Status in the demo |
|---|---|
| CFG-01 Versioned configuration per study | Covered for eligibility rules, EDC mapping, form choice, workflow options, AI switches and the adjudicator pool. The related-data list, document checklist, dossier order, narrative template, service levels and notification matrix are still files in `data/config/<STUDY>/` |
| CFG-02 Second approver and effective date; cases keep their version unless migrated | Built (P-70, assumed answer to open question 1): one person submits, a different one approves with an optional effective date, or rejects; versions, pinning and audited migration as before |
| CFG-03 Export and import | Not built. Each version is a JSON file under `data/studies/<STUDY>/config/` |
| ADJ-14 Workflow options | The Chair's signature and "adjudication required?" can be switched |
| ASN-01 Automatic assignment (round-robin or workload) | Built, plus pools by rule and by site or country |
| ASN-03 Conflict of interest; configurable country exclusion | The site exclusion always applies. Countries are used to choose pools, not to exclude |
| ASN-04 Specialty matching | Possible with *by rule* (e.g. a preferred-term code sends the case to a cardiology pool) |
| INT-01 Pluggable EDC adapter | A synthetic adapter and a stub for connected systems. No real vendor connection |

## 6. Open questions for Nirav, and the answers assumed meanwhile (P-70)

On 18 Dec 2026 Devashish asked to build on best guesses rather than wait. Where the
specification answers a question it decides; where it is silent, today's behaviour stays.
Each row is an assumption Nirav can overturn.

| # | Question | Assumed answer | Why | Built |
|---|---|---|---|---|
| 1 | Second approver and effective date | Yes to both: a second person (the Admin or another Database Programmer, not the one who submitted it; P-74) approves a version, and it takes effect from a date and time they set, now by default | CFG-02 is a Must: "a second person's approval and an effective date" | Built, Step 41 |
| 2 | More than two adjudicators per case | No: two, as today | ADJ-14 asks for one or two independent reviewers, never three | No change |
| 3 | Whose AI limit runner calls count against | The study's only, as today | The spec is silent | No change |
| 4 | Whether recorded (replay) answers count | Yes, as today | The spec is silent; counting them keeps a replay demo within the same limits as a live one | No change |
| 5 | Whether the Database Programmer chooses the AI mode | No: the server's setting decides between recorded and live answers, as today | The spec is silent; keys and cost stay with whoever runs the server | No change |
| 6 | Who assigns by hand | The Data Manager, the Safety Specialist and now the CEC Coordinator can be chosen | ASN-02: "The CEC Coordinator can assign manually" | Built, Step 41 |
| 7 | Re-testing records logged as not eligible | No automatic re-test, as today | The spec is silent; a re-import tests them again | No change |
| 8 | The safety assessment form at the Quality Check | Yes: the Safety Specialist fills the study's safety assessment form at the Quality Check stop, covered by the same signature, when the study's configuration names the form on its safety assessment step | P-66 gave the form its own kind so that it is filled; its step names it | Built, Step 41 |
| 9 | Step order | Fixed, as today | No study needs another order yet | No change |
| 10 | "Adjudication required?" closing a case | A person decides: the Safety Specialist signs that the case needs no adjudication, or sends it on | P-37: deciding that a case needs no adjudication is a medical judgement | Built, Step 41 |
| 11 | Limits on moving cases | None beyond today's (a reason, an existing version) | The spec is silent (CFG-02 only says "explicitly migrated") | No change |

Also assumed: the Data Manager's dashboard tiles mean what P-68 says ("awaiting safety
assessment" is the Quality Check, "signed" the Chair's sign-off), and every Teams notice goes
to the one shared channel for now ([teams-outlook-requirements.md](teams-outlook-requirements.md)).
