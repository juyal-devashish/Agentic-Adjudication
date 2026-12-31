# Data Manager guide

For the Data Manager, who runs a study day to day: brings the AE records in, completes the AE form, assigns the adjudicators, and follows every case. In the test round, sign in as **Data Manager**. **Data Manager (read only)** is the same role with the Viewer access level (see [Read-only access](#read-only-access-viewer)).

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/data-manager.md).

## What you can see

- **Menu:** *Dashboard*, *My tasks*, *Cases*, *AE import*, *Reports* and *Studies*.
- **Cases:** every case in the study.
- **Case tabs:** *AE form*, *Documents*, *Outcome*, *Assignments* (when the case is ready for adjudication) and *Case record*.
- You do not see the quality check screen, the adjudicators' answers before the outcome, or the study configuration.

## Task 1: Sign in and choose the study

1. Sign in (choose **Data Manager**, password `demo`, **Sign in**).
2. On *Your studies*, find the study, for example *Demo Study*. It shows your role there.
3. Click **Work in this study**.

![Your studies](../images/dm-your-studies.png)

The study's name is now at the top left. You may have a different role in another study.

## Task 2: Import the AE records

When an AE file is waiting, *My tasks* shows *1 AE file waiting to be imported*.

![The Data Manager's tasks](../images/dm-my-tasks.png)

1. Click **My tasks**, then **Open** on that task. Or click **AE import** in the menu.
2. Click **Import queued files**.
3. Read the result, for example *4 records, 3 new cases, 1 not eligible*.

![AE import](../images/dm-ae-import.png)

The *Import results* table lists every record: its subject, AE number, result and, for a new case, the case ID.

![Import results](../images/dm-import-results.png)

**Why a record is not a case.** Click its row. The panel on the right shows each of the study's rules, whether it was met, and the value it was checked against.

![Why a record is not eligible](../images/dm-not-eligible.png)

**Other ways to bring records in** (all on *AE import*):

- **Pull AE records now** fetches the study's AE records from the EDC and imports them in one step. Records already imported and unchanged are skipped.
- **Import a file**: click *Choose a file*, pick an AE export (CSV or XLSX), then click **Import file**.
- **Enter an AE by hand**: click **Open the form**, fill in the record, and click **Save AE**. Use this when the EDC entry is not ready yet. The record goes through the same rules and is marked as entered by hand. **Close the form** leaves without saving.

![Entering an AE by hand](../images/dm-enter-by-hand.png)

**Cases to check** at the bottom lists any case whose EDC record changed after import, so you can look at it.

If nobody imports a waiting file within 5 minutes, the tool imports it by itself.

## Task 3: Complete the AE form

Each new case's AE form is filled from the EDC where it can be. You complete the rest.

1. Click **Cases** in the menu.
2. Click the case, for example **DEMO01-0001**.
3. Click the **AE form** tab.
4. Check the values marked *from the EDC*.
5. Fill in each required field still empty (marked `*`), for example **Action taken with the study drug**.
6. Click **Submit the AE form**.

![The AE form](../images/dm-ae-form.png)

The form is then read-only and shows which version it was submitted with. The adjudicators read it as submitted.

![The submitted AE form](../images/dm-ae-form-submitted.png)

If the tab says the study has no published AE form yet, ask the Database Programmer to publish one.

## Task 4: Follow the case while the site and Safety Specialist work

You have nothing to do until the case is ready for adjudication:

- The site uploads and signs the documents (stages 2 to 5).
- The Safety Specialist does the quality check (stage 6).

To see where each case is, click **Cases**, or open a case and read the stage bar and the line under it.

![Cases](../images/dm-cases.png)

## Task 5: Assign the adjudicators

When the quality check is signed, *My tasks* shows *Assign the adjudicators* for the case.

![The assignment task](../images/dm-task-assign.png)

1. Click **Open** on the task. The case opens on the **Assignments** tab.
2. Click the **Choose** box under *Adjudicators (up to 2)*.
3. Choose the first adjudicator, for example **Adjudicator A**.
4. Click **Add**.
5. Click **Choose** again and choose the second adjudicator, for example **Adjudicator B**.
6. Click **Add**.

![Choosing the adjudicators](../images/dm-assignments.png)

Until you start the reviews, nobody is told, and you can click **Take off** to change a choice.

7. Click **Start the reviews**.

![Two adjudicators chosen](../images/dm-assignments-chosen.png)

Both adjudicators now get a task, and their independent, blinded reviews open. Every choice and change is in the *Case record*.

## Task 6: Follow adjudication and the outcome

The adjudicators, the committee (if needed) and the committee Chair do the rest. You can:

- open the case's **Outcome** tab to see the outcome once it is ready, read-only;
- see when the case is *Closed* and exported to the EDC.

![The outcome of a closed case](../images/cec-outcome-closed.png)

## Task 7: Use the Dashboard

1. Click **Dashboard** in the menu.
2. Choose a study under **Study**, or keep *All your studies*.
3. Read the counts at the top: total, open, awaiting safety assessment, adjudication required, awaiting adjudicator, pending signature, signed, and reviewed but not adjudicated.
4. Under **Cases by stage**, see how many cases are at each stage. Click *Show the numbers as a table* for the figures.
5. To find cases stuck in one stage, change **Stuck after (days)**, for example to 0, and look under **Stuck cases**. Click a case ID to open it.
6. Under **Adjudicator workload**, see how many reviews each adjudicator holds. Only counts are shown; nobody's answers.

![The Dashboard](../images/dm-dashboard.png)

Only the Data Manager has the Dashboard.

## Task 8: Work in another study

1. Click **Studies** in the menu.
2. Click **Work in this study** next to the other study.

Your role, tasks and cases change to that study's.

## Read-only access (Viewer)

If your access level is **Viewer** (the demo person *Data Manager (read only)*), you see the same screens with a note in the menu: *Read-only access (Viewer): you can open and download, not change.* Every button that would change something is refused with a message. You can still open every case and download your reports.

![The read-only note](../images/viewer-note.png)

![A change refused for a viewer](../images/viewer-refused.png)

## What you can't do

- Do the quality check or sign the narrative (the Safety Specialist does).
- See an adjudicator's answers before the outcome, or change an outcome.
- Choose an adjudicator from the case's own site (they are never offered).
- Change the study's configuration, forms or members (the Database Programmer does).
- Add people to the tool (the Admin does).

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to the report you want.

![Reports for the Data Manager](../images/reports-dm.png)

You can download all 13 reports: Master Tracker, Task Assignment, Visit Event Workflow, Workflow Summary, Submission Details, the four outcome reports, Audit Log, User Roles, Queries and Query Details. Files are named like `DEMO01_Master Tracker_2027-01-06.xlsx`. See the [tool guide](../tool-guide.md#8-the-reports-tab) for what each holds.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Never upload real patient data**, and never import a real AE export.
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **Pull AE records now** reads a small invented EDC. Once its records are imported, pulling again creates no new cases.
- **Excluding an adjudicator from the case's own site** cannot be seen with the demo people: none of the demo adjudicators belongs to a site, so all three are offered.
- **The Dashboard's "Reviewed, not adjudicated"** stays 0 in the demo studies: none of them lets a case close without adjudication.
- **Steps the tool does take time** on a busy laptop: the quality check can take a few minutes after the site signs.
