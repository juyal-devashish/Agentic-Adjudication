"""The audit trail in words, and what each person may see of it.

One place for the case record: the event wording, who
did it, and the blinding filter. A site sees nothing of Flows 3–4 (ACC-04, P-45); an
adjudicator sees only the Flows 3–4 notifications addressed to them (ACC-02). Shown, not
enforced: roles are simulated in this demo."""

from __future__ import annotations

from typing import Any

# Flows 3–4 e-mails name adjudicators or show the adjudication's progress: a site or another
# adjudicator sees only the ones addressed to it (ACC-04, P-45).
BLINDED = {"adjudication_assigned", "adjudicators_to_assign", "adj3_assigned",
           "consensus_to_sign", "outcome_to_sign", "committee_needed", "more_data_requested",
           "outcome_for_pv", "adjudication_complete", "readjudication_started"}  # fmt: skip

EVENT_WORDS = {
    "case.created": "Case created",
    "edc.related_data_pulled": "Related EDC data pulled",
    "ae_form.submitted": "AE form submitted",
    "notification.queued": "Notification queued",
    "notification.sent": "Notification e-mailed",
    "notification.failed": "Notification e-mail failed",
    "ai.called": "AI asked",
    "ai.gate": "AI answer checked by code",
    "qc.started": "Quality check started",
    "qc.checks_completed": "Quality checks run",
    "qc.passed": "Quality check passed automatically",  # cases from before P-37
    "qc.review_needed": "Quality check ready for the Safety Specialist",
    "qc.signed_pass": "Quality check passed and signed",
    "quality_check.signed": "Quality check passed and narrative signed",
    "query.opened": "Query sent to the site",
    "dossier.built": "Dossier built",
    "narrative.drafted": "Narrative drafted",
    "narrative.draft_edited": "Narrative draft edited (unsigned)",
    "query.drafted": "Site Query drafted (unsigned)",
    "narrative.approved": "Narrative approved by code (AI draft, every statement checked)",
    "narrative.review_needed": "Narrative draft ready for the Safety Specialist",
    "narrative.signed": "Narrative signed",
    "handoff.flow3_ready": "Ready for adjudication",
    "documents.uploaded": "Documents uploaded",
    "upload.rejected": "Uploaded ZIP file refused",
    "deid.started": "Identifier removal started",
    "deid.file_processed": "File processed",
    "deid.completed": "Identifier removal finished",
    "deid.failed": "No file could be processed",
    "redactions.changed": "Site corrected the redactions",
    "redactions.reviewed": "Site reviewed the redactions of a file",
    "document.deleted": "Document removed",
    "submission.signed": "Signed and submitted",
    "handoff.flow2_ready": "Package ready for adjudication",
    "source.changed": "AE changed in the EDC",
    "source.stale_ignored": "Older EDC record ignored",
    "case.flagged": "Case flagged",
    "case.withdrawn": "Case withdrawn",
    # Flows 3 and 4
    "adjudication.adjudicator_added": "Adjudicator chosen for the reviews",
    "adjudication.adjudicator_removed": "Adjudicator taken off before the reviews started",
    "adjudication.assigned": "Reviews assigned",
    "adjudication.reassigned": "Review reassigned",
    "adjudication.draft_saved": "Review draft saved",
    "adjudication.signed": "Review signed",
    "comparison.agreed": "Reviews compared: all fields agree",
    "comparison.disputed": "Reviews compared: disputed fields to Adjudicator 3",
    "comparison.to_committee": "Reviews compared: disputed fields to the committee",
    "adj3.signed": "Adjudicator 3 review signed",
    "adj3.resolved": "Adjudicator 3 resolved the disputed fields",
    "adj3.unresolved": "Open fields to the committee",
    "meeting.recorded": "Committee meeting recorded",
    "consensus.signed": "Committee consensus signed",
    "more_data.requested": "More data requested",
    "committee.resumed": "Back to the committee with the new data",
    "outcome.signed": "Outcome signed off by the committee Chair",
    "outcome.derived": "Outcome derived",
    "export.sent": "Outcome exported to the EDC",
    "export.acknowledged": "EDC acknowledged the outcome; case closed",
    "readjudication.started": "Re-adjudication started",
}

