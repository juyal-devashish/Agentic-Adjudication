# Reports (plan P-75)

Every role has a **Reports** tab. Each report is an `.xlsx` file built when it is downloaded, from the hash-chained logs (the case event logs, the study register, the configuration and forms logs, the downloads log). It holds only what the person downloading it may see in the app. The code is `adjud/reports.py`; the tests are `tests/test_reports.py` and `tests/test_web_reports.py`.

## Rules for every report

- **File name:** `<Study>_<Report Name>_yyyy-MM-dd.xlsx`, for example `CARD02_Master Tracker_2026-12-30.xlsx`. The date is the download date in UTC.
- **Sheet:** one sheet named after the report. The header row is bold and frozen, and the headers are exactly as listed below, in that order.
- **Words:** labels, never codes. A case status appears as the app words it for the person's role, and an answer as its option's label. The person in the study is always the **Subject**, never "Participant".
- **Dates:** one format, `dd-Mon-yyyy` (`14-Mar-2026`). A moment adds `HH:mm UTC` (`18-Dec-2026 14:43 UTC`), which only the Audit Log's timestamp uses. Dates are written as text, so a spreadsheet cannot turn them into serial numbers. An empty date stays empty. A turnaround is a number of days with one decimal.
- **Who gets which rows:** a site user gets their own site's events and only the Flow 1 and Flow 2 stages. An adjudicator gets only their own adjudication tasks. The Data Manager, the Safety Specialist and the CEC Coordinator get every event in the study. The Database Programmer and the Admin get no case data.
- **Audit:** every download is a `report.downloaded` entry in `data/reports/downloads.jsonl`. That log is hash-chained, checked by `tools/verify_log.py` and listed in the Audit Log report.
- **Study:** each person gets the study they are working in. The Admin, who is in no study, chooses one.

## Who gets which report

| Report | Data Manager | Safety Specialist | CEC Coordinator | Site user | Adjudicator | Database Programmer | Admin |
|---|---|---|---|---|---|---|---|
| Master Tracker | ✓ | ✓ | ✓ | own site, Flows 1–2 | | | |
| Task Assignment | ✓ | ✓ | ✓ | | own tasks | | |
| Visit Event Workflow | ✓ | ✓ | ✓ | | | | |
| Workflow Summary | ✓ | ✓ | ✓ | own site, Flows 1–2 | | | |
| Submission Details | ✓ | ✓ | ✓ | own site | | | |
| Latest and Overall Adjudication Outcome | ✓ | ✓ | ✓ | | | | |
| Latest and Overall Re-adjudication Outcome | ✓ | ✓ | ✓ | | | | |
| Audit Log | everything in the study | | | | | set-up only, no case event | register, people and downloads |
| User Roles | ✓ | | | | | ✓ | ✓ (any study) |
| Queries, Query Details | ✓ | ✓ | ✓ | own site | | | |

A viewer gets the same reports as their role.

## Stages

Several reports list an event's **stages**, which are read from its events in order:

| Stage | Opens at | Done at | Who |
|---|---|---|---|
| Document submission | the documents are requested, or a query goes to the site | the site signs its submission | the site |
| Quality check | the Flow 2 hand-off | the Safety Specialist signs the Quality Check, or sends a query | the Safety Specialist |
| Adjudicator assignment | the Flow 3 hand-off, or a re-adjudication starts | the adjudicators are assigned, or no adjudication is needed | whoever the study names to assign by hand (the Data Manager by default), or automatic |
| Adjudication 1, Adjudication 2 | the assignment | that adjudicator signs | the assigned adjudicator, after any reassignment |
| Adjudication 3 | the two answers disagree | Adjudicator 3 signs | Adjudicator 3 |
| Committee review | the event goes to the committee | the consensus is signed, or more data is asked for | the committee |
| Outcome sign-off | an agreed or settled outcome | the Chair signs it off, or the outcome is derived where the study has no Chair's signature | the Chair |

In a re-adjudication round (round 2 onwards), Adjudication *n* is called **Re-adjudication *n***. A stage's status is Complete, Assigned (still open) or Cancelled (the event was withdrawn while the stage was open).

## The reports

### Master Tracker

One row per event and required document, plus one row for each further document the site uploaded.

Site Number, Site Name, Subject Number, Subject Status, Visit/Event Name, Visit/Event Date, Visit/Event Status, Is this the last event?, Review Status, AE Term, QC Pass Date, QC Fail Date, Requirement Name, Requirement Type, Upload User, Upload Date, Override Reason, Override Comment, Override User, Override Timestamp, Comments, Comment User, Comment Date

- **Visit/Event Name:** the AE ID. **Visit/Event Date:** the AE's onset date from the EDC record.
- **Visit/Event Status:** the case status in the downloader's role's words.
- **Review Status:** the Quality Check's status: Not started, In review, Query sent to the site, or Passed.
- **QC Pass Date:** the date the Quality Check was signed. **QC Fail Date:** the date of the latest query to the site.
- **Requirement Name:** the document type's label from the study's document checklist. **Requirement Type:** Required (on the checklist for this event) or Additional.
- **Upload User, Upload Date:** who uploaded the document of that type, and when.
- **Left empty:** the tool records none of these: Subject Status, Is this the last event?, the four override columns, and the three comment columns.

