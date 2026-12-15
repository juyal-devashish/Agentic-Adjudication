"""What one person is told about one Notification: the text every Channel delivers.

The app writes the text; e-mail (SMTP, Microsoft Graph, a Power Automate flow), Teams and
the console only deliver it, so the content rules live here once:

- no clinical content and no PHI: the study, the case ID, the task and a link only
  (plan P-29, P-50; the Slack DM may say more, ADR 0005, and builds its own text);
- the link opens that person's own page for the case, which needs a sign-in;
- a link to a page that shows the Narrative goes only to a Safety Specialist
  (IT requirements, working model §2). Anyone else gets the app's address instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

# Pages that show the Narrative before adjudication: the Quality Check, where the Safety
# Specialist edits and signs it (P-39). Their links go to the Safety Specialist only.
NARRATIVE_PAGES = frozenset({"qc"})
NARRATIVE_ROLE = "safety_specialist"
# Notices that may also say where documents can be dropped as one ZIP file (P-30)
ZIP_HINT = ("documents_requested", "query_opened", "upload_rejected")
NO_CLINICAL = "This message contains no patient or clinical information."
SYNTHETIC = "Demonstration with synthetic data only."


@dataclass(frozen=True)
class Message:
    """One person's notice: plain parts, so each Channel lays them out its own way."""

    subject: str  # e.g. "[DEMO01] Documents requested for an adjudication case: case X"
    greeting: str  # "Dear Site user 101,"
    summary: str  # "Case DEMO01-0001: documents requested for an adjudication case."
    link: str  # absolute; the app's address when the notice has no link of its own
    link_label: str  # "Open the case" or "Open the app"
    hint: str | None  # the ZIP upload hint, when it applies
    signature: str  # "Tech Observer Clinical Adjudication"

    def text(self) -> str:
        """The plain-text letter: e-mail body, console line, Power Automate body."""
        lines = [
            self.greeting,
            "",
            self.summary,
            "",
            f"{self.link_label}: {self.link}",
            *([self.hint] if self.hint else []),
            "",
            NO_CLINICAL,
            "",
            "Kind regards,",
            self.signature,
            "",
            SYNTHETIC,
        ]
        return "\n".join(lines)


def page_of(link: str | None) -> str:
    """The app page a notice link opens: "/qc?role=…" -> "qc"."""
    return urlparse(link or "").path.strip("/").split("/")[0]


def link_for(note: dict[str, Any], person: dict[str, Any], base_url: str) -> str:
    """The absolute link this person gets: the notice's own link, unless it opens a page
    with the Narrative and the person is not a Safety Specialist; then the app's address."""
    base = base_url.rstrip("/")
    own = note.get("link")
    if not own:
        return base
    if page_of(own) in NARRATIVE_PAGES and person.get("role") != NARRATIVE_ROLE:
        return base
    return f"{base}{own}"


def organisation(config_dir: Path, study: str) -> str:
    """Who signs the notices: `organisation` in the study's study.yaml, if set."""
    path = config_dir / study / "study.yaml"
    if not (study and path.exists()):
        return ""
    return str((yaml.safe_load(path.read_text()) or {}).get("organisation", ""))


def compose(
    note: dict[str, Any], person: dict[str, Any], base_url: str, organisation: str = ""
) -> Message:
    """What `person` is told about `note`. Only the study, case ID, task and link."""
    case = note.get("case_id")
    subject = note["subject"]
    return Message(
        subject=f"[{note['study']}] {subject}" + (f": case {case}" if case else ""),
        greeting=f"Dear {person.get('name') or person['id']},",
        summary=f"Case {case}: {subject[:1].lower()}{subject[1:]}." if case else f"{subject}.",
        link=link_for(note, person, base_url),
        link_label="Open the case" if case else "Open the app",
        hint="You can also put all documents for this case in one ZIP file in its upload folder."
        if note["template"] in ZIP_HINT
        else None,
        signature=f"{organisation} Clinical Adjudication".strip(),
    )
