# AI-Assisted Clinical Event Adjudication Workflow: Production Requirements

> Snapshot of the Claude doc [Production Requirements](https://claude.ai/artifact/W5o5M9mi1XxzgwGbAnZyuJ), version 0.1 draft, revision 75, exported 3 Dec 2026. The Claude doc is the live version.
>
> **2026-12-10:** the working model is hosted in us-east-1, not the EU (CON-01, NFR-06), because the operation runs in the US ([ADR 0008](../adr/0008-host-in-us-east-1.md)). The architecture is in [architecture.md](../architecture.md).

Nov 20, 2026 · Nirav Darji

**Superseded for IT:** where this document differs from [IT Requirements (Working Model)](it-requirements-working-model.md), that document wins. This one is background.

Release 1 runs Flows 1 to 4 on real data for one pilot study, validated as a GxP system. This is the draft URS for IT.

## Document control

| Item | Value |
| --- | --- |
| Version | 0.1, draft |
| Readers | IT |
| Based on | spec.md v0.1, plan decisions P-01 to P-60, ADRs 0001 to 0005, the Proof of Concept, meeting of 20 Nov 2026, follow-up meeting on IT requirements and tool development |
| Format | EARS (section 3) |

## 1. Purpose

Adverse events are adjudicated today in Excel and e-mail. This AI-assisted workflow replaces that. It:

1. creates cases from EDC data by study rules;
2. collects site documents and removes PHI;
3. checks the documents and drafts the narrative;
4. runs blinded reviews and settles disagreements;
5. sends the outcome back to the EDC.

Code moves the case, AI prepares the work, people decide and sign. Every step is audited.

## 2. Scope

**In:** Flows 1 to 4, plus configuration, access, audit, e-signatures, notifications, the chat assistant and reports.

**Out:** data collection (the data is already captured in the EDC), PV case processing (PV is only notified), randomisation and unblinding, acting as the EDC or TMF, hosting committee meetings, AI in Flows 3 and 4, and AI on unredacted images (AI-1).

## 3. Terms and format

| Term | Meaning |
| --- | --- |
| Proof of Concept (PoC) | Built today: Flows 1 to 4 on synthetic data, not validated. It shows the behaviour; it is not code to deploy |
| Release 1 (R1) | First production release: validated, real data, one pilot study |
| Later Release (L) | Several studies, and features R1 leaves out |
| The system | The whole workflow: app, workers, chat app and AI gateway |

**Columns:** Pri = Must, Should or Could · Stage = R1 or L · PoC = ✔ built, ◐ partly, — not built.

**EARS:** *The system shall…* (always) · *When…* (a trigger) · *While…* (a state) · *If…, then…* (an unwanted event) · *Where…* (an optional feature).

## 4. Roles

| Role | Who | Does |
| --- | --- | --- |
| Data Manager | Internal | Imports AE data, enters manual events |
| Site user | External | Uploads documents, reviews redactions, signs, answers queries |
| Safety Specialist | Internal | Signs the Quality Check and narrative, or sends a query |
| CEC Coordinator | Internal | Assigns, records committee meetings, starts re-adjudication |
| Adjudicator | External clinician | Independent reviews, as Adjudicator 1, 2 or 3 |
| CEC Chair | An adjudicator | Signs the committee's consensus |
| Study Administrator | Internal | Study configuration and AI switches |
| System Administrator | IT | Infrastructure; no access to clinical content |
| Auditor / QA | Internal or sponsor | Read only |

A person can hold different roles on different studies.

## 5. Constraints

All are Must, Release 1.

| ID | Constraint | PoC |
| --- | --- | --- |
| CON-01 | The system shall keep all data, backups and AI processing in the region the study's DPA allows (EU by default). | — |
| CON-02 | The system shall authenticate users through Entra ID (external users through External ID, B2B or an approved IdP), with MFA for all. | — |
| CON-03 | The system shall send e-mail through Microsoft 365. | ◐ |
| CON-04 | The system shall use Teams for internal notices and the chat assistant. Where IT approves Slack (with a DPA, and a BAA for US sites), the system shall use Slack instead. | ◐ Slack |
| CON-05 | The system shall store each case as an append-only, hash-chained event log and rebuild its state by replay. If an event or file is altered, then the system shall detect it. | ✔ |
| CON-06 | The system shall prevent anyone, administrators included, from changing or deleting signed records. | ✔ |
| CON-07 | The system shall keep unredacted originals out of chat, e-mail, the AI provider, logs and hand-offs. If a site sends documents in chat, then the system shall refuse them (open question 16). | ✔ |
| CON-08 | While AI and chat are off, the system shall still run the full workflow through the app and e-mail. | ✔ |
| CON-09 | The system shall take all study-specific behaviour from configuration, not code. | ✔ |
| CON-10 | The system shall evaluate rules, comparisons and outcomes in deterministic code. | ✔ |

## 6. Functional requirements

### 6.1 Intake (Flow 1)

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| INT-01 | The system shall take in AE records from any EDC through an adapter (API, database view or file drop). | M | R1 | ◐ file drop |
| INT-02 | When a CSV or XLSX file is imported, the system shall take in its rows. If any row is invalid, then the system shall reject the whole file and list the errors. | M | R1 | ✔ |
| INT-03 | When a Data Manager enters an event manually, the system shall require a reason and mark the event manual. | S | R1 | ✔ |
| INT-04 | When a record is taken in, the system shall store an immutable, hashed snapshot of it. | M | R1 | ✔ |
| INT-05 | When a record is taken in, the system shall evaluate the study's rules and store each result, eligible or not. | M | R1 | ✔ |
| INT-06 | The system shall create at most one case per study, subject and AE ID. When a newer version arrives, the system shall store a new snapshot. If an older one arrives, then the system shall ignore and log it. | M | R1 | ✔ |
| INT-07 | When a source AE changes, the system shall run the rules again. If the AE no longer qualifies, then the system shall flag the case for the Safety Specialist and never withdraw it automatically. | M | R1 | ◐ flag only |
| INT-08 | When a case is created, the system shall retrieve the related EDC data the study names. | M | R1 | ✔ |
| INT-09 | When a case is created, the system shall list prior similar events (before onset, within 365 days by default, same PT else SOC). | M | R1 | ✔ |
| INT-10 | When a case is created, the system shall flag possible duplicates (same subject and PT, overlapping dates). | S | R1 | ✔ |
| INT-11 | The system shall poll the EDC at the study's interval (5 minutes by default). Where the EDC pushes changes, the system shall accept them. | M | R1 | ◐ polling |
| INT-12 | If an AE is not MedDRA-coded, then the system shall treat it as not eligible. | M | R1 | ✔ |

### 6.2 Documents and de-identification (Flow 1)

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| DOC-01 | The system shall accept PDF, JPG, PNG, TIFF, DOCX and XLSX files, singly or zipped. | M | R1 | ◐ no DOCX |
| DOC-02 | Where DICOM is enabled, the system shall de-identify it to PS3.15 Annex E. | S | L | — |
| DOC-03 | When a file is uploaded, the system shall scan it for malware and check its real type. | M | R1 | ◐ type only |
| DOC-04 | Where a study uses SharePoint folders, the system shall take a ZIP placed there as the site's upload. | S | R1 | ◐ local folder |
| DOC-05 | The system shall keep originals in a quarantine store that only the site and the de-identification worker can read. | M | R1 | ◐ |
| DOC-06 | When a file is processed, the system shall read both its text layer and OCR of every page. | M | R1 | ✔ |
| DOC-07 | When a file is processed, the system shall detect PHI by rules under the study's policy and keep clinical dates. Where US sites take part, the system shall also cover HIPAA Safe Harbor. | M | R1 | ✔ |
| DOC-08 | When PHI is found, the system shall remove it destructively and check the output again from scratch. If anything remains, then the system shall block submission. | M | R1 | ✔ |
| DOC-09 | When a file is redacted, the system shall strip all its metadata. | M | R1 | ✔ |
| DOC-10 | While the site reviews, the system shall let it add redactions (a box or a term) and keep a non-PHI finding with a reason, auditing each change. | M | R1 | ✔ |
| DOC-11 | When the site signs, the system shall record an e-signature. If any file is unverified, then the system shall refuse it. | M | R1 | ✔ |
| DOC-12 | When a file is processed, the system shall tag its document type from its title, which the site may correct. | S | R1 | ✔ |
| DOC-13 | If a case's documents name different patients, then the system shall raise a QC finding. | S | R1 | ✔ |
| DOC-14 | The system shall version and hash every document and keep its lineage. | M | R1 | ✔ |
| DOC-15 | When documents are approved, the system shall make PDF/A copies stamped with the subject ID. | S | R1 | — |
| DOC-16 | Before go-live and after any change, the system shall remove 100% of the seeded identifiers from the text-PDF test set. | M | R1 | ✔ |
| DOC-17 | When Flow 1 ends, the system shall hand over only redacted files and snapshots, with their hashes. | M | R1 | ✔ |
| DOC-18 | While the site reviews, the system shall show the checks it can fix (required documents, same patient). | S | R1 | — |

### 6.3 Quality Check and narrative (Flow 2)

One stop, one signature: the Safety Specialist passes the Quality Check with the narrative, or sends a Site Query. All Release 1.

| ID | Requirement | Pri | PoC |
| --- | --- | --- | --- |
| QC-01 | When the site signs, the system shall start the Quality Check. | M | ✔ |
| QC-02 | When the Quality Check starts, the system shall run the rule checks: required documents, readability, residual PHI, same patient, and match with the EDC. | M | ✔ |
| QC-03 | When the Quality Check starts, the system shall prepare the working dossier and the Narrative Draft. Where AI is on, the system shall also prepare the AI Suggestion. | M | ✔ |
| QC-04 | Where AI is on, the system shall give Findings on missing documents and on each EDC field, with quoted evidence. | M | ✔ |
| QC-05 | When the checks are done, the system shall pre-select a Suggested Outcome derived in code. If the Safety Specialist passes against an AI-found problem, then the system shall require a reason. | M | ✔ |
| QC-06 | When the Safety Specialist signs a pass, the system shall bind one signature to the result, the dossier hash and the narrative. | M | ✔ |
| QC-07 | When the Safety Specialist signs a Site Query, the system shall send it to the site; no query goes out unsigned. When the site answers, the system shall run Flow 1 and the checks again. | M | ✔ |
| QC-08 | When a pass is signed, the system shall lock the documents and the dossier; later changes need a More Data Request. | M | ✔ |
| QC-09 | While a case is in the Quality Check, the system shall let the Safety Specialist run checks again, hold the case or step in manually. | M | ◐ no hold or rerun |
| QC-10 | When Flow 2 ends, the system shall hand over only the booklet, the signed narrative and the QC results, with their hashes. | M | ✔ |
| QC-11 | When the Quality Check is signed, the system shall build and hash the final adjudication booklet, in the study's order. | M | — |
| QC-12 | Where the study allows it (off by default), the system shall let a failed required check be overridden with a reason. If the study does not allow it, then the system shall refuse the pass. | M | ◐ always allowed |
| NAR-01 | The system shall require a signed narrative before adjudication. While AI is off, the system shall start it from the study template. | M | ✔ |
| NAR-02 | Where AI is on, the system shall draft a facts-only narrative whose page citations are checked in code. | M | ✔ |
| NAR-03 | When the narrative is edited, the system shall save an unsigned draft and carry it into the next round. | M | ✔ |
| NAR-04 | The system shall label AI text and keep the difference between the draft and the signed narrative. | M | ✔ |
| NAR-05 | If the narrative reveals blinded information, then the system shall refuse the signature. | M | — |
| NAR-06 | If the box "narrative checked against the documents" is not ticked, then the system shall refuse the pass. | M | — |

### 6.4 Assignment (Flow 3)

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| ASN-01 | When a case is ready, the system shall assign Adjudicators 1 and 2 by round-robin. | M | R1 | ✔ |
| ASN-02 | The system shall let the Coordinator assign or reassign a review, with a reason. | M | R1 | ✔ |
| ASN-03 | The system shall not assign an adjudicator a case from their own site. | M | R1 | ✔ |
| ASN-04 | The system shall make Adjudicators 1, 2 and 3 three different people. | M | R1 | ✔ |
| ASN-05 | When a review is reassigned, the system shall start it empty. | M | R1 | ✔ |
| ASN-06 | When a task is created, the system shall set a due date and remind the assignee. If it is overdue, then the system shall escalate it to the Coordinator. | M | R1 | — |
| ASN-07 | The system shall not assign declared conflicts. Where a country exclusion is set, the system shall apply it. | S | R1 | — |
| ASN-08 | Where enabled, the system shall balance workload, match specialty and skip unavailable adjudicators. | C | L | — |
| ASN-09 | Where the study assigns by site or region, the system shall use that site's or region's pool. | S | R1 | — |

### 6.5 Adjudication (Flow 3)

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| ADJ-01 | When a round starts, the system shall fix the form version for that round. | M | R1 | ✔ |
| ADJ-02 | While reviews are open, the system shall hide each adjudicator's answers from the other, and the treatment allocation from both. | M | R1 | ◐ not enforced |
| ADJ-03 | While an adjudicator reviews, the system shall show the booklet and the signed narrative, with no AI summary and no suggested answers. | M | R1 | ✔ |
| ADJ-04 | The system shall keep drafts private to their author and signed reviews unchangeable. | M | R1 | ✔ |
| ADJ-05 | When a More Data Request is signed, the system shall send the site a query with no names. When the documents arrive, the system shall run Flows 1 and 2 again and reopen both reviews. | M | R1 | ✔ |
| ADJ-06 | When both reviews are signed, the system shall compare them field by field. | M | R1 | ✔ |
| ADJ-07 | When all fields agree, the system shall derive the outcome. If any disagree, then the system shall send only those fields to Adjudicator 3, blind. | M | R1 | ✔ |
| ADJ-08 | If Adjudicator 3 matches neither review on a field, then the system shall send that field to the committee. | M | R1 | ✔ |
| ADJ-09 | When the Coordinator records a meeting with quorum and the Chair present, the system shall ask the Chair, and only the Chair, to sign the consensus. | M | R1 | ✔ |
| ADJ-10 | When data the committee asked for arrives, the system shall return the case to the committee. | M | R1 | ✔ |
| ADJ-11 | While a meeting is overdue, the system shall remind the attendees and alert the Coordinator. | M | R1 | — |
| ADJ-12 | Where set, the system shall support study variants: one reviewer, no Adjudicator 3, events that always go to the committee. | C | L | — |

### 6.6 Outcome and re-adjudication (Flow 4)

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| OUT-01 | When the outcome is derived, the system shall record the signature behind each value and the logic version. | M | R1 | ✔ |
| OUT-02 | When the outcome is "related", the system shall notify the PV mailbox. | M | R1 | ✔ |
| OUT-03 | When the outcome is derived, the system shall export it to the EDC. If the export fails, then the system shall retry and alert. | M | R1 | ◐ mock EDC |
| OUT-04 | When the EDC acknowledges the export, the system shall close the case, and never before. | M | R1 | ✔ |
| RDJ-01 | When an allowed role (the Coordinator by default) signs a re-adjudication with a reason, the system shall open a new round with the same adjudicators. | M | R1 | ✔ Coordinator only |
| RDJ-02 | When a re-adjudication starts, the system shall keep earlier rounds, mark the old outcome superseded and the new export a correction. | M | R1 | ✔ |

### 6.7 Notifications

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| NOT-01 | When a step in the notification matrix occurs, the system shall send a notice that says what to do next. | M | R1 | ✔ |
| NOT-02 | The system shall send e-mails without PHI or clinical content: case, task and link. Where QA and the DPO approve extra non-PHI fields, the system shall add them. | M | R1 | ✔ |
| NOT-03 | When an internal user is notified, the system shall also post the notice in chat, without PHI. | M | R1 | ◐ Slack |
| NOT-04 | The system shall notify sites by e-mail. | M | R1 | ✔ |
| NOT-05 | The system shall log each delivery attempt. If a delivery fails, then the system shall retry it without blocking the workflow. | M | R1 | ✔ |
| NOT-06 | The system shall show the same task list in the app and in chat. | M | R1 | ✔ |
| NOT-07 | The system shall accept distribution lists and site shared mailboxes as recipients. | M | R1 | — |
| NOT-08 | Where a user chooses it, the system shall send a daily digest. | S | L | — |

### 6.8 Chat assistant

Should for Release 1. If built, CHT-02 to CHT-05 are Must.

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| CHT-01 | Where enabled, the system shall give each internal user an assistant that acts as them, with their access only. | S | R1 | ✔ Slack |
| CHT-02 | The system shall enforce the assistant's role limits in code. | M | R1 | ✔ |
| CHT-03 | The system shall let the assistant do unsigned steps only, and link to the app for every signature. | M | R1 | ✔ |
| CHT-04 | When the assistant replies, the system shall check the reply for PHI. If PHI is found, then the system shall hold the reply and link to the app. | M | R1 | ✔ |
| CHT-05 | The system shall log every assistant turn in a hash-chained log. | M | R1 | ✔ |
| CHT-06 | When a user replies in a notice's thread, the system shall treat the reply as about that case. | S | R1 | ✔ |

### 6.9 AI

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| AI-01 | The system shall keep each AI function off until the client's approval is recorded. | M | R1 | ◐ |
| AI-02 | The system shall route every AI call through one gateway that logs it (model, prompt version, input hash, output, cost). | M | R1 | ✔ |
| AI-03 | If an AI output still fails its schema after 2 retries, then the system shall continue without AI and say so. | M | R1 | ✔ |
| AI-04 | The system shall use an AI result only when code gates pass it (schema, verified quotes, confidence). If a gate fails, then the system shall show why. | M | R1 | ✔ |
| AI-05 | The system shall never let AI change a case's state, decide or sign. | M | R1 | ✔ |
| AI-06 | If an AI function has not been validated since its last model or prompt change, then the system shall keep it off. | M | R1 | ◐ |
| AI-07 | When the study's AI budget is reached, the system shall stop live calls. | S | R1 | ✔ |
| AI-08 | The system shall keep AI-1 (PHI detection on unredacted images) off in production. | M | R1 | n/a |
| AI-09 | Before an AI function is used by anyone beyond the three evaluating participants, the system shall have passed an evaluation of it: flow by flow, across combinations of flows and with all flows together, against the team's own metrics, with user input and a subject matter expert's review. | M | R1 | — |

### 6.10 Configuration, coding and reports

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| CFG-01 | When configuration changes, the system shall require a second approver and an effective date; cases in progress keep their version. | M | R1 | ◐ files only |
| CFG-02 | The system shall export and import configuration for testing in validation. | S | R1 | ✔ |
| COD-01 | The system shall show the MedDRA coding imported from the EDC and do no coding itself. | M | R1 | ✔ |
| COD-02 | Where enabled, the system shall support in-tool coding with AI suggestions. | C | L | — |
| RPT-01 | The system shall provide reports on case status, tasks and ageing, open queries, outcomes, turnaround, re-adjudications, audit trail, signatures and export reconciliation, plus the TMF case file. | M | R1 | ◐ |
| RPT-02 | The system shall provide reports on adjudicator agreement, query metrics and AI usage. | S | R1 | — |
| RPT-03 | When a report is generated, the system shall respect role and blinding, and stamp the time, data cut-off and user. | M | R1 | — |

### 6.11 Audit, signatures and users

| ID | Requirement | Pri | Stage | PoC |
| --- | --- | --- | --- | --- |
| AUD-01 | When a regulated record changes, the system shall audit who, what, when and why. | M | R1 | ✔ |
| AUD-02 | The system shall keep the audit trail append-only and hash-chained. | M | R1 | ✔ |
| AUD-03 | When a user signs in, fails to sign in, signs, or changes access or configuration, the system shall audit it. | M | R1 | — |
| AUD-04 | The system shall include chat activity about a case in that case's audit trail. | M | R1 | ◐ |
| SIG-01 | When a user signs, the system shall require re-authentication. | M | R1 | ◐ password |
| SIG-02 | The system shall show each signature's name, time and meaning, bound to the content by hash. | M | R1 | ✔ |
| SIG-03 | The system shall support these meanings: Submitted, Quality Check passed, Site Query, More Data Request, Review, Consensus, Re-adjudication. | M | R1 | ✔ |
| SIG-04 | If a user has not accepted the e-signature statement, then the system shall refuse their signature. | M | R1 | — |
| USR-01 | The system shall limit access by role and study. Sites see only their own cases and nothing of Flows 3 and 4. | M | R1 | ◐ not enforced |
| USR-02 | The system shall review access quarterly, deactivate users rather than delete them, and end sessions idle for 30 minutes. | M | R1 | — |
| USR-03 | The system shall deny System Administrators access to clinical content. | M | R1 | — |
| USR-04 | If a user's training is not recorded, then the system shall assign them no tasks. | S | L | — |

Go-live also needs the organisation's FDA e-signature certification letter.

## 7. Non-functional requirements

All Must, Release 1, unless marked. Targets with \* are proposals to confirm.

| ID | Requirement | Target |
| --- | --- | --- |
| NFR-01 | The system shall respond to screen actions within the target (95th percentile). | < 2 s\* |
| NFR-02 | When a case of 300 pages is submitted, the system shall have it ready for the Quality Check within the target. | < 30 min\* |
| NFR-03 | The system shall support the design basis (Later Release; R1 is one study). | 20 studies, 2,000 cases a month, 200 users, 5 TB a year\* |
| NFR-04 | The system shall meet the availability target, excluding announced maintenance. | 99.5% a month\* |
| NFR-05 | If the system fails, then it shall lose no more data than the RPO and recover within the RTO. | 1 h / 8 h\* |
| NFR-06 | The system shall keep encrypted backups in a second allowed region and test restores. | Quarterly |
| NFR-07 | The system shall make every automated step safe to run again. If a case stalls, then the system shall alert. | — |
| NFR-08 | The system shall encrypt data in transit (TLS 1.2+) and at rest (AES-256), with secrets in a key vault. | — |
| NFR-09 | The system shall isolate the network: only the adapter reaches the EDC, only the gateway reaches the AI, and the de-identification worker has no internet. | — |
| NFR-10 | The system shall meet OWASP ASVS Level 2 and pass a penetration test before go-live. | — |
| NFR-11 | The system shall process no real data before every DPA and the DPIA are in place. | — |
| NFR-12 | The system shall use an AI provider contracted for in-region processing, no retention and no training. | — |
| NFR-13 | The system shall keep records as long as the contract and the law require. | Possibly ≥ 25 years\* |
| NFR-14 | The system shall keep PHI and secrets out of logs. | — |
| NFR-15 | The system shall comply with Part 11, Annex 11, ICH E6(R3) and ALCOA+. | — |
| NFR-16 | The system shall be validated to GAMP 5 Category 5: URS, risk assessment, specifications, traceability matrix, IQ/OQ/PQ and report. | — |
| NFR-17 | The system shall run in separate development, test, validation and production environments. | — |
| NFR-18 | The system's tests shall be deterministic and never call live AI. | — |
| NFR-19 | The system shall log and trace each case. If a job, delivery or export fails, then the system shall alert. | — |
| NFR-20 | The system shall support current Edge, Chrome, Firefox and Safari, and show dates with their time zone. It should meet WCAG 2.1 AA. | — |
| NFR-21 | The system shall be deployed from code: infrastructure as code, kept CI evidence, OpenAPI documentation. | — |
| NFR-22 | When an EDC change arrives, the system shall create the case within the target, and report the time spent in each phase. | To set\* |
| NFR-23 | Before go-live, the system shall pass a load test with five years of a large study. | Pass |
| NFR-24 | Before go-live, the system shall be validated on Phill study cases, including discordance. | Pass |
| NFR-25 | When a release ships, the system shall come with training and a user guide for each role. | — |

## 8. Integrations

| Integration | Need | Open point |
| --- | --- | --- |
| EDC | Read AEs and related data; write outcomes | Which EDC; API or database view; pull and push tested first on terminated-study EDC systems (section 10) |
| Identity | Entra ID, external users, re-authentication to sign | External ID or B2B |
| E-mail | Shared, site and PV mailboxes; distribution lists | Graph or SMTP relay |
| Chat | Teams or Slack app | Which tool; app approval |
| SharePoint | Site upload folders | External access |
| AI | Claude, in-region, no retention | Claude or Copilot (open question 17); route; DPA |
| Hosting | Cloud, database, immutable storage | AWS or Azure; minimum-cost development setup first (section 10) |

## 9. Open questions

| # | Question | Owner |
| --- | --- | --- |
| 1 | Which EDC, and API or database view? | Data management, IT |
| 2 | AWS or Azure (primary and secondary requirements), which regions, the minimum-cost development setup, and what is "site-wise setup"? | Nirav, IT |
| 3 | How do external users sign in? | IT, security |
| 4 | Which route to the AI provider, under which DPA? | IT, procurement, DPO |
| 5 | Teams or Slack? Can SharePoint take site uploads? | IT |
| 6 | E-mail through Graph or an SMTP relay? | IT |
| 7 | Volumes, RPO and RTO, availability and latency targets? | Business, IT, QA |
| 8 | US sites, and so HIPAA? | Clinical operations, legal |
| 9 | Retention, TMF filing, and how long originals are kept? | QA, legal, DPO |
| 10 | How is the client's AI approval captured? | QA, business |
| 11 | Front-end and queue technology? | IT |
| 12 | DICOM in Release 1? | Business |
| 13 | Which AE details may e-mails carry? | QA, DPO |
| 14 | May a site keep a residual false positive? | Business, QA, DPO |
| 15 | What order should the final booklet follow ("dossier last")? | Safety (Manisha) |
| 16 | May sites send documents in chat? | IT, DPO |
| 17 | Copilot or Claude? Would an end-to-end Microsoft setup be more stable or easier to build and integrate? Settle before development starts. | Business, IT |

## 10. Development and test setup

Development starts on the Adjudication UAT data, for one or two users, on the cheapest setup IT can approve. EDC integration and corporate licences come later. IT needs this section to estimate costs.

| Item | Development (to the working model) | Deployment (Release 1) |
| --- | --- | --- |
| Data | Adjudication UAT data and its UAT test scripts | One pilot study |
| EDC | Not connected at first. Pull and push are tested later on terminated-study EDC systems | The study's EDC (open question 1) |
| Chat | Teams integration | Teams (CON-04) |
| Users | One or two | All roles in section 4 |
| Licences | Individual | Corporate |
| Hosting and AI | Minimum-cost setup on AWS or Azure (open question 2); Claude or Copilot (open question 17) | Separate environments (NFR-17), contracted AI provider (NFR-12) |
| Evaluation | The three participants, plus a subject matter expert (AI-09) | Validation (NFR-16) |

Timeline: a working model is the target for December 2026, before the testing phase. Devashish estimates two to three months to build the tool, because of deployment and testing.

## Appendix A. Recommended architecture (for IT to confirm)

- **Services:** a modular Python backend and workers, an isolated de-identification worker with no internet, an AI gateway, and a scheduler.
- **Storage:** PostgreSQL for the event log, immutable object storage, a quarantine store for originals, and a managed queue.
- **Libraries:** PyMuPDF, Tesseract, Presidio, ClamAV.
- **Platform:** AWS or Azure; Entra ID; Graph; Teams or Slack; OpenTelemetry.

## Appendix B. Not carried over from the PoC

- **Replaced:** Streamlit, file storage, the single runner, the demo Slack app, demo passwords and simulated roles.
- **Demo only:** Acting As, character channels, the demo reset, the mock EDC pull, simulated AI, originals in chat, Flow 3 answer sets, the synthetic-data banner.
- **Kept as a test tool:** AI replay.
