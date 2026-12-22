"""Flow 2 in the web app: the Safety Specialist's Quality check (P-37, P-39), the one
review stop. The checks, the AI Suggestion, the dossier and the narrative draft are ready
before the Safety Specialist looks; one signature passes the QC with the narrative as
edited, or sends a Site Query (ADR 0001). Each route calls adjud.flow2. Only the dossier
and redacted files from the Flow 2 manifest are served; nothing from documents/original/."""

from __future__ import annotations

import io
from typing import Annotated, Any

import pymupdf
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from openpyxl import load_workbook
from pydantic import BaseModel

from adjud import wording
from adjud.api.access import CaseId, SessionPerson, Svc, role
from adjud.api.routes_forms import form_json
from adjud.dossier import latest_dossier
from adjud.flow2 import QC_QUERY_CODES, QUERY_CODES, REVIEW_MEANING, qc_drafts
from adjud.handoff import latest_manifest_ref
from adjud.workflow import State

router = APIRouter(prefix="/api")

# The qc tab is the Safety Specialist's only (routes_core.tabs_for); so are its reads.
SafetySpecialist = Annotated[SessionPerson, Depends(role("safety_specialist"))]

FIELD_RESULT = {
    "match": ("Matches", "good"),
    "mismatch": ("Doesn't match", "bad"),
    "not_found": ("Not in the documents", "none"),
    "not_sure": ("Not sure", "wait"),
}
DOC_RESULT = {"ok": ("Complete", "good"), "problem": ("Missing", "bad"),
              "not_sure": ("Not sure", "wait")}  # fmt: skip
PROPOSAL = {
    "pass": ("pass the quality check", "good"),
    "query": ("send a query to the site", "bad"),
    "unclear": ("none, something is not sure", "wait"),
}
RULES = ("Every statement must come from the dossier. No opinion on cause, no adjudication "
         "wording, nothing that reveals allocation.")  # fmt: skip


def when(at: str) -> str:
    return f"{wording.date_words(at)} {at[11:16]} UTC"


def _suggestion(sg: dict[str, Any]) -> dict[str, Any]:
    """The AI Suggestion (P-39) in words: the AI's findings and reasons, never a decision."""
    out: dict[str, Any] = {"ok": sg.get("status") == "ok", "label": sg.get("label") or "AI",
                           "note": sg.get("note") or "AI is off",
                           "summary": sg.get("summary") or ""}  # fmt: skip
    docs = sg.get("documents")
    if docs:
        word, ink = DOC_RESULT[docs["status"]]
        out["documents"] = {"word": word, "ink": ink, "required": docs["required"],
                            "detail": docs.get("detail") or "",
                            "would_help": [{"label": d["label"], "reason": d["reason"]}
                                           for d in docs.get("would_help") or []]}  # fmt: skip
    out["fields"] = [
        {"label": f["label"], "edc": f["edc_value"] or "(empty)",
         "documents": f["document_value"] or "", "word": FIELD_RESULT[f["status"]][0],
         "ink": FIELD_RESULT[f["status"]][1], "reason": f["reason"],
         "evidence": [{"file": c["file"], "page": c["page"], "quote": c["quote"]}
                      for c in f["evidence"]],
         "problems": f["problems"]}
        for f in sg.get("fields") or []
    ]  # fmt: skip
    return out


def _proposals(latest: dict[str, Any]) -> list[dict[str, str]]:
    """Rounds from before P-39: the agents' answers to what code could not tell."""
    return [
        {"Question": f"{a['task']} of {a['about']}", "Source": a["label"],
         "Answer": a["answer"] or a["note"],
         "Accepted": "Yes" if a["gate"] and a["gate"]["passed"]
         else "No: " + "; ".join((a["gate"] or {}).get("reasons", [a["note"]]))}
        for a in latest.get("ai", []) if a["status"] != "unavailable"
    ]  # fmt: skip


