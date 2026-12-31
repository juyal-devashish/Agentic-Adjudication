# Adjudicator guide

For the independent clinicians who review cases and answer the adjudication form. In the test round, sign in as **Adjudicator B** or **Adjudicator C**. **Adjudicator A** is also the committee Chair; the Chair's extra steps are in the [Committee Chair guide](committee-chair.md).

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/adjudicator.md).

## What you can see

- **Menu:** *My tasks*, *My cases*, *Reports* and *Studies*.
- **Cases:** only the cases assigned to you.
- **Case tabs:** *My review*, *Outcome* and *Case record*.
- On *My review*: the AE form as the Data Manager submitted it, the dossier (one PDF with the redacted documents), the narrative signed by the Safety Specialist, and the adjudication form.
- You never see another adjudicator's answers before you sign your own.

## How a case reaches you

- **Adjudicator 1 and Adjudicator 2** review every case independently. The Data Manager chooses them and starts the reviews.
- If their answers disagree, **Adjudicator 3** (a different adjudicator) answers only the disputed questions, without seeing the earlier answers.
- If the disagreement remains, the committee decides (see the [Committee Chair guide](committee-chair.md)).

Which of these you are is shown on your review: *You are Adjudicator 1* (or 2, or 3).

## Task 1: Open your review

1. Sign in (choose your adjudicator, password `demo`, **Sign in**).
2. If you see *Your studies*, click **Work in this study** next to the study.
3. Click **My tasks**.
4. Find *Your independent review* (or *Review the disputed questions as Adjudicator 3*).
5. Click **Open**.

![An adjudicator's tasks](../images/adj-my-tasks.png)

## Task 2: Read the case

The review opens on the *My review* tab.

1. Read the **AE form** at the top. It is read-only.
2. Under **Dossier and narrative**, page through the dossier with the page numbers below it.
3. Read the **Narrative, signed at the Quality Check** on the right. Each statement cites a dossier page, for example *[dossier p. 5]*.

![The review screen](../images/adj-review.png)

## Task 3: Answer the adjudication form

The form is under **Event adjudication**, at the bottom. It shows its version, which stays fixed for this round.

1. Answer **Is the reported event confirmed?** (*Yes*, *No* or *Insufficient data*). If you choose *Yes*, more questions appear.
2. Choose the **Event classification**.
3. Choose the **Seriousness**.
4. Enter the **Onset date**. Two answers agree when they are within one day.
5. Answer **Related to the study drug?**
6. Answer **Related to the study device?**
7. Write your **Rationale**: why you answered as you did, citing the dossier pages. The rationale is not compared with the others.

![The form filled in](../images/adj-review-filled.png)

Questions marked `*` must be answered before you can sign. The line under the buttons says how many are left.

To stop and come back later, click **Save draft**. Your answers are kept, and nobody else sees them.

## Task 4: Sign your review

1. Click **Sign my review**.
2. Read the confirmation: signed answers cannot be changed.
3. Type your password (`demo`).
4. Click **Sign my review** in the window.

![The signature window](../images/adj-sign-dialog.png)

Your review is now signed and read-only.

![A signed review](../images/adj-review-signed.png)

Once both reviews are signed, the tool compares them question by question. If they agree, the outcome is derived. If not, Adjudicator 3 gets a task.

## Task 5: Review the disputed questions (Adjudicator 3)

When you are Adjudicator 3, your task reads *Review the disputed questions as Adjudicator 3*.

1. Open it from **My tasks**.
2. Read the case as in Task 2.
3. Under **Event adjudication**, answer only the questions shown. These are the questions the first two reviews disagreed on; their answers are hidden from you.
4. Click **Sign my review**, type your password and sign.

![Adjudicator 3's review](../images/adj3-review.png)

If your answer matches one of the first two reviews, that answer is final. If it matches neither, the committee decides.

## Task 6: Ask for more data

If the dossier is not enough to answer:

1. At the bottom of *My review*, click **Ask for more data**.
2. Under **What is needed**, write what the site should send.
3. Click **Sign and ask the site for more data**.
4. Type your password (`demo`) and sign.

The reviews pause and the site gets a query. The new documents go through identifier removal and the quality check, then both reviews start again.

## Task 7: See the outcome

1. Click **My cases** and open the case.
2. Click the **Outcome** tab.

The outcome shows each final answer and where it came from: both reviews agreed, Adjudicator 3 matched one review, or the committee decided. It is final once the committee Chair signs it off.

## What you can't do

- See another adjudicator's answers before you sign.
- Change your answers after signing.
- Open cases not assigned to you.
- Sign off an outcome (only the committee Chair can).
- Open the documents tab, the quality check, the AE form for editing, or the study's set-up.

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to **Task Assignment**.

![Reports for an adjudicator](../images/reports-adj.png)

The Task Assignment report lists only your own tasks. Files are named like `DEMO01_Task Assignment_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** The cases you review were built from them; other files may make later stages fail.
- **Never upload real patient data.**
- **Teams and e-mail notifications are not connected in this round**; they come later. Check *My tasks* for your work.
- **Comparing the reviews takes a moment.** After the second review is signed, wait about a minute before Adjudicator 3's task or the outcome appears.
- **The AE form shows every field**, including the investigator's causality. Whether adjudicators should see that field is still to be decided.
