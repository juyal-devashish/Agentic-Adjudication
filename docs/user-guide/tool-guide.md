# Event adjudication tool: user guide

For everyone testing the tool in the January 2027 test round. It explains what the tool does, who does what, and where to find every screen. Each role also has its own step-by-step guide and a one-page quick start (see [the list at the end](#guides-for-each-role)).

To start the tool on your laptop, or to reach the shared laptop over VPN, follow **the setup instructions** from IT. This guide starts once the tool is open in your browser.

## Contents

1. [What the tool does](#1-what-the-tool-does)
2. [The workflow](#2-the-workflow)
3. [Roles and what each does](#3-roles-and-what-each-does)
4. [Signing in and choosing a study](#4-signing-in-and-choosing-a-study)
5. [The screen layout](#5-the-screen-layout)
6. [Every menu item and where to find it](#6-every-menu-item-and-where-to-find-it)
7. [The case screen and its tabs](#7-the-case-screen-and-its-tabs)
8. [The Reports tab](#8-the-reports-tab)
9. [Access levels](#9-access-levels)
10. [Known limits in this test round](#10-known-limits-in-this-test-round)
11. [Glossary](#11-glossary)

## 1. What the tool does

The tool takes a serious adverse event (AE) reported in a clinical study through to a signed adjudication outcome:

- The AE records come from the study's EDC. The tool turns the ones that meet the study's rules into **cases**, and explains why each other record is not a case.
- The site uploads the patient's documents. The tool **removes identifiers** (names, dates of birth, hospital numbers and so on) from every page and checks the result again from scratch. The site reviews the redacted pages and signs.
- The Safety Specialist checks that the documents are complete, with help from an **AI Suggestion**, and signs the **narrative** that the adjudicators will read.
- Two **adjudicators** review the case independently. If they disagree, a third adjudicator and then the committee decide.
- The **committee Chair** signs the outcome off, and the tool sends it to the EDC.

Every action is recorded with who did it and when, in a record nobody can change afterwards.

> **Synthetic data only.** Everything in this test round is invented test data. The orange bar at the top of every screen says so.

## 2. The workflow

The study team describes the workflow in six steps. The table shows where each one happens in the tool and who acts.

| Step | Where in the tool | Who acts |
|---|---|---|
| **Reported** | The AE record is imported and becomes a case (*Case created*). The site uploads documents, identifiers are removed, the site reviews and signs (*Documents requested*, *Removing identifiers*, *Site review*, *Submitted*) | Data Manager, Site user |
| **Safety assessment** | *Quality check*: the Safety Specialist reviews the checks, the AI Suggestion and the narrative, then signs the pass with the narrative, or sends a query to the site | Safety Specialist |
| **Reviewed** or **Adjudication Required** | *Ready for adjudication*. In a study whose rules say some cases need no adjudication, the Safety Specialist confirms on the *Adjudication needed?* tab that the case closes as reviewed, or sends it to adjudication | Safety Specialist, Data Manager (assigns the adjudicators) |
| **Adjudication form** | *Adjudication*: two adjudicators each fill in and sign the adjudication form. If they disagree, Adjudicator 3 answers the disputed questions, then the committee meets | Adjudicators, CEC Coordinator, committee Chair |
| **Pending Signature** | *Outcome*: the outcome is derived from the signed answers and waits for the committee Chair | Committee Chair |
| **Signed** | The Chair has signed the outcome off. It is exported to the EDC and the case is *Closed* | The tool |

Every case screen shows these stages as a numbered bar, with the current stage highlighted:

![The stage bar on a case](images/case-stage-bar.png)

**Your tasks.** You never need to search for work. *My tasks* lists everything waiting for you, and **Open** takes you straight to the step. In this test round no e-mail or Teams messages are sent (see [Known limits](#10-known-limits-in-this-test-round)), so check *My tasks*.

**Waiting times.** Some steps are done by the tool between people's steps: removing identifiers, the quality check, comparing the reviews and the export. They take from a few seconds to a few minutes. If a task has not appeared yet, wait a minute and open *My tasks* again.

## 3. Roles and what each does

You may have a different role in each study. Your role decides what you see and what you can do.

| Role | What they do | Guide |
|---|---|---|
| **Admin** | The tool's administrator. Adds people to the tool, gives each an access level, and sees every study with its members. Is in no study, gives no study roles, and sees no cases | [Admin guide](roles/admin.md) |
| **Database Programmer** | Sets each study up: its forms, its configuration and its members. The only role that adds people to a study and gives them their role and site. A second Database Programmer approves each configuration version. Sees no cases | [Database Programmer guide](roles/database-programmer.md) |
| **Data Manager** | Runs the study day to day: imports AE records, fills the AE form, assigns the adjudicators, and follows every case on the Dashboard | [Data Manager guide](roles/data-manager.md) |
| **Site user** | Uploads the patient's documents for their own site's cases, checks the redactions, and signs and submits. Answers queries | [Site user guide](roles/site-user.md) |
| **Safety Specialist** | Does the quality check on every submitted case and signs the narrative, or sends a query to the site | [Safety Specialist guide](roles/safety-specialist.md) |
| **CEC Coordinator** | Records the committee meeting when the adjudicators disagree, follows outcomes, and starts a re-adjudication | [CEC Coordinator guide](roles/cec-coordinator.md) |
| **Adjudicator** | Reviews the cases assigned to them and signs their answers on the adjudication form, without seeing anyone else's. Adjudicator 3 answers only the questions the first two disagreed on | [Adjudicator guide](roles/adjudicator.md) |
| **Committee Chair** | An adjudicator who also chairs the committee: signs the committee's consensus and signs off every outcome. Only the Chair signs the outcome off | [Committee Chair guide](roles/committee-chair.md) |

The demo people are named after their roles (*Data Manager*, *Site user 101*, *Adjudicator A* and so on). Adjudicator A is the committee Chair.

## 4. Signing in and choosing a study

1. Open the tool in your browser (the address is in the setup instructions).
2. Under **Who are you?**, choose your demo person.
3. Type the password: `demo`.
4. Click **Sign in**.

![The Sign in screen](images/sign-in.png)

In this test round anyone can sign in as anyone. The real tool will use your company account.

**Choosing a study.** If you are in more than one study, you first see *Your studies*. Each study shows your role in it.

1. Find the study you want to work in.
2. Click **Work in this study**.

The study's name is then shown at the top left of every screen. To change study, click **Studies** in the menu and choose another one.

![Your studies](images/dm-your-studies.png)

**Signing out.** Click **Sign out** at the top right.

## 5. The screen layout

![The screen layout](images/dm-my-tasks.png)

- **Orange bar** (top): a reminder that only synthetic data may be used.
- **Header**: the study you are working in, your site (site users only), your name and **Sign out**.
- **Menu** (left): the screens your role can open. The number next to *My tasks* is how many tasks wait for you.
- **Main area**: the screen you chose.

On a phone or a narrow window the menu folds away; click the **☰** button at the top left to open it.

## 6. Every menu item and where to find it

Each role sees only its own menu items.

| Menu item | What it is for | Who has it |
|---|---|---|
| **Dashboard** | Counts of cases by stage, cases created and closed over time, cases stuck longer than a chosen number of days, and each adjudicator's workload | Data Manager |
| **My tasks** | Everything waiting for you, each with **Open** | Data Manager, Site user, Safety Specialist, CEC Coordinator, Adjudicator |
| **Cases** (adjudicators: **My cases**) | Every case you may see, with its stage. Click a case to open it. Adjudicators see only the cases assigned to them | Data Manager, Site user, Safety Specialist, CEC Coordinator, Adjudicator |
| **AE import** | Pull AE records from the EDC, import an AE file, see why each record did or did not become a case, and enter an AE by hand | Data Manager |
| **Study configuration** | The study's settings, as a draft that a second Database Programmer approves: forms in use, flow steps, qualification rules, adjudicator assignment, AI, EDC connection, go-live check and history | Database Programmer |
| **Study forms** | Build and publish the study's AE form, adjudication form and safety assessment form, from the library or from scratch | Database Programmer |
| **Study members** | The study's details, its members with their roles and sites, adding a person to the study, and the study's audit trail | Database Programmer |
| **Admin** | Everyone who can sign in, with their access level; add a person or change one; every study with its status and members; a log of changes | Admin |
| **Reports** | Download the reports your role may see, as Excel files | Everyone |
| **Studies** | The studies you belong to, your role in each, and **Work in this study**. A Database Programmer with the study manager access level can also create a study here | Everyone in more than one study, and study managers |

## 7. The case screen and its tabs

Click a case anywhere (on *Cases*, *My tasks* or the Dashboard) to open it.

![A case screen](images/dm-assignments.png)

- **Top**: the case ID, its current stage and since when, the event, onset date, subject, site and AE number.
- **Stage bar**: the ten stages from *Case created* to *Closed*.
- **Next step** (the shaded line under the stage bar): what happens next, and whether it is your step.
- **Tabs**: the parts of the case you may open. Your own work comes first.
- **Files** (right): the case's documents, each with its type and whether it passed the identifier check.

| Tab | What it shows | Who sees it |
|---|---|---|
| **Documents** | Upload the documents, review each redaction, sign and submit (site); the redacted documents (others) | Site user, Safety Specialist, Data Manager |
| **AE form** | The adverse event data, filled from the EDC and completed by the Data Manager. Read-only for others | Data Manager, Safety Specialist, CEC Coordinator |
| **Quality check** | The checks, the AI Suggestion, the match with the EDC, the narrative, and the pass or query decision | Safety Specialist |
| **Adjudication needed?** | Only in a study whose rules can let a case close without adjudication: confirm it closes as reviewed, or send it to adjudication | Safety Specialist |
| **Assignments** | Choose the two adjudicators and start the reviews; start a re-adjudication | Data Manager (assigning), CEC Coordinator |
| **My review** | The adjudication form to fill in and sign, with the dossier and narrative | Adjudicator (assigned cases only) |
| **Committee** | Record the committee meeting (CEC Coordinator); sign the consensus (Chair) | CEC Coordinator, committee Chair, only when the committee is needed |
| **Outcome** | The outcome, where each answer came from, who signed, and the export to the EDC | Data Manager, Safety Specialist, CEC Coordinator, Adjudicator |
| **Case record** | Everything that happened on the case, with who and when. Read-only | Everyone who can open the case |

**Blinding.** A site sees no adjudication details: after submission its case shows only "With adjudication". An adjudicator sees no other adjudicator's answers before signing their own.

## 8. The Reports tab

Click **Reports** in the menu. You see the reports your role may download, each with a short description.

![The Reports tab](images/reports-dm.png)

1. Find the report you want.
2. Click **Download .xlsx**.
3. Open the downloaded file in Excel.

Each report holds only what you may see: a site user gets only their own site's cases, an adjudicator only their own tasks. Every download is recorded in the Audit Log.

**File names** follow `<Study>_<Report Name>_<date>.xlsx`, for example `DEMO01_Master Tracker_2027-01-06.xlsx`.

**Dates** look like `06-Jan-2027`. An empty date stays empty. Answers are shown as words (for example *Myocardial infarction*), never as codes.

| Report | What it lists | Site user | Safety Specialist | CEC Coordinator | Data Manager | Adjudicator | Database Programmer | Admin |
|---|---|---|---|---|---|---|---|---|
| Master Tracker | One row per event and required document, plus each further document the site uploaded | ✓ | ✓ | ✓ | ✓ | | | |
| Task Assignment | One row per stage of each event: who it is assigned to, its status and dates | | ✓ | ✓ | ✓ | ✓ (own) | | |
| Visit Event Workflow | One row per event, with each stage's assignee, dates and turnaround time | | ✓ | ✓ | ✓ | | | |
| Workflow Summary | One row per stage of each event, with its status and dates | ✓ | ✓ | ✓ | ✓ | | | |
| Submission Details | One row per document held for each event | ✓ | ✓ | ✓ | ✓ | | | |
| Latest Adjudication Outcome | One row per adjudicator's signed answers in round 1, one column per form question | | ✓ | ✓ | ✓ | | | |
| Overall Adjudication Outcome | One row per event with an outcome in round 1: the final answers | | ✓ | ✓ | ✓ | | | |
| Latest Re-adjudication Outcome | As Latest, for the latest re-adjudication round | | ✓ | ✓ | ✓ | | | |
| Overall Re-adjudication Outcome | As Overall, for the latest re-adjudication round | | ✓ | ✓ | ✓ | | | |
| Audit Log | One row per recorded action, oldest first: who, when, what, old and new values | | | | ✓ | | ✓ (set-up) | ✓ (people) |
| User Roles | One row per study member: role, site and access level | | | | ✓ | | ✓ | ✓ |
| Queries | One row per query to a site | ✓ | ✓ | ✓ | ✓ | | | |
| Query Details | One row per reason of each query | ✓ | ✓ | ✓ | ✓ | | | |

A site user sees only the stages up to the quality check. The Admin first chooses a study, then downloads. The column-by-column description of each report is in [reports.md](../reports.md).

**User Timing** (how long each person took over each task) is not available in this round: the tool does not yet record when a task is started and finished. The Reports tab says so.

## 9. Access levels

The Admin gives every person an access level. It applies across the whole tool, on top of their role in each study.

| Access level | What it allows |
|---|---|
| **Study manager** | Everything a study editor can do, and creating studies (with a Database Programmer role) and changing their details |
| **Study editor** | Working inside a study in their role: uploading, editing and signing |
| **Viewer** | Opening screens and downloading reports only. A note at the top of the menu says *Read-only access (Viewer)*, and every change is refused, whatever the role |

The demo person *Data Manager (read only)* is a viewer.

## 10. Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Never upload real patient data**, not even a single page.
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **The sign-in is a demo.** Anyone can choose anyone, and every password is `demo`.
- **Steps the tool does take time.** Removing identifiers, the quality check and the export can take a few minutes. Wait, then open *My tasks* again.
- **Pull AE records now** reads a small invented EDC. Once its records are imported, pulling again creates no new cases.
- **Excluding an adjudicator from the case's own site** cannot be seen with the demo people: none of the demo adjudicators belongs to a site.
- **The committee needs three people present.** When recording a meeting, keep at least three attendees, including the Chair, or the quorum is not met.
- **User Timing report** is not available (see [section 8](#8-the-reports-tab)).
- **A study you create** starts with no cases, and the invented EDC knows only the Demo Study's subjects.

## 11. Glossary

| Term | Meaning |
|---|---|
| **Access level** | What a person may do anywhere in the tool: study manager, study editor or viewer |
| **Adjudication form** | The questions every adjudicator answers on a case. Built by the Database Programmer |
| **Adjudicator 3** | A third adjudicator who answers only the questions the first two disagreed on |
| **AE** | Adverse event |
| **AE form** | The adverse event data for a case, filled from the EDC and completed by the Data Manager |
| **AI Suggestion** | The AI's findings for the quality check, each with its reasons and quotes from the documents. It never decides |
| **Case** | One adverse event of one subject that meets the study's rules, followed from intake to outcome |
| **Case record** | Everything that happened on a case, with who and when. Nobody can change it |
| **Committee** | The adjudicators who decide the questions Adjudicator 3 could not settle. It meets outside the tool |
| **Consensus** | The committee's decision on each open question, signed by its Chair |
| **Disputed question** | A question where the two adjudicators' answers do not agree |
| **Dossier** | The single PDF the adjudicators read: a cover, the EDC summary and the redacted documents |
| **EDC** | The study's electronic data capture system, where the AE records come from and the outcome goes |
| **Narrative** | The short, facts-only summary of the case that every adjudicator reads, signed by the Safety Specialist |
| **Not eligible** | An AE record that does not meet the study's rules, so it is not a case. The tool shows which rule it failed |
| **Outcome** | The final answer to each question, with where it came from, signed off by the committee Chair |
| **Quality check** | The Safety Specialist's review that a case's documents are complete and describe the AE in the EDC. Not a medical judgement on the event |
| **Query** (site query) | The Safety Specialist's signed request to the site for more or corrected documents |
| **Re-adjudication** | A new round of adjudication on a closed case, started by the CEC Coordinator with a reason |
| **Redaction** | Text or an area blacked out of a document because it identifies the patient |
| **Round** | One adjudication of a case, from assignment to outcome |
| **Safety assessment form** | A study's form for the safety assessment (seriousness, expectedness, causality), filled by the Safety Specialist at the quality check where the study uses one |
| **Study configuration** | A study's settings, changed as a draft and approved by a second Database Programmer as a new version |
| **Subject** | The study participant the AE belongs to, shown by subject number only |
| **Task** | A step waiting for you, listed on *My tasks* |
| **Verified** | A document that passed the identifier check: nothing identifying was found after redaction |

## Guides for each role

| Role | Step-by-step guide | One-page quick start |
|---|---|---|
| Admin | [roles/admin.md](roles/admin.md) | [quick-start/admin.md](quick-start/admin.md) |
| Database Programmer | [roles/database-programmer.md](roles/database-programmer.md) | [quick-start/database-programmer.md](quick-start/database-programmer.md) |
| Data Manager | [roles/data-manager.md](roles/data-manager.md) | [quick-start/data-manager.md](quick-start/data-manager.md) |
| Site user | [roles/site-user.md](roles/site-user.md) | [quick-start/site-user.md](quick-start/site-user.md) |
| Safety Specialist | [roles/safety-specialist.md](roles/safety-specialist.md) | [quick-start/safety-specialist.md](quick-start/safety-specialist.md) |
| CEC Coordinator | [roles/cec-coordinator.md](roles/cec-coordinator.md) | [quick-start/cec-coordinator.md](quick-start/cec-coordinator.md) |
| Adjudicator | [roles/adjudicator.md](roles/adjudicator.md) | [quick-start/adjudicator.md](quick-start/adjudicator.md) |
| Committee Chair | [roles/committee-chair.md](roles/committee-chair.md) | [quick-start/committee-chair.md](quick-start/committee-chair.md) |

To record your test results, use the UAT workbook: [uat-test-script.xlsx](uat-test-script.xlsx).