# What a site never sees (ACC-04): who adjudicates and how.
FLOW34_EVENTS = {t for t in EVENT_WORDS if t.split(".")[0] in (
    "adjudication", "comparison", "adj3", "meeting", "consensus", "more_data", "committee",
    "outcome", "export", "readjudication")}  # fmt: skip

# Automatic steps in the audit trail, in words (people are named from users.yaml).
ACTOR_WORDS = {
    "system:intake": "Automatic: case intake",
    "system:deid": "Automatic: identifier removal",
    "system:qc": "Automatic: quality checks",
    "system:narrative": "Automatic: narrative draft",
    "system:dossier": "Automatic: dossier",
    "system:mailer": "Automatic: e-mail",
    "system:slack": "Automatic: Slack",  # history: notices sent before Slack was removed (P-73)
    "system:teams": "Automatic: Teams",
    "system:console": "Automatic: notice log",
    "system:upload-folder": "Automatic: upload folder",
    "system:cec": "Automatic: adjudication workflow",
    "system:outcome": "Automatic: outcome and export",
    "system:edc-mock": "EDC (mock)",
}


# A Delivery Attempt through a Channel other than e-mail (P-54, P-63): (sent, failed)
CHANNEL_WORDS = {
    "slack": ("Notification posted to Slack", "Slack message failed"),  # history (P-73)
    "teams": ("Notification posted to Teams", "Teams message failed"),
    "console": ("Notification written to the notice log", "Notice log entry failed"),
}


def event_words(e: dict[str, Any]) -> str:
    """What an event means; a Delivery Attempt names its Channel, and a failure its reason."""
    words = CHANNEL_WORDS.get(e["data"].get("channel", ""))
    if e["type"] in ("notification.sent", "notification.failed") and words:
        if e["type"] == "notification.sent":
            return words[0]
        return f"{words[1]}: {e['data'].get('error', 'unknown')}"
    return EVENT_WORDS.get(e["type"], e["type"])


def rejected_reason(e: dict[str, Any]) -> str:
    """Why an uploaded ZIP was refused; the upload folder keeps it in the event's data."""
    return e["data"].get("reason", "") if e["type"] == "upload.rejected" else ""


def who(actor: str, names: dict[str, str]) -> str:
    if actor in names:
        return names[actor]
    if actor.startswith("agent:"):
        return "AI agent, checked by code"
    return ACTOR_WORDS.get(actor, "Automatic")


def visible_note(n: dict[str, Any], person: dict[str, Any]) -> bool:
    """Flows 3–4 e-mails to a person: not shown to the site (ACC-04), and to an adjudicator
    only when addressed to them. The site sees no Flows 3–4 e-mail but its own query."""
    to, role = n["to"], person["role"]
    if role == "site":
        return not to.startswith(("user:", "mailbox:")) and (
            n.get("template") not in BLINDED or to == f"site:{person.get('site')}"
        )
    if not to.startswith(("user:", "mailbox:")):
        return True
    return role != "adjudicator" or to == f"user:{person['id']}"


def visible_events(events: list[dict[str, Any]], person: dict[str, Any]) -> list[dict[str, Any]]:
    """The audit trail entries this person may see. A site: none of Flows 3–4, and no
    notification it may not see (P-45). An adjudicator: no notification addressed to
    someone else in the committee (ACC-02). Everyone else: every entry."""
    role = person["role"]
    if role not in ("site", "adjudicator"):
        return events
    hidden = {e["data"].get("id") for e in events if e["type"] == "notification.queued"
              and not visible_note(e["data"], person)}  # fmt: skip

    def note_hidden(e: dict[str, Any]) -> bool:
        return e["type"].startswith("notification.") and e["data"].get("id") in hidden

    if role == "adjudicator":
        return [e for e in events if not note_hidden(e)]
    return [e for e in events if e["type"] not in FLOW34_EVENTS and not note_hidden(e)
            and not str(e["data"].get("to", "")).startswith(("user:", "mailbox:"))]  # fmt: skip
