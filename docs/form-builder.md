# AE form builder: design note

Nirav (11 Dec 2026): the first thing the adjudication team needs is a way to build the adverse event (AE) form that holds each case's data, filled from the EDC when the case is created. Fields differ per study, so people build the form themselves, as in Microsoft Forms: add fields, set their attributes, name each one's variable, and map it to the EDC data and the metadata. A form library lets them start a study's form from an earlier one. Nirav will send sample forms; until then the library holds synthetic templates. Decision P-62 in [plan-mvp.md](plan-mvp.md).

## 1. What the specs already say

| Source | Says | Consequence here |
|---|---|---|
| production-requirements CON-09 (spec.md MNF-07) | All study-specific behaviour comes from configuration, not code | No AE field is named in the code. Each study's form, its fields and their mapping are data |
| production-requirements CFG-01; spec.md CFG-01, CFG-02 | Each study has a versioned configuration, including "form definitions"; a change needs a second approver and an effective date; cases in progress keep their version | A published form version never changes; a change makes a new version; a case keeps the version it was filled with. The second approver and effective date are not built (assumption A7) |
| production-requirements AUD-01 to AUD-03; CON-05 | Who, what, when and why for every change to a regulated record or to configuration, in an append-only, hash-chained log | Every form change is an entry in a hash-chained study log, with a reason for each published version; filling a case's form is a case event |
| production-requirements INT-04, INT-08; spec.md §11.2 | Each AE record is stored as an immutable, hashed snapshot; the related EDC data the study names is pulled when the case is created | These two files (`source/ae_snapshot_v<n>.json`, `source/related_data.json`) are what a form field can be filled from |
| spec.md §11.4; plan P-43 | Adjudication forms are versioned definitions (`id`, `label`, `type`, `options`, `required`); a copy is stored in the case, so the version is fixed | The AE form uses the same vocabulary and the same binding: a copy of the version is stored in the case |
| production-requirements §4 roles; spec.md Appendix A | The Study Administrator does study configuration; the Data Manager imports AE data and enters manual events | The Study Administrator returned (P-62, partly reversing P-25) to build and publish forms; since P-74 and P-75 only the Database Programmer does. The Data Manager fills the case's form |
| production-requirements §2 | Data collection is out of scope: "the data is already captured in the EDC" | **A form people fill in is data collection.** Question 1 for Nirav (section 8). Here the form is mostly filled from the EDC; people only complete or correct it |

## 2. Data model

A **form** belongs to a study and has a stable `form_id` (e.g. `ae_generic`). It has a **draft** (the working copy, which the Database Programmer edits) and zero or more **published versions** (1, 2, …), which never change. A **template** in the library has the same shape and lives in `data/config/form_library/<template>.yaml` (committed configuration).

```yaml
form_id: ae_generic          # letters, digits, underscore
title: Adverse event
description: One line on what the form is for
sections:                    # shown in this order
  - title: Event
    fields:                  # shown in this order
      - id: AETERM           # the variable name: unique in the form, [A-Za-z][A-Za-z0-9_]{0,31}
        label: Event term (as reported)
        type: text           # text | long_text | number | date | enum | multi_enum
        required: true
        help: The term the site reported, before coding
        options: []          # enum and multi_enum: [[value, label], ...], the codelist
        validation: {}       # max_length (text); min, max, integer (number); not_in_future (date)
        source: ae.ae_term   # where the case's data fills it from (section 4); empty: none
        cdisc: AE.AETERM     # metadata: CDISC domain and variable (free text, optional)
```

- **Variable name (`id`)** is the field's name in the stored values, in exports and in the database. It must be unique in the form and match `^[A-Za-z][A-Za-z0-9_]{0,31}$` (assumption A3: SAS and SDTM limit names to 8 characters; we allow 32 until the sample forms show the convention).
- **Codelist (`options`)**: value and label pairs. The value is what is stored and what the EDC sends (`RECOVERED`), the label is what people read (`Recovered`). Values must be unique in a field.
- **Validation** is a closed set of checks, no free expressions (CON-10 and the no-`eval` rule).
- **Mapping:** `source` says where the case's data fills the field from; `cdisc` records the target metadata. Neither changes how the field is validated.
- **Version file** (published): the definition plus `version`, `published_at`, `published_by`, `reason` and `based_on` (the template or the version it was copied from). Canonical JSON, hashed.

## 3. How a study gets a form, and versions

1. The Database Programmer opens **Forms**, then either **Start from the library** (copies a template's fields into a new study form: they are the draft's starting point, and the template is unchanged) or **Start from scratch** (an empty draft).
2. They edit the draft: add, remove and reorder sections and fields, set each field's attributes, and preview the form as the Data Manager will see it. **Save draft** keeps it unpublished; nothing in a case changes.
3. **Publish** checks the draft (variable names unique and valid, codelists for choice fields, sources that exist) and, if it passes, asks for a reason and writes version *n + 1*. The study's cases now use that form.
4. To change a published form, they edit the draft again and publish version *n + 2*. **A published version is never edited in place.** Cases already filled with version *n* keep it (section 5).

A study uses one AE form at a time: the form most recently published (assumption A5; Nirav may want one form per event type).

**Audit.** The study's forms log, `data/forms/<STUDY>/forms.jsonl`, is append-only and hash-chained like a case log. Entries: `form.created` (from template *x* or from scratch), `form.draft_saved`, `form.published` (version, reason). Each entry carries who and when; draft and version files are written first and referenced by path and SHA-256, never overwritten. `tools.verify_log` checks the chain and every referenced file. The demo reset clears it.

## 4. Filling from the case's data

