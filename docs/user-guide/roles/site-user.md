# Site user guide

For the site staff who send a patient's documents for adjudication. In the test round, sign in as **Site user 101** (Larkfield General Hospital), **Site user 102** or **Site user 104**.

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/site-user.md).

## What you can see

- **Menu:** *My tasks*, *Cases*, *Reports* and *Studies*.
- **Cases:** only your own site's cases.
- **Case tabs:** *Documents* and *Case record*.
- After you submit, you see the case's progress up to the quality check. Once it is with adjudication you see only "With adjudication", never the adjudicators or their answers.

## Before you start

- Use **only the synthetic sample files** you were given. Each subject has its own folder, named after the subject and AE, for example `DEMO01-101-0001_AE-001`.
- **Never upload real patient data.**

## Task 1: Find the case that needs your documents

1. Sign in (choose your site user, password `demo`, **Sign in**).
2. If you see *Your studies*, click **Work in this study** next to the study.
3. Click **My tasks** in the menu.
4. Find the task *Upload the documents* for your case.
5. Click **Open**.

![My tasks for a site user](../images/site-my-tasks.png)

The case opens on the *Documents* tab. The shaded line under the stage bar lists the documents the study asks for.

## Task 2: Upload the documents

![The upload area](../images/site-upload.png)

1. Open the sample folder for this subject on your computer (for DEMO01-0001: `DEMO01-101-0001_AE-001`).
2. Select all the files in the folder.
3. Drag them onto the area *Drop the documents here, or click to choose them*. Or click the area and choose the files.
4. Wait. The tool recognises each file's type and removes identifiers. A scanned page takes a few seconds; a whole case can take a minute or more.
5. When each file shows **Verified** in the *Files* list on the right, carry on with Task 3.

![Files verified and the redactions listed](../images/site-files-verified.png)

If a file shows a problem instead of *Verified*, read the message next to it. You can **Remove file** and upload it again, or click **Add more documents** to add a missing one.

**Correcting a document type.** Each file's type (for example *Discharge or death summary*) is chosen from its content. If it is wrong, choose the right type in the box next to the file name.

## Task 3: Check the redactions

Each file you uploaded is shown as it will be sent, with everything identifying blacked out.

1. In the *Files* list, click a file.
2. Look through its pages with the page numbers above the preview.
3. On the right, under *Redacted text*, each blacked-out item is listed with the original text, its type (for example *Patient name*) and where it is.
4. Click an item to outline it on the page.

![A redaction outlined on the page](../images/site-redaction-selected.png)

For each item:

- If it identifies the patient, leave it on **Keep redacted** (the default).
- If it is not an identifier (for example a drug name read as a person's name), click **Remove redaction** and type why.

**Something was missed?** If a name, signature or stamp is still visible on the page, drag a box over it on the preview. It is blacked out.

5. Click **Save decisions**.
6. Repeat for each file.

After you save, the tool checks the file again from scratch. If anything identifying is still found, the file is not *Verified* and you cannot sign until it is fixed.

## Task 4: Sign and submit

1. Scroll down to *Sign and submit*.
2. Click **Sign and submit**.
3. Read the confirmation: the documents are complete and de-identified, and a signed submission cannot be changed.
4. Type your password (`demo`).
5. Click **Sign and submit** in the window.

![The signature window](../images/site-sign-dialog.png)

The case moves to *Submitted*, and the line under the stage bar says *Signed and submitted. Nothing more is needed from you.*

![After submitting](../images/site-submitted.png)

You can sign only when every file is *Verified*.

## Task 5: Answer a query

The Safety Specialist may send a query: for example a document is missing or is about another patient. The case comes back to you with a new task in *My tasks*.

1. Click **My tasks**, then **Open** on the query task.
2. Read the query at the top of the *Documents* tab, under *Query from the quality check*: the reasons and which documents are missing.
3. Upload the missing or corrected documents (as in Task 2).
4. Check the redactions (Task 3).
5. Sign and submit again (Task 4).

![A query from the Safety Specialist](../images/site-query.png)

## Task 6: Follow your cases

1. Click **Cases** in the menu to see all your site's cases and their stages.
2. Click a case to open it.
3. Click the **Case record** tab to see everything that happened on it, with who and when.

## What you can't do

- Open another site's cases.
- See who adjudicates your cases, or any adjudication answers.
- Change a submission after signing it. If something must change, the Safety Specialist sends a query.
- Sign while any file is not *Verified*.
- Open the AE form, the quality check, the dashboard, the study configuration or the AE import.

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to the report you want.

![Reports for a site user](../images/reports-site.png)

You can download the **Master Tracker**, **Workflow Summary**, **Submission Details**, **Queries** and **Query Details**. Each holds only your own site's cases, and only the stages up to the quality check. Files are named like `DEMO01_Master Tracker_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Never upload real patient data**, not even a single page.
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **Removing identifiers takes time** on a busy laptop: up to a few minutes for a case. Wait, then reopen the case.
- **Removing a redaction can make the check flag the text next to it.** For example, once a hospital name is shown, the line beside it may be flagged as a place. Black it out, or keep the first redaction. Use *Remove redaction* only for text that is clearly not an identifier.
- **The sample folders hold only the files listed for each subject.** A query asking for a document the folder does not have (for example a discharge summary for DEMO01-0003) cannot be fully answered in this round. Note it in your test results.
- **The ZIP upload folder** mentioned on the upload screen is for the tool's own folder on the laptop. In this round, upload by dragging the files.
