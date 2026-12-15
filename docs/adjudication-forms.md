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

## 2. What changes

_Filled in as the work lands; see the sections below._
