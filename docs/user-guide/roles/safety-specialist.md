# Safety Specialist guide

For the Safety Specialist, who does the quality check on every case the site submits. One signature passes the quality check together with the narrative the adjudicators will read. Or you send a query back to the site. In the test round, sign in as **Safety Specialist**.

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/safety-specialist.md).

## What you can see

- **Menu:** *My tasks*, *Cases*, *Reports* and *Studies*.
- **Cases:** every case in the study.
- **Case tabs:** *Quality check*, *Adjudication needed?* (only in studies that use it), *Documents*, *AE form*, *Outcome* and *Case record*.
- You see the redacted documents only, never the originals.

## What the quality check is

The quality check answers two questions: are the documents complete, and do they describe the adverse event recorded in the EDC? It is not adjudication; you make no medical judgement on the event itself.

When the site signs, the tool prepares everything for you:

- **Checks**: tests run by code, for example *Required documents are present* and *All documents are about this patient*.
- **AI Suggestion**: the AI's findings, each with its reasons and quotes from the documents. Code checks every quote against its page. A finding the AI is unsure of shows as *Not sure*. The AI never decides.
- **Suggested outcome**: *pass* or *query*, worked out by code from the checks and the AI Suggestion. There is none when something important is *Not sure*.
- **Narrative**: a draft summary of the case, each statement citing a dossier page.

## Task 1: Open the quality check

1. Sign in (choose **Safety Specialist**, password `demo`, **Sign in**).
2. If you see *Your studies*, click **Work in this study** next to the study.
3. Click **My tasks**.
4. Find *Review the Quality Check and sign*. The task says what is suggested: *pass*, *query* or *none*.
5. Click **Open**.

![The Safety Specialist's tasks](../images/ss-my-tasks.png)

The task appears a short while after the site signs: about 20 seconds normally, a few minutes on a busy laptop.

## Task 2: Review the checks and the AI Suggestion

The case opens on the **Quality check** tab.

![The quality check](../images/ss-quality-check.png)

1. Under **Checks**, read each check's result (*Passed*, *Failed* or *Not sure*) and its details.
2. Read the **Suggested outcome** below the checks.
3. Under **AI Suggestion**, read the summary and **Documents**: whether the required documents are complete, and which others would help (advice only).
4. Under **Match with the EDC**, compare each EDC field (event term, onset date, end date, outcome, serious) with what the documents say. Each row shows *Matches*, *Does not match* or *Not sure*, the reason, and the quoted passages with their pages.
5. To read a document, click it in the *Files* list on the right, or click **Show the documents** at the bottom.

## Task 3: Check and edit the narrative

1. Under **Narrative**, read the draft on the left.
2. On the right, under **Check it against the dossier**, click a page the narrative cites (for example **p. 2**) to see that dossier page.
3. Edit the text if needed. Every statement must come from the dossier: no opinion on the cause, no adjudication wording, and nothing that reveals who will adjudicate.

Your edits are saved, unsigned, each time you click outside the box.

## Task 4: Sign the pass and the narrative

If the documents are complete and fit for adjudication:

1. Under **Your decision**, choose **Pass: the documents are complete and fit for adjudication; sign the narrative above with it**.
2. Optionally write a **Note for the audit trail**.
3. Click **Sign the pass and the narrative**.
4. Type your password (`demo`).
5. Click the sign button in the window.

![The signature window](../images/ss-sign-dialog.png)

The case moves to *Ready for adjudication*, and the Data Manager gets a task to assign the adjudicators.

![After signing](../images/ss-after-sign.png)

## Task 5: Send a query to the site

If a document is missing, unreadable or about another patient:

1. Under **Your decision**, choose **Send a query to the site**. When a query is suggested, it is already chosen.
2. Under **Query reasons**, tick each reason, for example *More documents needed*.
3. Check or write the **Message to the site**. It is pre-filled when a query is suggested.
4. Click **Sign the query**. To finish later, click **Save the query as a draft** instead.
5. Type your password (`demo`) and sign.

![A query suggested for a case with missing documents](../images/ss-query.png)

The case goes back to the site with your message. When the site has uploaded and signed again, the quality check is prepared again and you get a new task.

## Task 6: Fill in the safety assessment form (where the study uses one)

In the Cardio Outcomes Study (CARD02) and the Neuro Safety Study (NEURO03), the study's **safety assessment form** (seriousness, expectedness, causality) is part of the quality check. The Demo Study has none.

1. Under **Your decision**, choose **Pass**. The safety assessment form appears below it.
2. Answer each question marked `*`.
3. Sign the pass as in Task 4. The same signature covers the narrative and your safety assessment.

![The safety assessment form at the quality check](../images/ss-safety-assessment.png)

## Task 7: Adjudication needed? (where the study uses it)

Some studies have rules saying which cases need adjudication. When a case does not need it, the tab **Adjudication needed?** appears:

1. Open the tab.
2. Read why the rules say no adjudication is needed.
3. Either confirm that the case closes as reviewed, not adjudicated, or send it to adjudication. Each needs a reason.

None of the demo studies uses this in the test round.

## What you can't do

- Pass a case or approve a narrative without your signature: nothing reaches the adjudicators until you sign.
- See the original, unredacted documents.
- Assign adjudicators, see their answers before the outcome, or sign off an outcome.
- Change the study's configuration, forms or members.

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to the report you want.

![Reports for the Safety Specialist](../images/reports-ss.png)

You can download the **Master Tracker**, **Task Assignment**, **Visit Event Workflow**, **Workflow Summary**, **Submission Details**, the four outcome reports, **Queries** and **Query Details**. Files are named like `DEMO01_Queries_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Never upload real patient data.**
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **The AI answers are recorded answers** for the synthetic documents. Other documents get no AI Suggestion; the checks and the narrative template still work.
- **With AI switched off** (the Neuro Safety Study), there is no AI Suggestion, and the narrative starts from the study's template. You can sign only once its [bracketed] instructions are replaced.
- **The quality check takes time** on a busy laptop: up to a few minutes after the site signs.
