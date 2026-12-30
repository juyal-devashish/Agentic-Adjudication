# Clinical event adjudication: Flows 1 to 4

Getting an adverse event from the trial database to a package an adjudication committee can review (documents collected from the site, identifiers removed, quality-checked and summarised), then adjudicating it and reporting the outcome back to the trial database.

## Delivery

**Proof of Concept**:
What is built so far: Flows 1 to 4 on synthetic data only, roles simulated, not validated. It shows the mechanics and is the base for the production requirements.
_Avoid_: MVP (spec.md uses it for Release 1), prototype, pilot

**Release 1**:
The first production release: validated, real study data, one pilot study, real sign-in for every user.
_Avoid_: MVP, go-live (for the release itself), version 1

**Later Release**:
Any production release after Release 1, e.g. several studies at once and the features Release 1 leaves out.
_Avoid_: phase 2, production (for one release only)

## Studies

**Study**:
One clinical trial whose events are adjudicated, with its own name, protocol number, sponsor, status, settings, forms, members and cases. Every case belongs to exactly one study and is seen only within it.
_Avoid_: project, trial (for the record in the tool), tenant

**Study Member**:
A person who works on a study, in one role there (and, for a site user, one site). The same person can hold a different role in another study, and sees nothing of a study they are not a member of.
_Avoid_: study user, assignment (that is an adjudicator on a case), access grant

**Admin**:
The tool's administrator: adds people to the tool, keeps their profile (name, e-mail), gives each an access level, and sees every study with its status and members. Holds no role in any study: gives no study role, opens no study configuration, builds no forms and sees no case.
_Avoid_: Study Administrator (the earlier name), system admin

**Access Level**:
What a person may do anywhere in the tool, given by the Admin: a **study manager** creates studies and changes their details, a **study editor** works inside a study, a **viewer** only reads and downloads. It caps the study role: a viewer changes nothing, whatever their role.
_Avoid_: permission, privilege

**Database Programmer**:
The study administrator: adds people to a study and gives each their role and site, sets the study up (configuration, forms) and approves another Database Programmer's configuration version. Creates studies when their access level is study manager. Sees no case.
_Avoid_: study admin (for this role, say Database Programmer)

**Report**:
A spreadsheet downloaded from the Reports tab, holding only what the person downloading it may see. Every download is recorded.
_Avoid_: export (that is the outcome sent to the EDC)

## Safety review

**Quality Check**:
The Safety Specialist's review of a submitted case's documents: are they complete, and do they describe the adverse event recorded in the EDC? It is not adjudication; no medical judgement on the event itself is made.
_Avoid_: QC review (as a separate step), adjudication, document check

**Check**:
One deterministic test run by code on a submission, ending passed, failed or not sure (e.g. required documents present, subject ID found).
_Avoid_: rule, validation

**AI Suggestion**:
The AI's findings on a case, prepared for the Quality Check, each with its reasoning and quoted passages. It supports the Safety Specialist's review and never decides.
_Avoid_: AI decision, AI verdict, AI proposal

**Finding**:
One part of the AI Suggestion with its own status (OK, problem, not sure): either which further documents are needed, or whether one EDC field matches the documents.
_Avoid_: result, flag

**Required Document**:
A document type the study's checklist demands for this kind of event. A missing Required Document makes the Suggested Outcome a Site Query; a document the AI says "would help" never does.
_Avoid_: mandatory document, missing document (for a "would help" one)

**Suggested Outcome**:
The pass or query pre-selected for the Safety Specialist, derived from the Checks and Findings. There is none when a Check, or the Finding on the event term or onset date, is not sure.
_Avoid_: proposal, recommendation, decision

**Site Query**:
The Safety Specialist's signed request to the site for more documents or a correction, with reasons and a message. It sends the case back to the site.
_Avoid_: query (unqualified), rejection, fail

**Dossier**:
The single, hashed PDF of a case for adjudicators: cover, EDC summary and the redacted documents. Built before the Quality Check; a passed Quality Check fixes its version.
_Avoid_: package, bundle

**Narrative**:
The short, facts-only summary of the case every adjudicator reads, signed by the Safety Specialist. Only the signed Narrative goes to the next phase.
_Avoid_: case summary, narrative draft (for the signed text)

**Narrative Draft**:
The AI's (or the study template's) starting text for the Narrative, each statement citing a Dossier page. Kept alongside the signed Narrative.
_Avoid_: AI narrative (for the signed text)

**Narrative Edit**:
The difference between the Narrative Draft and the signed Narrative, shown as a comparison of the two.
_Avoid_: revision, correction

