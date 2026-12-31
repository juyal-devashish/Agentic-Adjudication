# CEC Coordinator guide

For the Clinical Events Committee (CEC) Coordinator, who records the committee's meetings, follows the outcomes and starts a re-adjudication when one is needed. In the test round, sign in as **CEC Coordinator**.

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/cec-coordinator.md).

## What you can see

- **Menu:** *My tasks*, *Cases*, *Reports* and *Studies*.
- **Cases:** every case in the study.
- **Case tabs:** *Assignments*, *AE form*, *Committee* (only when the committee is needed), *Outcome* and *Case record*.
- You see each review's answers on the questions still open once the committee is needed, and the outcome once it is ready.

## When the committee is needed

Two adjudicators review every case. If they disagree, Adjudicator 3 answers the disputed questions. If Adjudicator 3's answer matches neither review, the question goes to the committee. The committee meets outside the tool; you record the meeting and its decisions. The committee Chair then signs the consensus.

## Task 1: Open the committee task

1. Sign in (choose **CEC Coordinator**, password `demo`, **Sign in**).
2. If you see *Your studies*, click **Work in this study** next to the study.
3. Click **My tasks**.
4. Find the committee task for the case, then click **Open**.

![The CEC Coordinator's tasks](../images/cec-my-tasks.png)

The case opens on the **Committee** tab.

## Task 2: Prepare for the meeting

Under **Open questions**, each question still open is listed with the answers of Adjudicator 1, Adjudicator 2 and Adjudicator 3.

1. Click **Show the rationales** to read why each adjudicator answered as they did.
2. Share the case ID and the open questions with the committee for its meeting (outside the tool).

![The open questions](../images/cec-committee.png)

## Task 3: Record the meeting

After the committee has met:

1. Under **Record the meeting**, check the **Meeting date**. It starts as today.
2. Check the **Attendees**. Every committee member is filled in; remove anyone who was not there with the **×** next to their name. Keep at least three, including the Chair.
3. Write the **Summary of the discussion**.
4. For each open question, choose the committee's **Decision**.
5. Click **Record the meeting**.

![The meeting filled in](../images/cec-committee-filled.png)

The meeting is recorded with its date, attendees, summary and decisions, and whether the quorum was met. The committee Chair now gets a task to sign the consensus (see the [Committee Chair guide](committee-chair.md)).

**The committee needs more documents?** Click **Ask the site for more data** at the bottom, write what is needed, click **Sign and send the request**, then type your password and sign. The site gets a query; the new documents go through identifier removal and the quality check before the case comes back.

## Task 4: Follow the outcome

1. Click **Cases** and open the case.
2. Click the **Outcome** tab.

Once the Chair has signed the outcome off, the tool exports it to the EDC and the case is *Closed*. The *Outcome* tab then shows each final answer, who decided it, who signed it, and the export with its acknowledgement.

![A closed case's outcome](../images/cec-outcome-closed.png)

## Task 5: Start a re-adjudication

Use this when a closed case must be adjudicated again, for example after new information.

1. Open the closed case.
2. Click the **Assignments** tab. It shows who reviewed in each round.
3. Under **Re-adjudicate**, write the **Reason**.
4. Click **Sign and start re-adjudication**.
5. Type your password (`demo`) and sign.

![Re-adjudication on the Assignments tab](../images/cec-assignments-closed.png)

Round 2 starts with the same adjudicators, without a new assignment. Nothing from round 1 changes: its outcome is kept as *superseded*, and the new export is marked as a correction. The Chair signs off round 2's outcome as before.

## Task 6: Read a case's history

1. Open the case.
2. Click the **Case record** tab.

Every step is listed with who did it and when: imports, uploads, signatures, assignments, the meeting and the export.

![The case record](../images/case-record.png)

## What you can't do

- Sign the consensus or sign off the outcome (only the committee Chair can).
- Change an adjudicator's answers.
- Assign the adjudicators for a first round (the Data Manager does).
- Upload documents or do the quality check.
- Open the study's configuration, forms or members.

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to the report you want.

![Reports for the CEC Coordinator](../images/reports-cec.png)

You can download the **Master Tracker**, **Task Assignment**, **Visit Event Workflow**, **Workflow Summary**, **Submission Details**, the four outcome reports (latest and overall, for adjudication and re-adjudication), **Queries** and **Query Details**. Files are named like `DEMO01_Latest Adjudication Outcome_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Never upload real patient data.**
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **The committee meets outside the tool.** The tool records the meeting; it does not schedule it.
- **The export to the EDC is simulated.** The acknowledgement comes from an invented EDC.
- **The export takes a moment.** After the Chair signs off, wait a minute before the case shows *Closed*.
