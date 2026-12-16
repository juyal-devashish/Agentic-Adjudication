"""Flow 1 in the web app: the data manager's AE import, and a case's documents (upload,
review of the redacted pages, corrections with reasons, Sign and submit). Each route calls
the same function as the Streamlit page it replaces (ui/views/edc_input.py,
ui/views/site_documents.py). Only redacted output is ever served; nothing from
documents/original/."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Annotated, Any, Literal

import pymupdf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from openpyxl import load_workbook
from pydantic import BaseModel

from adjud import redaction_review, wording
from adjud.api.access import CaseId, SessionPerson, Svc, role
from adjud.documents import documents_of, upload
from adjud.edc_pull import pull
from adjud.events import format_time, utc_now
from adjud.flow2 import QUERY_CODES, query_of
from adjud.intake import DATE_COLUMNS, OPTIONAL_COLUMNS, REQUIRED_COLUMNS, REQUIRED_VALUES
from adjud.review import (
    SUBMIT_MEANING,
    change_redactions,
    delete_document,
    relabel_document,
    submission_status,
    submit,
)
from adjud.store import read_log, write_atomic
from adjud.workflow import State, state_words

router = APIRouter(prefix="/api")

DataManager = Annotated[SessionPerson, Depends(role("data_manager"))]
Site = Annotated[SessionPerson, Depends(role("site"))]
# Who opens a case's documents: the site, and the sponsor roles that check them. The
# committee works from the Flow 3 package, never the site's files.
DocReader = Annotated[SessionPerson, Depends(role("site", "safety_specialist", "data_manager"))]

# Once signed, files are fixed until a query reopens the case.
SIGNED_STATES = {State.SUBMITTED, State.QC_CHECKS, State.QC_REVIEW, State.NARRATIVE,
                 State.NARRATIVE_REVIEW, State.READY_FOR_ADJUDICATION}  # fmt: skip
UPLOAD_STATES = {State.AWAITING_DOCUMENTS, State.AWAITING_SITE_CONFIRMATION,
                 State.DEIDENTIFYING, State.QUERY_OPEN}  # fmt: skip


# -- AE import (data manager) -----------------------------------------------------------------


def _messages(results: list[Any]) -> list[dict[str, Any]]:
    out = [{"ok": r.status == "ACCEPTED",
            "text": wording.import_summary({**r.summary(), "file": r.file})}
           for r in results]  # fmt: skip
    return out or [
        {"ok": True, "text": "Nothing was waiting: the queued files had already been imported."}
    ]


def _why_flagged(svc: Svc, cs: Any) -> str:
    words = []
    for flag in cs.flags:
        text = wording.flag_words([flag])
        if flag == "possible_duplicate":
            marks = [e["data"] for e in svc.store.events(cs.case_id) if e["type"] == "case.flagged"]
            of = next((d.get("of_case") for d in marks if d.get("flag") == flag), None)
            text += f" of {of}" if of else ""
        words.append(text if not words else text[0].lower() + text[1:])
    return "; ".join(words)


@router.get("/import")
def import_page(_me: DataManager, svc: Svc) -> dict[str, Any]:
    ws = svc.ws  # the study's own import queue and reports (P-67)
    reports = sorted(ws.processed.glob("*.report.json"), key=lambda f: f.stat().st_mtime,
                     reverse=True)  # fmt: skip
    flagged = [cs for cs in svc.store.list_case_states() if cs.flags]
    return {
        "waiting": [f.name for f in ws.waiting_files()],
        "reports": [f.name.removesuffix(".report.json") for f in reports],
        "flagged": [
            {
                "Case": cs.case_id,
                "Subject": cs.subject,
                "AE": cs.ae_id,
                "Status": state_words(cs.state),
                "Why": _why_flagged(svc, cs),
            }
            for cs in flagged
        ],  # fmt: skip
        "not_a_case": svc.ws.records_not_a_case({"role": "data_manager"}),
    }


@router.post("/import/pull")
def import_pull(me: DataManager, svc: Svc) -> dict[str, Any]:
    return {"messages": _messages(pull(svc.pipe, me["id"]))}


@router.post("/import/queued")
def import_queued(me: DataManager, svc: Svc) -> dict[str, Any]:
    ws = svc.ws
    return {"messages": _messages(svc.pipe.process_inbox(ws.inbox, ws.processed, actor=me["id"]))}


@router.post("/import/file")
def import_file(me: DataManager, svc: Svc, file: Annotated[UploadFile, File()]) -> dict:
    name = Path(file.filename or "").name
    if not name.lower().endswith((".csv", ".xlsx")):
        raise HTTPException(422, "Choose the EDC's AE export as a CSV or XLSX file.")
    ws = svc.ws
    try:
        ws.inbox.mkdir(parents=True, exist_ok=True)
        write_atomic(ws.inbox / name, file.file.read(), overwrite=False)
    except FileExistsError as exc:
        detail = (
            f"A file named {name} is already waiting to be imported. Rename it, or "
            "import the queued files first."
        )
        raise HTTPException(409, detail) from exc
    return {"messages": _messages(svc.pipe.process_inbox(ws.inbox, ws.processed, actor=me["id"]))}


@router.get("/import/reports/{name}")
def import_report(name: str, _me: DataManager, svc: Svc) -> dict[str, Any]:
    path = svc.ws.processed / f"{Path(name).name}.report.json"
    if not path.is_file():
        raise HTTPException(404, f"No import report for {name}.")
    rep = json.loads(path.read_text())
    errors = [{"Row": e["row"], "Column": e["column"],
               "Problem": e["code"].replace("_", " ").capitalize(),
               "Detail": e.get("message", "")} for e in rep["errors"]]  # fmt: skip
    rows = []
    for i, o in enumerate(rep.get("outcomes") or []):
        _, subject, ae = o["key"].split("|")[:3]
        rows.append({"index": i, "Subject": subject, "AE": ae,
                     "Result": wording.IMPORT_OUTCOME.get(o["outcome"], o["outcome"]),
                     "Case": o.get("case_id") or "",
                     "Flags": wording.flag_words(o.get("flags") or [])})  # fmt: skip
    return {"summary": wording.import_summary(rep), "errors": errors, "outcomes": rows}


@router.get("/import/reports/{name}/why/{index}")
def import_why(name: str, index: int, _me: DataManager, svc: Svc) -> dict[str, Any]:
    """Why one record of an import did or did not become a case: that row's evaluation in
    that file (a later import can evaluate the same record again with another result)."""
    from adjud.api.routes_core import rules_json

    path = svc.ws.processed / f"{Path(name).name}.report.json"
    if not path.is_file():
        raise HTTPException(404, f"No import report for {name}.")
    rep = json.loads(path.read_text())
    outcomes = rep.get("outcomes") or []
    if not 0 <= index < len(outcomes):
        raise HTTPException(404, "No such record in this import.")
    row = outcomes[index]
    found = [e for e in read_log(svc.store.evaluations_path)
             if e.get("explanation") and e["key"] == row["key"]
             and e.get("origin") == rep.get("file") and e.get("row") == row.get("row")
             and e.get("eligible") == row.get("eligible")]  # fmt: skip
    subject, ae = row["key"].split("|")[1:3]
    if not found:
        return {"title": f"{subject}, {ae}", "eligible": None, "rules": []}
    e = found[-1]
    return {"title": f"{subject}, {ae}", "eligible": e["eligible"],
            "rules": rules_json(e["explanation"])}  # fmt: skip


@router.get("/import/form")
def manual_form(_me: DataManager, svc: Svc) -> dict[str, Any]:
    """The fields of the manual AE entry, in the order a person fills them in."""
    fields = [c for c in wording.AE_FIELD_LABELS if c in REQUIRED_COLUMNS + OPTIONAL_COLUMNS]
    return {
        "study": svc.study,
        "fields": [
            {"key": c, "label": wording.AE_FIELD_LABELS[c], "required": c in REQUIRED_VALUES,
             "kind": "date" if c in DATE_COLUMNS else "choice" if c in wording.AE_CHOICES
             else "text",
             "choices": [{"value": v, "label": wording.code_words(v)}
                         for v in wording.AE_CHOICES.get(c, [])],
             "default": format_time(utc_now()) if c == "last_modified" else ""}
            for c in fields if c != "study_id"
        ],
    }  # fmt: skip


class ManualEntry(BaseModel):
    values: dict[str, str]
    reason: str


@router.post("/import/manual")
def manual_entry(body: ManualEntry, me: DataManager, svc: Svc) -> dict[str, Any]:
    r = svc.pipe.manual_entry({**body.values, "study_id": svc.study}, body.reason, me["id"])
    if r.status == "REJECTED":
        problems = "; ".join(
            f"{wording.AE_FIELD_LABELS.get(e['column'] or '', e['column'])}: "
            f"{wording.ENTRY_PROBLEMS.get(e['code'], e['code'].replace('_', ' ').lower())}"
            for e in r.errors
        )
        raise HTTPException(422, f"Not saved. Fix these fields: {problems}.")
    o = r.outcomes[0]
    words = wording.IMPORT_OUTCOME[o["outcome"]].lower()
    return {"text": f"Saved: {words}" + (f", case {o['case_id']}." if o.get("case_id") else "."),
            "case_id": o.get("case_id")}  # fmt: skip


# -- a case's documents -----------------------------------------------------------------------


def _file_rows(svc: Svc, cid: str) -> list[dict[str, Any]]:
    docs = documents_of(svc.store, cid)
    rows = []
    for name in sorted(docs.files):
        done = docs.processed.get(name)
        status = done["status"] if done else "processing"
        word, ink = wording.FILE_STATUS[status]
        type_, set_by = docs.type_of(name)
        rejected = None
        if done and status == "rejected":
            rejected = svc.store.get_json(cid, done["report"]["path"])["message"]
        out = done.get("output") if done else None
        rows.append({
            "name": name,
            "type": type_,
            "type_label": svc.doc_label(type_) if type_ else None,
            "set_by": set_by,
            "status": word,
            "ink": ink,
            "findings": done["findings"] if done else None,
            "residuals": done["residuals"] if done else None,
            "rejected": rejected,
            "as_image": bool(done and any(w.startswith("EXTENSION_MISMATCH")
                                          for w in done.get("warnings", []))),
            "reviewable": bool(out),
            "sheet": bool(out and out["path"].endswith(".xlsx")),
        })  # fmt: skip
    return rows


@router.get("/cases/{case_id}/documents")
def documents(cid: CaseId, me: DocReader, svc: Svc) -> dict[str, Any]:
    store = svc.store
    state = store.state(cid).state
    is_site = me["role"] == "site"
    status = submission_status(store, cid)
    query = query_of(store, cid)
    refused: list[dict[str, Any]] = []
    for e in store.events(cid):
        if e["type"] == "documents.uploaded":
            refused = []
        elif e["type"] == "upload.rejected":
            refused.append({"zip": e["data"]["zip"], "reason": e["data"]["reason"]})
    files = _file_rows(svc, cid)
    by_content: dict[str, list[str]] = {}
    docs = documents_of(store, cid)
    for name in sorted(docs.files):
        by_content.setdefault(docs.files[name].sha256, []).append(name)
    if state in SIGNED_STATES:
        sign = "signed"
    elif state != State.AWAITING_SITE_CONFIRMATION:
        sign = "not_yet"
    elif not status.ready:
        sign = "blocked"
    else:
        sign = "ready"
    return {
        "is_site": is_site,
        "deidentifying": state == State.DEIDENTIFYING,
        "can_upload": is_site and state in UPLOAD_STATES,
        "can_change": is_site and state == State.AWAITING_SITE_CONFIRMATION,
        "can_remove": is_site and state not in SIGNED_STATES and state != State.DEIDENTIFYING,
        "tuck_upload": state == State.AWAITING_SITE_CONFIRMATION and status.ready,
        "query": {
            "source": "the adjudication" if "more_data" in query["codes"] else "the quality check",
            "reasons": ", ".join(QUERY_CODES[c].lower() for c in query["codes"]),
            "text": query["text"],
        } if query else None,
        "refused_uploads": refused,
        "files": files,
        "duplicates": [names for names in by_content.values() if len(names) > 1],
        "types": [{"value": k, "label": svc.doc_label(k)} for k in svc.checklist().types],
        "requested": [svc.doc_label(r) for r in svc.study_config().get("requested_documents", [])],
        "sign": sign,
        "sign_reasons": status.reasons,
        "sign_files": len(status.records),
        "meaning": SUBMIT_MEANING.split("— ")[-1],
    }  # fmt: skip


@router.post("/cases/{case_id}/documents")
def add_documents(cid: CaseId, me: Site, svc: Svc,
                  files: Annotated[list[UploadFile], File()]) -> dict[str, Any]:  # fmt: skip
    """Store the originals and record the upload. The runner removes the identifiers within
    a tick; the page shows progress until the case leaves DEIDENTIFYING."""
    names = upload(svc.store, cid, [(f.filename or "file", f.file.read()) for f in files], me["id"])
    return {"added": names}


@router.post("/cases/{case_id}/documents/process")
def process_now(cid: CaseId, _me: Site, svc: Svc) -> dict[str, Any]:
    """'Remove identifiers now': the runner's step, run at once (DeidBusy if it is already
    running)."""
    if svc.store.state(cid).state != State.DEIDENTIFYING:
        return {"files": 0}
    summary = svc.processor.process_case(cid)
    return {"files": len(summary["files"])}


def _processed(svc: Svc, cid: str, name: str) -> dict[str, Any]:
    done = documents_of(svc.store, cid).processed.get(name)
    if not done or not done.get("output"):
        raise HTTPException(404, f"{name} has no redacted version to show.")
    return done


@router.get("/cases/{case_id}/documents/{name}/review")
def review_file(cid: CaseId, name: str, me: DocReader, svc: Svc) -> dict[str, Any]:
    done = _processed(svc, cid, name)
    report = svc.store.get_json(cid, done["report"]["path"])
    findings: dict[str, dict[str, Any]] = {}
    for f in report["findings"]:
        item = findings.setdefault(
            f["id"],
            {
                "id": f["id"],
                "text": f["masked"],
                "category": f["category"],
                "kind": wording.category_words(f["category"]),
                "where": f["source"].replace("page:", "page ").replace(":", " "),
                "count": 0,
            },
        )
        item["count"] += 1  # fmt: skip
    residuals = [{"kind": r["category"].replace("_", " ").lower(), "text": r["masked"],
                  "where": r["source"].replace("page:", "page ").replace(":", " ")}
                 for r in report["residuals"]]  # fmt: skip
    path = done["output"]["path"]
    pages = 0
    if not path.endswith(".xlsx"):
        with pymupdf.open(stream=svc.store.get_file(cid, path), filetype="pdf") as doc:
            pages = doc.page_count
    type_, set_by = documents_of(svc.store, cid).type_of(name)
    return {"name": name, "sheet": path.endswith(".xlsx"), "pages": pages,
            "findings": list(findings.values()), "residuals": residuals,
            "type": type_, "set_by": set_by}  # fmt: skip


@router.get("/cases/{case_id}/documents/{name}/page/{n}")
def page_image(cid: CaseId, name: str, n: int, _me: DocReader, svc: Svc) -> Response:
    """One page of the redacted file, as it will be sent."""
    done = _processed(svc, cid, name)
    path = done["output"]["path"]
    if path.endswith(".xlsx"):
        raise HTTPException(404, "A spreadsheet has no pages; open it as a table.")
    with pymupdf.open(stream=svc.store.get_file(cid, path), filetype="pdf") as doc:
        if not 1 <= n <= doc.page_count:
            raise HTTPException(404, f"{name} has {doc.page_count} pages.")
        png = doc[n - 1].get_pixmap(dpi=110).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/cases/{case_id}/documents/{name}/sheets")
def sheets(cid: CaseId, name: str, _me: DocReader, svc: Svc) -> dict[str, Any]:
    done = _processed(svc, cid, name)
    wb = load_workbook(io.BytesIO(svc.store.get_file(cid, done["output"]["path"])),
                       data_only=True)  # fmt: skip
    out = []
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in row] for row in ws.values]
        head = [h or f"Column {i + 1}" for i, h in enumerate(rows[0])] if rows else []
        out.append({"title": ws.title, "hidden": ws.sheet_state != "visible",
                    "head": head, "rows": rows[1:]})  # fmt: skip
    return {"sheets": out}


class TypeChoice(BaseModel):
    type: str


@router.post("/cases/{case_id}/documents/{name}/type")
def set_type(cid: CaseId, name: str, body: TypeChoice, me: Site, svc: Svc) -> dict[str, str]:
    relabel_document(svc.store, cid, name, body.type, me["id"], svc.paths.config)
    return {"text": f"{name} is now marked as {svc.doc_label(body.type).lower()}"}


class Keep(BaseModel):
    file: str
    id: str
    masked: str
    category: str


class Box(BaseModel):
    file: str
    page: int
    rect: list[float]


class RedactionChange(BaseModel):
    reason: str | None = None
    keep: list[Keep] = []
    add_terms: list[str] = []
    boxes: list[Box] = []


@router.post("/cases/{case_id}/redactions")
def redactions(cid: CaseId, body: RedactionChange, me: Site, svc: Svc) -> dict[str, str]:
    """Keep ticked text, black out a dragged area or a typed term; the runner then removes
    the identifiers again."""
    change_redactions(svc.store, cid, me["id"], reason=body.reason,
                      keep=[k.model_dump() for k in body.keep], add_terms=body.add_terms,
                      boxes=[b.model_dump() for b in body.boxes])  # fmt: skip
    return {"text": "Removing identifiers again. This takes a few seconds."}


class Decisions(BaseModel):
    decisions: dict[str, Literal["keep", "remove", "redact"]]
    reason: str | None = None


@router.get("/cases/{case_id}/documents/{name}/redactions")
def redaction_items(cid: CaseId, name: str, _me: Site, svc: Svc) -> dict[str, Any]:
    """Every identifier found in the file, with its text, type and place, and the texts
    shown at the site's request. The site only: no other role ever gets the text (P-64)."""
    if name not in documents_of(svc.store, cid).files:
        raise HTTPException(404, f"There is no document {name} in this case.")
    found = redaction_review.items(svc.store, cid, name)  # ReviewRefused: 409 (app.py)
    return {
        "items": [dict(i.json(), kind=wording.category_words(i.category)) for i in found],
        "shown": [dict(s, kind=wording.category_words(s["category"]))
                  for s in redaction_review.shown(svc.store, cid, name)],
        "can_decide": svc.store.state(cid).state == State.AWAITING_SITE_CONFIRMATION,
    }  # fmt: skip