def _draft_note(nar: dict[str, Any]) -> str:
    if nar["source"] == "template":
        why = f" ({'; '.join(nar['reasons'])})" if nar.get("reasons") else ""
        return f"Drafted from the study template{why}. Complete it from the dossier."
    label = nar.get("label") or ("Simulated AI" if nar.get("simulated") else "AI")
    if nar.get("reasons"):
        return f"Drafted by {label}. Code found problems: {'; '.join(nar['reasons'])}."
    return (f"Drafted by {label}. Every quote was found on the dossier page it cites. Check "
            "the facts against the dossier and edit if needed.")  # fmt: skip


CHAT_WORDS = {"teams": " from Teams", "slack": " from Slack"}  # where a draft came from


def _start_note(nar: dict[str, Any], drafts: Any, rnd: int) -> str:
    """Where the narrative starts from: this round's draft, or what carries over (P-58
    drafts from the Agent's chat, P-59 edits in the app and the earlier AI draft)."""
    at = drafts.narrative_at
    when_ = when(at) if at else ""
    if drafts.narrative_via == "earlier_ai":
        return ("This round's AI draft could not be written for the new documents, so the "
                f"narrative starts from the AI draft of round {drafts.narrative_round}, before "
                "the query to the site. Its dossier page references are to that round's "
                "dossier: check them, and add what the new documents show.")  # fmt: skip
    if drafts.narrative is not None:
        # "slack", and no `via` (before P-59): history, drafts from before Slack was removed
        where = CHAT_WORDS.get(drafts.narrative_via or "slack", "")
        if (drafts.narrative_round or 0) < rnd:
            return (f"The narrative starts from your unsigned draft{where} of round "
                    f"{drafts.narrative_round}, before the query to the site, {when_}. Its "
                    "dossier page references are to that round's dossier: check them, and "
                    "add what the new documents show.")  # fmt: skip
        return f"The narrative starts from your unsigned draft{where}, {when_}."
    return _draft_note(nar)


def _review(svc: Svc, cid: str, latest: dict[str, Any]) -> dict[str, Any]:
    """The one stop (P-39): the narrative to edit and the decision, pre-filled from the
    unsigned drafts; the latest of them chooses the decision."""
    nar = latest["narrative"]
    draft = svc.store.get_file(cid, nar["draft"]["path"]).decode()
    drafts = qc_drafts(svc.store, cid)
    blocked = latest.get("failed_by_code") or []
    suggested_query = latest.get("proposal") == "query"
    if suggested_query or blocked or drafts.latest == "query":
        preselect = "query"
    else:
        preselect = "pass" if latest.get("proposal") == "pass" else None
    suggested_text = (" ".join(f"{r.rstrip('.')}." for r in latest.get("reasons", []))
                      if suggested_query else "")  # fmt: skip
    return {
        "round": latest["round"],
        "narrative": drafts.narrative or draft,
        "start_note": _start_note(nar, drafts, latest["round"]),
        "rules": RULES,
        "options": ["query"] if blocked else ["pass", "query"],
        "blocked": bool(blocked),
        "suggested_query": suggested_query,
        "preselect": preselect,
        "query_codes": drafts.query_codes or latest.get("query_codes") or [],
        "query_text": drafts.query_text or suggested_text,
        "query_draft_at": when(drafts.query_at) if drafts.query_at else None,
        "codes": [{"value": c, "label": QUERY_CODES[c]} for c in QC_QUERY_CODES],
        "meaning": REVIEW_MEANING,
    }