### Task Assignment

One row per stage of each event.

Site Number, Subject Number, Visit/Event Name, Review Name, Review Complete Date, Task Status, Assignee, Assignee Status

- **Review Name:** the stage.
- **Assignee:** the person named for the stage. If nobody is named, it is whoever completed the stage, else the team.
- **Assignee Status:** Active (still a member of the study) or Removed. It is empty when no single person was named.

### Visit Event Workflow

One row per event.

Site Number, Subject Number, Internal Subject ID, Visit/Event Name, Visit/Event ID, Visit/Event Status, Open Query, Event Create Date, Submission Date, then for each stage in the order of the stages table: *Stage* Assignee, *Stage* Task Create Date, *Stage* Task Complete Date, *Stage* Turnaround Time, then Complete Turnaround Time

- **Internal Subject ID:** the subject number. The tool has only one subject identifier.
- **Visit/Event ID:** the case ID.
- **Open Query:** Yes while a query waits for the site.
- **Submission Date:** the site's first signed submission.
- **Stage columns:** the latest instance of each stage. Re-adjudication stages appear in their base stage's columns.
- **Turnaround:** in days.
- **Complete Turnaround Time:** from the event's creation to its closing, empty until it closes.

### Workflow Summary

One row per stage of each event.

Site, Subject, Visit/Event Name, Visit/Event Date, Review Name, Review Available Date, Review Complete Date, Review Status

**Review Available Date** is the date the stage opened.

### Submission Details

One row per document currently held for an event. A deleted document is left out.

Site, Subject, Visit/Event Name, Visit/Event Date, Requirement Name, Upload Type, Upload Date, Override Reason, Override Comment, Override Timestamp

- **Upload Type:** the kind of file, for example PDF document, Image or Spreadsheet.
- **Left empty:** the override columns. The tool has no override of a requirement.

### Latest Adjudication Outcome and Latest Re-adjudication Outcome

One row per adjudicator's signed answers. These reports use the latest pass of the event's first round, or of its latest re-adjudication round (round 2 onwards).

Site ID, Subject Number, Event Name, Event ID, Event Status, Task/Review Name, Date of Adjudication, AE Number, Adverse Event Term, Adjudicated Adverse Event Term, then every question of the study's adjudication form in the form's order

- **Question order:** the form in use first, then any question that only an earlier version asked.
- **Answers:** labels. A date is in the report's format.
- **Adverse Event Term:** the EDC term.
- **Adjudicated Adverse Event Term:** the answer to the form's event classification question, or else to its first question with choices.
- **Adjudication 3:** answers only the disputed questions, so its other cells are empty.

### Overall Adjudication Outcome and Overall Re-adjudication Outcome

One row per event with an outcome for that round. The columns are the same as the Latest outcome reports.

- **Values:** the values the outcome holds, whether agreed, settled by Adjudicator 3 or decided by the committee.
- **Task/Review Name:** Overall adjudication outcome, or Overall re-adjudication outcome.
- **Date of Adjudication:** the date the outcome was derived.

### Audit Log

One row per log entry, oldest first.

Timestamp (UTC), User, Action Type, Description, Site, Subject, Event, Task, Target User, Old Value, New Value, Reason, Signature

- **Sources:**
  - the case events, as the app's audit trail shows them;
  - the study register: studies, members and roles, people and access levels;
  - the configuration log and the forms log;
  - the report downloads.
- **What each role gets:** the Data Manager gets all of these. The Database Programmer gets the register, the configuration, the forms and the downloads. The Admin gets the register, every person's changes and the downloads.
- **Target User, Old Value, New Value:** for a role change, an access-level change or a reassignment.
- **Signature:** the signer and the signature's meaning.

### User Roles

One row per member of the study.

User Name, Site, Permission/Role, Creation Date

- **Site:** a site user's site number.
- **Permission/Role:** the study role (with "committee Chair" where it applies) and the person's access level, for example `Data manager; Viewer`.
- **Creation Date:** when they were added to the study.

### Queries and Query Details

Queries has one row per query to a site. Query Details has one row per reason of each query.

Queries: Site Number, Subject Number, Visit/Event Name, Query ID, Query Status, Query Source, Raised By, Raised Date, Response Date

Query Details: Site Number, Subject Number, Visit/Event Name, Query ID, Reason, Query Text, Raised By, Raised Date

- **Query ID:** the case ID and the query's number in the case, for example `DEMO01-0001-Q1`.
- **Query Source:** Quality check, or Adjudication for a request for more data.
- **Query Status:** Open, Answered (the site signed a new submission) or Closed (the event was withdrawn).
- **Response Date:** the date of that submission.

## Not built

- **User Timing** needs to know when a person opens a task and when they leave it, and how long they are inactive. The tool records none of this, only when a step is completed. The Reports tab says so.
