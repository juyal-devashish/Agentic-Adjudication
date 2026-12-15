# Where the 14 Dec requests differ from the requirements

For Nirav Darji, 15 Dec 2026. At the 14 December review you asked for three changes. Each is now in the demo (plan P-65). Where a request departs from the [production requirements](requirements/production-requirements.md), the demo follows your request. The requirement is listed here so the team can decide which one stands. The [IT working model](requirements/it-requirements-working-model.md) does not cover roles, assignment or sign-off, so it does not conflict with any of the three.

## 1. Adjudicators are assigned by hand

**What the requirements say.**
- ASN-01: when a case is ready, the system assigns Adjudicators 1 and 2 by round-robin.
- ASN-02: the CEC Coordinator assigns or reassigns a review, with a reason.
- The roles table gives "Assigns" to the CEC Coordinator.

**What the demo does now.**
- When a case is ready, the Data Manager is notified. They choose two adjudicators and can take a choice off again. They then start the reviews, and only then are the adjudicators told and given the case.
- The Safety Specialist can assign too when a study setting is switched on. It is off for DEMO01.
- The CEC Coordinator still reassigns an open review, with a reason.
- Unchanged and enforced:
  - an adjudicator is never from the case's site (ASN-03);
  - Adjudicators 1, 2 and 3 are different people (ASN-04).

**To decide**
- Should the CEC Coordinator be able to make the first assignment as well, or only the Data Manager?
- Once the reviews have started, the Data Manager can no longer change the assignment; only the CEC Coordinator can move an open review, with a reason. Should the Data Manager also be able to change it until an adjudicator has opened or saved their review?
- If a case carries a flag (for example a possible duplicate), the Data Manager's task for it shows the flag first. "Assign the adjudicators" appears once the flag is dealt with.
- Adjudicator 3 is still chosen by code, as the next adjudicator who has not reviewed the case. Should the Data Manager assign Adjudicator 3 by hand too?
- After more data, and for a re-adjudication, the same adjudicators are reassigned automatically (RDJ-01). Is that still right?
- The demo always asks for two adjudicators. Studies with one reviewer (ADJ-12) are not built.

## 2. Only the committee Chair signs off the outcome

**What the requirements say.**
- ADJ-09: the Chair signs the committee's consensus, and only on cases that go to the committee.
- OUT-01 to OUT-04: on every case, the system derives the outcome from the signed reviews and exports it with no further signature.

**What the demo does now.**
- Every outcome waits for the Chair's signature before it is exported or sent to pharmacovigilance. This includes cases where the two reviews simply agreed.
- Everyone else sees the outcome but cannot sign it.
- The signature is recorded like the other signatures: who signed, when, and the exact outcome file signed.

**Effects to be aware of**
- On a committee case the Chair now signs twice: the consensus, then the outcome.
- The Chair now sees every case once its outcome is ready, including cases they did not review. They see the reviewers' names and the final answers.
- The Chair may also be one of the case's two adjudicators, and then signs off an outcome they helped decide. Nothing prevents this today.
- If the Chair is away, no outcome is exported. There is no deputy.

**To decide**
- Should the Chair sign off every outcome, or only the ones the committee decided?
- Should the Chair be kept off the reviews of cases they will sign off?
- Should there be a deputy?

## 3. Database Programmer

**What the requirements say.** The roles table has a Study Administrator, who handles study configuration and the AI switches. In the app, the Study Administrator only builds the AE forms (plan P-62).

**What the demo does now.**
- There is a Database Programmer role with exactly the Study Administrator's access: building and publishing AE forms, and seeing no cases.
- The access of the two roles is defined in one place, so splitting them later is a single change.

**Not built yet**
- Setting up a study's flow, site users and settings in the app. Today these are configuration files that a developer edits.

*Since P-66 (15 Dec 2026), both roles also build the adjudication form and the safety assessment form; see section 4.*

**To decide**
- How the two roles split.
- Which of these set-up screens are needed for the working model.

## 4. Adjudication and safety assessment forms from the form builder (P-66)

**What the requirements say.**
- ADJ-01: the form version is fixed for each round.
- ADJ-03: while an adjudicator reviews, the system shows the booklet and the signed narrative, with no AI summary and no suggested answers.
- CFG-01: form definitions are part of the study's versioned configuration, changed with a second approver and an effective date.

**What the demo does now.**
- The adjudicators' questions come only from the study's adjudication form, built and published in the form builder by the Database Programmer or the Study Administrator. It is no longer a configuration file. ADJ-01 is unchanged: a round keeps the version it started with.
- Adjudicators also read the case's AE form, read-only, as the Data Manager submitted it before the reviews opened. This goes beyond ADJ-03's "booklet and signed narrative". AI still suggests nothing, and no adjudication answer is pre-filled.
- Publishing is one person with a reason, as for the AE form. CFG-01's second approver and effective date are not built.

**To decide:** the assumptions in [adjudication-forms.md](adjudication-forms.md), section 3, in particular whether some AE form fields (such as the investigator's causality) should be hidden from adjudicators.