def _narrative(svc: Svc, cid: str, state: State, events: list[dict[str, Any]]) -> dict:
    """The narrative outside the review stop: signed and frozen, a pre-P-39 draft waiting
    for its own signature, or kept over an open query (P-59)."""
    store = svc.store
    signed = [
        e
        for e in events
        if e["type"] in ("narrative.signed", "narrative.approved", "quality_check.signed")
    ]
    drafts = [e for e in events if e["type"] == "narrative.drafted"]  # fmt: skip
    if signed:
        e = signed[-1]
        if e.get("signature"):
            by = e["signature"]["signer"]
            if e["data"].get("source") == "ai":
                by += ", from an AI draft"
        else:
            label = "Simulated AI" if e["data"].get("simulated") else "AI"
            by = (f"code, without a person: {label} wrote it and every statement was found "
                  "on the dossier page it cites")  # fmt: skip
        if e["type"] == "quality_check.signed":
            note = f"Quality check passed and narrative signed by {by}, {when(e['at'])}."
            note += f" Note: {e['reason']}" if e.get("reason") else ""
        else:
            note = f"Approved by {by}, {when(e['at'])}."
        return {"kind": "signed", "note": note, "edited": bool(e["data"].get("edited")),
                "text": store.get_file(cid, e["data"]["narrative"]["path"]).decode()}  # fmt: skip
    if state == State.NARRATIVE_REVIEW and drafts:
        d = drafts[-1]["data"]
        reasons = next((x["data"]["reasons"] for x in reversed(events)
                        if x["type"] == "narrative.review_needed"), [])  # fmt: skip
        if d["source"] == "template":
            why = f" ({'; '.join(reasons)})" if reasons else ""
            note = f"Drafted from the study template{why}. Complete it from the dossier."
        else:
            label = "Simulated AI" if d.get("simulated") else "AI"
            note = (f"Drafted by {label}. Code found problems: {'; '.join(reasons)}."
                    if reasons else f"Drafted by {label}. Every quote was found on the dossier "
                    "page it cites. Check the facts against the dossier, edit if needed, and "
                    "sign.")  # fmt: skip
        return {"kind": "review", "note": note, "rules": RULES,
                "text": store.get_file(cid, d["draft"]["path"]).decode()}  # fmt: skip
    if state == State.QUERY_OPEN and drafts:
        kept = (qc_drafts(store, cid).narrative
                or store.get_file(cid, drafts[-1]["data"]["draft"]["path"]).decode())  # fmt: skip
        return {"kind": "kept", "text": kept}
    return {"kind": "none"}


def _by_whom(e: dict[str, Any]) -> str:
    if e["actor"] == "system:cec":
        return "the adjudication (a signed request for more data)"
    if e["actor"].startswith("system:"):
        return "the automatic check"
    if e["actor"].startswith("agent:"):
        return "the AI agent, after code checked its answer"
    return e["signature"]["signer"] if e.get("signature") else e["actor"]


def _submitted(svc: Svc, cid: str) -> list[dict[str, Any]]:
    """The redacted files of the latest Flow 2 manifest: what the site signed."""
    ref = latest_manifest_ref(svc.store, cid)
    return svc.store.get_json(cid, ref["path"])["documents"] if ref else []