**AE Form**:
A study's form holding a case's adverse event data (event term, onset, seriousness, outcome, causality and so on), filled from the EDC where its fields are mapped and completed by the Data Manager. Built by the Database Programmer; each published version is fixed. Not the adjudication form, which the Adjudicators answer.
_Avoid_: CRF, eCRF (the EDC's own forms), case form

**Adjudication Form**:
A study's form holding the questions every Adjudicator answers on a case, each with its rule for when two answers agree. Built by the Database Programmer; a round keeps the version it started with.
_Avoid_: MI form, review form, questionnaire

**Safety Assessment Form**:
A study's form for the safety assessment of an event (seriousness, expectedness, causality). Built like the other forms; who fills it in is not yet decided.
_Avoid_: safety form, SAE form

**Form Library**:
The templates a study's AE Form, Adjudication Form or Safety Assessment Form can start from. Copying a template leaves it unchanged.
_Avoid_: form catalogue, template store

## Adjudication

**Adjudicator**:
An independent clinician who reviews a case and answers the adjudication form. *Adjudicator 1* and *Adjudicator 2* review every case; *Adjudicator 3* is a third, different person who answers only the Disputed Fields.
_Avoid_: reviewer (alone), assessor

**Assignment**:
Giving a case's Round to Adjudicators 1 and 2, never from the case's site. The Data Manager chooses them for a case's first Round and then starts the reviews; until then a choice can be taken off and nobody is told. It starts Flow 3; a reassignment moves one review to another Adjudicator, with a reason.
_Avoid_: reviewer assignment, allocation

**Independent Review**:
One adjudicator's signed answers to the adjudication form, given without seeing anyone else's.
_Avoid_: assessment (alone), vote

**Disputed Field**:
A question on the form where the two Independent Reviews do not agree under that question's comparison rule (for example, dates more than a day apart).
_Avoid_: conflict, discrepancy

**Committee**:
The group of adjudicators that decides the fields Adjudicator 3 could not settle. It meets outside the tool; the CEC Coordinator records the meeting, and its Chair signs the Consensus.
_Avoid_: CEC meeting (for the group itself), panel

**Consensus**:
The committee's recorded decision on each open field, signed by its Chair.
_Avoid_: majority, verdict

**More Data Request**:
An adjudicator's or the committee's request for further documents. It reaches the site as a query; the new documents go through de-identification and the Quality Check before anyone reviews again.
_Avoid_: query (for the request itself), data clarification

**Round**:
One adjudication of a case, from assignment to Outcome. Re-adjudication starts the next Round; a More Data Request does not.
_Avoid_: cycle, iteration

**Outcome**:
The final answer to each compared question, with where it came from: both reviews agreed, Adjudicator 3 matched one of them, or the Consensus. The committee's Chair signs it off before it leaves the tool.
_Avoid_: result, decision (alone), verdict

**Superseded Outcome**:
An earlier Round's Outcome after a re-adjudication. It stays in the record unchanged, linked to the Outcome that replaced it.
_Avoid_: overwritten, cancelled outcome

**Re-adjudication**:
A new Round on a closed case, started by the CEC Coordinator with a reason.
_Avoid_: reopening, re-review

## Notifications

**Notification**:
One notice to one recipient about one case and task, never holding PHI on any Channel. On every Channel it holds no Clinical Content either: case ID, task and link. Every Notification is kept in the outbox for good.
_Avoid_: alert, message (for the notice itself)

**Channel**:
A route that delivers Notifications to people: e-mail or Teams. The outbox is the record, not a Channel.
_Avoid_: transport, provider

**Delivery Attempt**:
One try at delivering one Notification through one Channel, recorded as sent or failed with the reason.
_Avoid_: send (as a noun), retry (for the first try)

**Clinical Content**:
Anything about the patient's event or care: the AE term and its dates, seriousness, outcome and relatedness, medical history, medication, labs, document pages, query text, the Narrative, AI-written text about the case, and adjudication answers. The Agent may say it in Teams when it holds no PHI; PHI is the line there, not Clinical Content. It never goes into e-mail (ADR 0005). Case IDs, site names, workflow status, task wording, people's names and counts are not Clinical Content.
_Avoid_: PHI (for this broader idea), medical data, sensitive data

**PHI**:
Anything in a case's documents that identifies the subject: names, dates of birth, record and phone numbers, addresses and the like. Removed from every document before the site signs, and never sent to Teams. Narrower than Clinical Content; the subject ID, a study code, is not PHI.
_Avoid_: personal data (alone), identifiers (for the category), Clinical Content

**Task**:
One step waiting for one person on one case, such as signing a submission, a Quality Check or a review. Shown in Teams and in the app by case ID and in words, never with PHI.
_Avoid_: to-do, job, ticket

**Acting As**:
In the demo, one person (a Teams chat, or the app's sidebar) taking the part of one demo user. Simulated, not enforced.
_Avoid_: impersonation, login

**Agent**:
The one Claude assistant in Teams that each person talks to. It acts as that person, sees only what that person sees in the app, and does only steps that need no signature. Not the AI functions that prepare the Quality Check.
_Avoid_: bot, assistant, the Assistant (the retired in-app chat), chatbot

**Conversation**:
One thread between a person and the Agent in a Teams chat or channel; it is about the case the person names, and stays about it.
_Avoid_: chat session, session, thread (for the idea)
