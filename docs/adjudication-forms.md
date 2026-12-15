# Adjudication and safety assessment forms (plan P-66)

Nirav Darji (14 Dec 2026) asked whether the adjudicators' questions are written by AI or hard-coded. He wants the Database Programmer to build each study's **adjudication form** and **safety assessment form** in the form builder, as the AE form is built. The adjudicators should then see the case's AE form read-only and fill in the study's adjudication form. The form contents are not final, so a synthetic template stands in until he sends the real ones.

## 1. Where the questions came from before this change

The questions were **not written by AI, and not made per case**. They came from one committed configuration file:

| What | Where |
|---|---|
| The questions: event confirmed, MI type 1–5 (shown only if confirmed), event date (±1 day), related to the study drug, rationale (free text, not compared) | `data/config/DEMO01/forms/mi_v1.yaml` (plan P-43) |
| The study names that file | `data/config/DEMO01/study.yaml:77` (`adjudication: form: mi_v1`) |
| Code that reads it | `Form.load` in `adjud/forms.py:79`, called by `Flow3.form()` at `adjud/flow3.py:226` and, when a round starts, by `Flow3._open` at `adjud/flow3.py:343` |
| A copy stored in the case when a round starts, so the version is fixed for the round (ADJ-01) | `adjudication/round<n>/form_MI_v1.json`, referenced by path and SHA-256 from the `adjudication.assigned` event (`adjud/flow3.py:344-349`) |
| How the screen gets the questions | `GET /api/cases/{id}/review` (`adjud/api/routes_flow34.py:127`) sends the round's copy, field by field (`_field_json`, line 80). `web/src/screens/Review.tsx` draws each field as radio buttons, a date or a text box |
| Field names written into code as well | `tools/make_flow3_fixtures.py:35` (the demo's answer sets), `study.yaml:83` (`related_to_study_drug`, which triggers the pharmacovigilance notice), and `rationale` in the committee view (`adjud/api/routes_flow34.py:358`, `ui/views/committee.py:70`) |

No module under `adjud/ai/` and no prompt in `adjud/ai/prompts/` names the form or its fields. The model never sees the form, and the gateway has no Flow 3 function.

**What the specs allow AI to do in Flow 3: nothing.**
- The IT requirements (working model, §3) say "No AI runs in Flows 3 and 4".
- The production requirements leave "AI in Flows 3 and 4" out of scope (§1), and ADJ-03 requires "no AI summary and no suggested answers" while an adjudicator reviews.
- Plan P-49 says the same.

AI's part ends in Flow 2, where it drafts the narrative and the AI Suggestion behind the code gates, and the Safety Specialist signs. The narrative the adjudicators read is that signed text. This change does not alter any of that. A field of an adjudication form also can't be pre-filled from case data: that would be a suggested answer.

## 2. What changes (plan P-66)

**One source for the questions.**
- The adjudicators' questions now come only from the study's published **adjudication form**, built in the form builder.
- `data/config/DEMO01/forms/mi_v1.yaml`, `Form.load` and the `adjudication.form` setting are gone.
- When a round starts, Flow 3 copies the form version published most recently into the case, as before (ADJ-01). A study with no published adjudication form can't start reviews. The Data Manager is told that the Database Programmer must publish one first.

**Typed forms.**
- Every form in the builder has a **kind**: AE form, adjudication form or safety assessment form. The kind is chosen when the form is created and can't change.
- The study uses one form of each kind: the one of that kind published most recently. Publishing an adjudication form never changes the AE form, and the other way round.
- Only the Study Administrator and the Database Programmer can build and publish forms (`build_forms`, `adjud/roles.py`). Every create, save and publish is in the study's hash-chained form log.

**What an adjudication form adds.**
Each field also says how two adjudicators' answers are compared:
- *the same*, the default for a choice or a date;
- *dates within n days*;
- *not compared*, the default for text such as a rationale.

A field can be **shown only when** an earlier choice has a given answer. Publishing refuses an adjudication form that code couldn't compare, or that would suggest answers:
- types other than one choice, a date or text;
- a field filled from the case's data;
- checks beyond Required;
- a condition that doesn't point to an earlier choice;
- no compared field at all;
- no field for the answer that tells pharmacovigilance (`adjudication.related` in `study.yaml`, today `related_to_study_drug` = `related`).

**The adjudicator's screen**, in this order:
- the case header with the case ID;
- **the case's AE form, read-only**, as the Data Manager last submitted it before the reviews opened. It is pinned in the round, so both reviewers read the same values even if it is corrected later. Labels and values only: no submitter, no "from the EDC" markers;
- the de-identified documents: the dossier locked at the Quality Check (the redacted files plus the EDC summary), and the signed narrative;
- the study's adjudication form for this round, with each field's help text.

**Responses and audit.**
- Drafts stay private to their author.
- A signed review stores the answers by path and SHA-256. Its event names the adjudicator, the round and the form's ID and version. The signature covers the answers, the round's copy of the form and the Flow 3 package.
- Blinding is unchanged: while the reviews are open, no adjudicator's answers reach another adjudicator in any response. Adjudicator 3 gets only the disputed questions.

**Outcome.**
- Comparison, Adjudicator 3, the committee, the Chair's sign-off (P-65), the outcome, the export and the pharmacovigilance notice all run on the round's form, as before.
- The committee's "rationales" are now the form's uncompared fields, not a field that had to be called `rationale`.

**Library and demo.**
- The library now holds three synthetic adjudication and safety templates next to the AE ones:
  - *Event adjudication* (`adjudication_generic`): event confirmed, classification, seriousness, onset date (±1 day), related to the study drug, related to the device, rationale;
  - *Myocardial infarction adjudication* (`mi_adjudication`): the old MI form, moved here;
  - *Safety assessment* (`safety_assessment_generic`).
- Every demo reset publishes the generic adjudication and safety assessment templates as version 1. The log records them as `system:demo_reset`. The Database Programmer can change either form and publish version 2; reviews that have already started keep their version.
- The demo's prepared answer sets (`tools/make_flow3_fixtures.py`) answer the generic form.
- The safety assessment form can be built, published and seeded. No screen fills it in yet: who fills it, and when, is an open question below.

**Swapping in the real forms.**
When Nirav sends the real contents, either:
- the Database Programmer edits the study's forms in the builder and publishes; or
- we replace the two library templates and the reset's `SEED_FORMS`.

No code names the fields. The only field named outside the form is the pharmacovigilance trigger in `study.yaml`, and publishing checks that it exists.

## 3. Assumptions to confirm with Nirav when he sends the real forms

1. **Two forms or one.** "Fill in the adjudication / safety assessment form": we read this as two forms. Adjudicators fill in the adjudication form, and the safety assessment form is a separate study form. Is that right, or are they the same form under two names?
2. **Who fills in the safety assessment form, and when.** The Safety Specialist at the Quality Check (Flow 2)? The adjudicators, as a second form? The committee? Does code compare it like the adjudication form, and does it feed the outcome or the export?
3. **One adjudication form per study**, as built, or one per event type (MI, stroke, device), picked by the case's event term?
4. **The fields.** The template's fields are placeholders: event confirmed (yes / no / insufficient data); a classification (CV death, MI, stroke, heart failure, other); seriousness; onset date; relatedness to the study drug and to the device; rationale. What are the real questions, their choices and help text?
5. **"Onset date agreed".** We read this as "the adjudicator's onset date, agreeing with the other reviewer's within one day". Or is it "do you agree with the reported onset date: yes / no"?
6. **How answers are compared.** Exact match for choices, ±1 day for dates, and free text not compared. Is ±1 day right? Should any choice count as agreeing with a neighbouring one (for example two MI types)?
7. **Conditional questions.** The template hides classification, seriousness and onset date unless the event is confirmed. Are those the real conditions?
8. **The pharmacovigilance trigger.** It stays "related to the study drug = related". Should "related to the device" or "unable to assess" also notify pharmacovigilance?
9. **The AE form shown to adjudicators** reverses the earlier assumption (form-builder.md A6). Its fields may include the investigator's causality (the generic AE template has one), which can bias a blinded review. They may also include the site's name, if a field is filled from it. Should some AE fields be hidden from adjudicators? Who decides which: the Database Programmer, field by field?
10. **Which AE form values.** Adjudicators read the AE form as last submitted before the reviews opened, pinned in the round. If the Data Manager corrects it during the reviews, should the reviews pause or restart, as more data does? Today they continue on the pinned version.
11. **A case with no submitted AE form.** The reviews can start without one, and the adjudicator sees "not submitted". Should starting the reviews require it?
12. **Who publishes.** The Database Programmer and the Study Administrator both can, each alone, with a reason. CFG-01 asks for a second approver and an effective date. Is one person enough for a form that changes what adjudicators are asked?
13. **Variable names.** The adjudication form's variable names become the outcome export's field names. Should they follow a convention, such as the EDC's own names or SDTM?