A field's `source` names one value the case already holds. The list of sources is built from data, not code:

| Source | From | Example |
|---|---|---|
| `ae.<column>` | the latest AE snapshot (INT-04); the columns are the import template's (spec.md §11.2) | `ae.ae_term`, `ae.onset_date`, `ae.end_date`, `ae.serious`, `ae.seriousness_criteria`, `ae.severity`, `ae.outcome`, `ae.relatedness_investigator`, `ae.pt_code`, `ae.soc_code`, `ae.meddra_version`, `ae.subject_id`, `ae.site_id`, `ae.ae_id` |
| `demographics.<field>` | the related EDC data (INT-08); the fields are those the study's `related_data.yaml` names | `demographics.age`, `demographics.sex`, `demographics.first_dose_date` |
| `case.<field>` | the case itself | `case.case_id`, `case.site_name` |

How values are filled:

- Text, long text, number and date: the value as the EDC sent it (dates are ISO already).
- One choice: the EDC code if it is in the codelist, else the field is left empty with a note: "The EDC value UNLIKELY is not in this field's codelist".
- Several choices: the EDC value split on `;`, each part checked as above.
- A field without a source, or whose source has no value, starts empty.
- Each stored value records its origin: **EDC** (unchanged from the filled value) or **entered** (typed or changed by a person).

## 5. The case side

- The Data Manager opens the case's **AE form** tab: the study's current form, filled from the case's data. They complete or correct it and **Submit**. The Safety Specialist and the CEC Coordinator see it read-only. Sites get no tab (assumption A6). Adjudicators read it, read-only, on their review, as it stood when the reviews opened (P-66).
- Submit validates every field (required, codelist, type, limits) and answers with each problem next to its field.
- **Binding (CFG-02, P-43):** at the first submission, a copy of the form version is stored in the case (`forms/ae_form_<form>_v<n>.json`) and referenced by path and SHA-256 from the event. From then on the case uses that version, even after a newer one is published. A case not yet submitted shows the current version (assumption A4: binding at case creation would need a change to intake).
- **Stale guard:** the submission names the version it was shown; if that is not the case's version any more, it is refused with a message to reload.
- **Event:** `ae_form.submitted`, by the Data Manager, never a signature (SIG-03 has no meaning for it) and never moving the case. Data: the form id and version, the bound copy, the values file (`forms/ae_form_values_<n>.json`: values, each value's origin, and the snapshot it was filled from). A second submission needs a reason (AUD-01: why) and writes a new values file. Allowed in every state except Withdrawn.
- The values are not in the Flow 2 or Flow 3 handoff manifests (they hold only documents, snapshots and QC results); adding them would change that contract.

## 6. Permissions

| | Database Programmer (P-74) | Data Manager | Safety Specialist, CEC Coordinator | Site, adjudicators |
|---|---|---|---|---|
| Build, save, publish forms; see the library | ✔ | — | — | — |
| Fill and submit a case's AE form | — | ✔ | — | — |
| See a case's AE form | — | ✔ | read only | — |
| See cases | — | ✔ | ✔ | own / assigned |

Enforced in the API (`role(...)` and the case gate, as every other screen). The Database Programmer and the Admin see no case and no clinical content (spec.md Appendix A: "View redacted documents: —").

## 7. Where it lives

- `adjud/ae_form.py`: the definition model, its checks, validating a submission, filling from case data, and the catalogue of sources.
- `adjud/form_store.py`: the library and the study's forms log (drafts, versions, audit).
- `adjud/api/routes_forms.py`: the builder's API (Database Programmer) and the case's AE form (Data Manager, read-only roles).
- `web/src/screens/Forms.tsx`, `FormBuilder.tsx`, `AeForm.tsx`.
- `data/config/form_library/`: three synthetic templates: a generic AE form, a cardiovascular (MACE) event form and a device event form.

## 8. Assumptions to check against Nirav's sample forms

1. **Scope:** production-requirements §2 puts data collection out of scope. Is the AE form a view of EDC data that people complete and correct (as built), or a form that collects new data?
2. **Who fills it:** the Data Manager (as built), the site, or the Safety Specialist? Who may correct a value the EDC filled?
3. **Variable names:** what convention (SDTM 8 characters, upper case, the EDC's own names)? We allow 1 to 32 letters, digits and underscores, starting with a letter.
4. **When a case gets its version:** at its first submission (as built), or when the case is created?
5. **One form per study** (as built), or one per event type (e.g. MI, stroke, device)?
6. **Sites and adjudicators:** should they see the AE form? Adjudicators would see the investigator's causality, which may bias a blinded review. *Since P-66, adjudicators read the AE form read-only on their review, as Nirav asked; the open points are in [adjudication-forms.md](adjudication-forms.md) §3.*
7. **Approval:** CFG-01 asks for a second approver and an effective date before a configuration change applies. Here publishing is one person with a reason.
8. **Field types and checks:** are text, long text, number, date, one choice and several choices enough? Do the samples need conditional fields (`show_if`, as the adjudication form has), units, repeating rows (several conmeds), date cross-checks (end after onset) or patterns?
9. **Mapping:** do the samples map to CDISC SDTM (as the templates suggest), to the EDC's own field names, or to both? Which EDC fields beyond the import template should be sources?
10. **Library:** should a study's published form be saved back to the library as a new template? Should the library be versioned and approved itself?
11. **Adjudication forms:** should the builder also make the Flow 3 adjudication forms (today `data/config/<STUDY>/forms/`, with comparators)? *Yes (P-66): the builder makes AE, adjudication and safety assessment forms; see [adjudication-forms.md](adjudication-forms.md).*
