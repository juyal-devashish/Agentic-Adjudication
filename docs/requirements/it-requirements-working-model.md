# Adjudication Workflow: IT Requirements (Working Model)

> Snapshot of the Claude doc [IT Requirements (Working Model)](https://claude.ai/artifact/PXjmCo5bo3dQiwwmzbXw4z), revision 32, exported 3 Dec 2026. The Claude doc is the live version.
>
> **2026-12-10:** the architecture built from this document is in [architecture.md](../architecture.md). Its departures from this document (Postgres jobs instead of SQS, CloudWatch instead of OpenTelemetry, us-east-1, the worker's internet access until real data) are recorded in ADRs 0006 to 0010.

Dec 3, 2026 · Nirav Darji

The working model is a web app on AWS for about 10 users, rarely up to 50, so the architecture stays minimal. Each table shows what is needed now, what can wait, what has an alternative, and what needs an IT decision. Items marked provisional can change. Background: [full requirements](production-requirements.md).

## 1. System

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| AWS hosting | Runs the app; AWS is already available | Yes | Usage only | Azure |  |
| Python backend | Workflow, rules, de-identification, AI calls | Yes | No | None |  |
| JavaScript frontend (React, provisional) | Screens Teams cannot show: review, redaction, signatures. Replaces the Streamlit PoC | Yes | No | Another JavaScript framework |  |
| Postgres (managed) | Case event log and case state | Yes | Usage | None |  |
| Object storage | Redacted documents, reports, exports | Yes | Usage | None |  |
| Quarantine store | Originals, readable only by the site and the de-identification worker | Yes | Usage | None | Retention: until the study closes |
| SQS queue (provisional) | Passes work between the app and its workers | Yes | Usage, low | Celery and Redis |  |
| Deployment pipeline: GitHub Actions to AWS (provisional) | Repeatable deployments with kept test evidence | Yes | Possibly GitHub minutes | AWS CodePipeline | May GitHub Actions deploy into the company AWS account? |

## 2. Shared services

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| Sign-in: company e-mail, Entra ID SSO with two-factor | Access for every user | Yes | No, existing Entra ID | None | Register the app in Entra ID |
| External users on their own e-mail (sites, external adjudicators) | Real sites and adjudicators | No | Possibly, per external user | Entra B2B guest accounts | External ID or B2B? |
| Claude, existing enterprise plan | QC findings, narrative draft, Teams assistant | Yes | Enterprise plan; API usage may add cost | ChatGPT, Gemini or another provider through the same gateway | Does the plan cover API calls from the app? |
| AI gateway with fixed endpoints, inputs and outputs | Lets another provider replace Claude without code changes elsewhere | Yes | No | None |  |
| Teams app | Main user channel: notices, tasks, assistant. Microsoft apps preferred where they fit | Yes | No, existing Microsoft 365 | None | Approve a custom Teams app |
| E-mail through Microsoft Graph | Notices carry only the case ID. The Safety Specialist also gets a sign-in link to the de-identified narrative | Yes | No | SMTP relay (section 4) | Grant Graph send rights for a shared mailbox |
| OpenTelemetry | Traces each case; alerts when a job, notice or export fails | Yes | AWS monitoring usage | None |  |

**Sign-in limitation.** In the working model only company e-mail accounts can sign in, so internal staff play the site and adjudicator roles. To lift this before Release 1, IT sets up Entra External ID or B2B, and external users sign in with two-factor.

## 3. Flows

The app is EDC-agnostic: every EDC input also has an upload route. No AI runs in Flows 3 and 4. TMF filing is outside this app.

### Flow 1: Intake and de-identification

**In:** AE records from an EDC API or an uploaded CSV or XLSX file; site documents. **Out:** cases, and de-identified documents signed by the site.

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| File upload (AE data and site documents) | Input for any EDC without an integration | Yes | No | SharePoint link (section 4) |  |
| EDC adapters: Medidata Rave, e-collect | First systems to test pulling AEs and pushing outcomes | No | Possibly API access | File upload | Access to Rave and e-collect test environments of terminated studies |
| ClamAV | Scans every upload for malware | Yes | No | AWS malware scanning |  |
| Tesseract | Reads text on scanned pages | Yes | No | AWS Textract (usage cost) |  |
| Presidio | Finds PHI by rules before redaction | Yes | No | None |  |
| Removing AI false positives | Users remove a wrong finding with a reason; it is audited and the file is checked again | Yes | No | None |  |
| DICOM de-identification | Supported in Release 1 | No | No | None |  |

### Flow 2: Quality Check and narrative

**In:** de-identified documents and the EDC snapshot. **Out:** the Safety Specialist's signed Quality Check and narrative, or a Site Query; then the final adjudication booklet.

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| Rule checks and AI Suggestion | Prepare the review before the Safety Specialist opens it | Yes | Claude usage | AI off: manual checks |  |
| Narrative draft | Facts-only draft with checked citations | Yes | Claude usage | Study template |  |
| Final booklet | Built and hashed automatically after the Safety Specialist signs, not before | Yes | No | None |  |

### Flow 3: Adjudication

**In:** the final booklet and signed narrative. **Out:** signed blinded reviews, compared in code; Adjudicator 3 and the committee settle disagreements.

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| Blinded review forms | Independent reviews by Adjudicators 1 and 2 | Yes | No | None |  |
| Comparison and escalation in code | Sends disagreements to Adjudicator 3, then the committee | Yes | No | None |  |

### Flow 4: Outcome

**In:** the agreed outcome. **Out:** the outcome in the EDC, a PV notice when related, a closed case.

| Component | Why it is needed | Working model? | Extra cost or licence | Alternative | Decision or question for IT |
| --- | --- | --- | --- | --- | --- |
| Outcome export file | Returns the outcome where no EDC integration exists | Yes | No | None |  |
| EDC write-back (Rave, e-collect) | Writes the outcome into the EDC | No | Possibly API access | Export file | Same access as Flow 1 |
| PV notice through Graph | Tells PV when the outcome is related | Yes | No | None | PV mailbox address |

## 4. Architecture

![Working model architecture](architecture-working-model.png)

Everything runs in one AWS account. Only the notifier and the AI gateway reach outside services, and the de-identification worker has no internet access.
