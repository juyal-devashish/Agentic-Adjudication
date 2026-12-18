"""tools/drive_cases.py: which cases it takes, the documents it uploads and its answers.
The end-to-end path itself runs against the live app (docs/demo-runbook.md); these tests
need no server and make no network call."""

from __future__ import annotations

from tools.drive_cases import answers, documents, pick


def test_cases_are_taken_one_study_after_another():
    waiting = {"CARD02": ["CARD02-0002", "CARD02-0003"], "DEMO01": [], "NEURO03": ["NEURO03-0002"]}
    assert pick(waiting, 2) == ["CARD02-0002", "NEURO03-0002"]
    assert pick(waiting, 3) == ["CARD02-0002", "NEURO03-0002", "CARD02-0003"]
    assert pick(waiting, 5) == ["CARD02-0002", "NEURO03-0002", "CARD02-0003"]  # all there is
    assert pick({"DEMO01": []}, 2) == []


def test_the_kits_documents_for_the_same_subject_and_ae_else_two_letters():
    kit = dict(documents("CARD02-101-0005", "AE-006"))
    assert set(kit) == {"angiography_report_rotated.pdf", "clinic_letter.pdf"}
    made = dict(documents("RENAL04-109-0001", "AE-001"))  # no such folder in the kit
    assert set(made) == {"discharge_summary.pdf", "ecg_report.pdf"}
    assert all(b.startswith(b"%PDF") for b in made.values())


def test_both_reviewers_give_the_same_answers_and_skip_hidden_questions():
    fields = [
        {"id": "event", "type": "choice", "options": [{"value": "Y", "label": "Yes"}]},
        {"id": "why", "type": "text", "options": []},
        {"id": "only_if_no", "type": "choice", "show_if": {"event": "N"},
         "options": [{"value": "A", "label": "A"}]},
        {"id": "onset", "type": "date", "options": []},
    ]  # fmt: skip
    a = answers(fields)
    assert a == answers(fields)
    assert a["event"] == "Y" and "only_if_no" not in a and a["onset"] == "2026-12-01"
    assert a["why"]
