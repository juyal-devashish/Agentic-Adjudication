"""Agent functions: name, versioned prompt file, output model and its JSON schema.

Each function's prompt is `prompts/<name>_v<version>.md`; changing a prompt means a new
version file, so recorded calls and replays stay tied to the prompt that produced them.
Output models carry no numeric constraints: structured outputs do not need them, and
the gates check ranges in code.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from adjud.ai.config import SLACK_AGENT_NAME, TEAMS_AGENT_NAME

PROMPTS = Path(__file__).parent / "prompts"


class Citation(BaseModel):
    """A short verbatim quote from one page of a redacted document."""

    model_config = ConfigDict(extra="forbid")
    file: str
    page: int
    quote: str


class DocumentTypeOutput(BaseModel):
    """AI-2: what kind of document this is."""

    model_config = ConfigDict(extra="forbid")
    document_type: str
    confidence: float
    evidence: Citation


class EventMatchOutput(BaseModel):
    """Do the case's documents describe this adverse event? (plan step 15)"""

    model_config = ConfigDict(extra="forbid")
    verdict: str  # matches | different_event | unclear (checked by the gate)
    confidence: float
    evidence: list[Citation]
    reason: str


class FieldFinding(BaseModel):
    """Does one EDC field agree with the documents? (P-39)"""

    model_config = ConfigDict(extra="forbid")
    field: str  # ae_term | onset_date | end_date | outcome | serious (checked in code)
    document_value: str
    status: str  # match | mismatch | not_found (checked in code)
    confidence: float
    reason: str
    evidence: list[Citation]


class HelpfulDocument(BaseModel):
    """A document the checklist does not require but that would help the review."""

    model_config = ConfigDict(extra="forbid")
    document_type: str
    reason: str


class QcSuggestionOutput(BaseModel):
    """The AI Suggestion for the Quality Check (P-39): findings, never a decision."""

    model_config = ConfigDict(extra="forbid")
    fields: list[FieldFinding]
    would_help: list[HelpfulDocument]
    summary: str


class Statement(BaseModel):
    """One sentence of the narrative and the dossier page it comes from."""

    model_config = ConfigDict(extra="forbid")
    text: str
    page: int
    quote: str


class NarrativeOutput(BaseModel):
    """AI-4: a facts-only narrative, every statement cited (plan step 17)."""

    model_config = ConfigDict(extra="forbid")
    statements: list[Statement]


class PhiItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    category: str


class PhiOutput(BaseModel):
    """AI-1: identifiers seen on an unredacted page image (synthetic data only)."""

    model_config = ConfigDict(extra="forbid")
    identifiers: list[PhiItem]


@dataclass(frozen=True)
class AgentFunction:
    """`output_model` None: the answer is plain text, not JSON (the Slack Agent, P-58)."""

    name: str
    prompt_version: int
    output_model: type[BaseModel] | None = None

    @property
    def prompt_id(self) -> str:
        return f"{self.name}_v{self.prompt_version}"

    def system_prompt(self) -> str:
        return (PROMPTS / f"{self.prompt_id}.md").read_text(encoding="utf-8")

    def output_schema(self) -> dict[str, Any]:
        if self.output_model is None:
            raise ValueError(f"{self.name} answers in text and has no output schema")
        return inline_schema(self.output_model.model_json_schema())


def inline_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve `$defs` references and drop `title` keys: a plain, self-contained schema."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


DOCUMENT_TYPE = AgentFunction("document_type", 1, DocumentTypeOutput)
EVENT_MATCH = AgentFunction("event_match", 1, EventMatchOutput)
NARRATIVE = AgentFunction("narrative", 1, NarrativeOutput)
PHI_DETECTION = AgentFunction("phi_detection", 1, PhiOutput)
QC_SUGGESTION = AgentFunction("qc_suggestion", 1, QcSuggestionOutput)
# The Agent in Slack (P-58): a conversation, answered in text; Gateway.converse runs it
SLACK_AGENT = AgentFunction(SLACK_AGENT_NAME, 1)
TEAMS_AGENT = AgentFunction(TEAMS_AGENT_NAME, 1)  # P-71: its own prompt, Teams formatting
FUNCTIONS = {
    f.name: f for f in (DOCUMENT_TYPE, EVENT_MATCH, NARRATIVE, PHI_DETECTION, QC_SUGGESTION)
}
EVENT_VERDICTS = ("matches", "different_event", "unclear")
FIELD_STATUSES = ("match", "mismatch", "not_found")