@router.post("/cases/{case_id}/documents/{name}/redactions")
def decide_redactions(cid: CaseId, name: str, body: Decisions, me: Site,
                      svc: Svc) -> dict[str, str]:  # fmt: skip
    """The site's decision on each item: keep it redacted, show it, or redact it again."""
    counts = redaction_review.record_decisions(svc.store, cid, me["id"], name, body.decisions,
                                               body.reason)  # fmt: skip
    if counts["remove"] or counts["redact"]:
        return {"text": "Decisions saved. Removing identifiers again; this takes a few seconds."}
    n = counts["keep"]
    return {"text": f"Decisions saved: {n} {'item stays' if n == 1 else 'items stay'} redacted."}


class Removal(BaseModel):
    reason: str = "removed by site"


@router.post("/cases/{case_id}/documents/{name}/remove")
def remove(cid: CaseId, name: str, body: Removal, me: Site, svc: Svc) -> dict[str, str]:
    delete_document(svc.store, cid, name, me["id"], reason=body.reason)
    return {"text": f"Removed {name}."}


class Password(BaseModel):
    password: str


@router.post("/cases/{case_id}/submit")
def sign_and_submit(cid: CaseId, body: Password, me: Site, svc: Svc) -> dict[str, str]:
    submit(svc.store, cid, me["id"], body.password, svc.paths.config)
    return {"text": "Signed and submitted"}