@router.get("/cases/{case_id}/qc")
def quality_check(cid: CaseId, _me: SafetySpecialist, svc: Svc) -> dict[str, Any]:
    store = svc.store
    state = store.state(cid).state
    events = store.events(cid)
    rounds = [e for e in events if e["type"] == "qc.checks_completed"]
    out: dict[str, Any] = {"round": None, "review": None}
    latest: dict[str, Any] = {}
    if rounds:
        latest = store.get_json(cid, rounds[-1]["data"]["results"]["path"])
        checks = [{"label": c["label"],
                   "result": {"passed": "Passed", "failed": "Failed"}.get(
                       c.get("status", ""), "Passed" if c["passed"] else "Not sure"),
                   "details": c.get("detail", "")} for c in latest["checks"]]  # fmt: skip
        sg = latest.get("suggestion")
        proposal = latest.get("proposal")
        out.update({
            "round": {"number": latest["round"], "at": when(rounds[-1]["at"])},
            "checks": checks,
            "suggestion": _suggestion(sg) if sg is not None else None,
            "proposals": [] if sg is not None else _proposals(latest),
            "proposal": {"words": PROPOSAL[proposal][0], "ink": PROPOSAL[proposal][1]}
            if proposal else None,
            "reasons": latest.get("reasons") or [],
            "passed": [{"signer": e["signature"]["signer"], "at": when(e["at"]),
                        "note": e.get("reason") or ""}
                       for e in events
                       if e["type"] == "qc.signed_pass" and e["at"] >= rounds[-1]["at"]],
        })  # fmt: skip
    out["documents"] = [
        {"index": i, "name": d["source_name"], "sheet": d["path"].endswith(".xlsx"),
         "pages": d.get("pages") or 0}
        for i, d in enumerate(_submitted(svc, cid))
    ]  # fmt: skip
    queries = []
    for e in (e for e in events if e["type"] == "query.opened"):
        answered = next((x for x in events if x["type"] == "submission.signed"
                         and x["seq"] > e["seq"]), None)  # fmt: skip
        queries.append({"at": when(e["at"]), "by": _by_whom(e),
                        "reasons": ", ".join(QUERY_CODES[c].lower() for c in e["data"]["codes"]),
                        "text": e["data"]["text"],
                        "answered": when(answered["at"]) if answered else None})  # fmt: skip
    out["queries"] = queries
    dossier = latest_dossier(store, cid)
    if dossier:
        with pymupdf.open(stream=store.get_file(cid, dossier["dossier"]["path"]),
                          filetype="pdf") as doc:  # fmt: skip
            pages = doc.page_count
        out["dossier"] = {
            "version": dossier["version"],
            "contents": "; ".join(f"{d['name']} from page {d['first_page']}"
                                  for d in dossier["page_map"]),
            "pages": pages,
            "sha256": dossier["dossier"]["sha256"].removeprefix("sha256:"),
        }  # fmt: skip
    else:
        out["dossier"] = None
    if state == State.QC_REVIEW and latest.get("narrative"):
        out["review"] = _review(svc, cid, latest)
        out["narrative"] = None
    else:
        out["narrative"] = _narrative(svc, cid, state, events)
    form = svc.flow2.assessment_form(cid) if state == State.QC_REVIEW else None
    out["assessment"] = (
        None
        if form is None
        else {  # P-70: filled under the QC signature
            "form_id": form[0]["form_id"],
            "version": form[0]["version"],
            "form": form_json(form[1]),
        }
    )
    signed = next((e for e in reversed(events) if e["type"] == "quality_check.signed"
                   and e["data"].get("assessment")), None)  # fmt: skip
    out["assessed"] = (
        None
        if signed is None
        else {
            "at": when(signed["at"]),
            "by": _by_whom(signed),
            "answers": store.get_json(cid, signed["data"]["assessment"]["path"])["answers"],
        }
    )
    return out


def _png(content: bytes, n: int, what: str) -> Response:
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        if not 1 <= n <= doc.page_count:
            raise HTTPException(404, f"{what} has {doc.page_count} pages.")
        png = doc[n - 1].get_pixmap(dpi=110).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/cases/{case_id}/qc/dossier/page/{n}")
def dossier_page(cid: CaseId, n: int, _me: SafetySpecialist, svc: Svc) -> Response:
    """One page of the latest dossier: built from the redacted files and the EDC summary."""
    dossier = latest_dossier(svc.store, cid)
    if dossier is None:
        raise HTTPException(404, "The dossier is not built yet.")
    return _png(svc.store.get_file(cid, dossier["dossier"]["path"]), n, "The dossier")


def _document(svc: Svc, cid: str, index: int) -> dict[str, Any]:
    docs = _submitted(svc, cid)
    if not 0 <= index < len(docs):
        raise HTTPException(404, "No such document in the submission.")
    return docs[index]


@router.get("/cases/{case_id}/qc/documents/{index}/page/{n}")
def document_page(cid: CaseId, index: int, n: int, _me: SafetySpecialist, svc: Svc) -> Response:
    """One page of a redacted file as submitted (the Flow 2 manifest lists only those)."""
    doc = _document(svc, cid, index)
    if doc["path"].endswith(".xlsx"):
        raise HTTPException(404, "A spreadsheet has no pages; open it as a table.")
    return _png(svc.store.get_file(cid, doc["path"]), n, doc["source_name"])


@router.get("/cases/{case_id}/qc/documents/{index}/sheets")
def document_sheets(cid: CaseId, index: int, _me: SafetySpecialist, svc: Svc) -> dict:
    doc = _document(svc, cid, index)
    if not doc["path"].endswith(".xlsx"):
        raise HTTPException(404, f"{doc['source_name']} is not a spreadsheet.")
    wb = load_workbook(io.BytesIO(svc.store.get_file(cid, doc["path"])), data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in row] for row in ws.values]
        head = [h or f"Column {i + 1}" for i, h in enumerate(rows[0])] if rows else []
        out.append({"title": ws.title, "hidden": ws.sheet_state != "visible",
                    "head": head, "rows": rows[1:]})  # fmt: skip
    return {"sheets": out}


# -- unsigned drafts and the one signature ----------------------------------------------------


class NarrativeDraft(BaseModel):
    text: str


@router.post("/cases/{case_id}/qc/narrative-draft")
def narrative_draft(cid: CaseId, body: NarrativeDraft, me: SafetySpecialist,
                    svc: Svc) -> dict[str, str]:  # fmt: skip
    """Each edit saved unsigned (P-59): it survives a refresh and a query to the site."""
    svc.flow2.save_narrative_draft(cid, me["id"], body.text, via="app")
    return {"text": "Draft saved, unsigned."}


class QueryDraft(BaseModel):
    codes: list[str] = []
    text: str = ""


@router.post("/cases/{case_id}/qc/query-draft")
def query_draft(cid: CaseId, body: QueryDraft, me: SafetySpecialist, svc: Svc) -> dict:
    """A Site Query drafted, unsigned: nothing reaches the site until it is signed."""
    svc.flow2.save_query_draft(cid, me["id"], body.codes, body.text, via="app")
    return {"text": "Query draft saved, unsigned. Nothing has been sent to the site."}


class Pass(BaseModel):
    password: str
    narrative: str
    reason: str | None = None
    assessment: dict[str, Any] | None = None  # the safety assessment form's answers (P-70)


@router.post("/cases/{case_id}/qc/pass")
def sign_pass(cid: CaseId, body: Pass, me: SafetySpecialist, svc: Svc) -> dict[str, str]:
    """One signature (P-39): the QC pass and the narrative as edited, together."""
    svc.flow2.sign_qc_pass(cid, me["id"], body.password, body.narrative, body.reason,
                           body.assessment)  # fmt: skip
    return {"text": "Quality check passed and narrative signed"}


class Query(BaseModel):
    password: str
    codes: list[str]
    text: str


@router.post("/cases/{case_id}/qc/query")
def sign_query(cid: CaseId, body: Query, me: SafetySpecialist, svc: Svc) -> dict[str, str]:
    """A Site Query, signed: only then does it reach the site (ADR 0001)."""
    svc.flow2.open_query(cid, body.codes, body.text, user_id=me["id"], password=body.password)
    return {"text": "Query sent to the site"}


class NarrativeSignature(BaseModel):
    password: str
    text: str


@router.post("/cases/{case_id}/qc/narrative")
def sign_narrative(cid: CaseId, body: NarrativeSignature, me: SafetySpecialist,
                   svc: Svc) -> dict[str, str]:  # fmt: skip
    """Cases from before P-39, waiting in NARRATIVE_REVIEW."""
    svc.flow2.sign_narrative(cid, me["id"], body.password, body.text)
    return {"text": "Narrative signed"}
