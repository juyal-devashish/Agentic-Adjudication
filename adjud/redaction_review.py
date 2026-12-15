"""The site's review of each proposed redaction (plan P-64, F1-21).

A site user sees, for every identifier found in a file: the text itself, its type and where
it is (page and line, or sheet and cell), with its boxes on the redacted page, and decides
to keep it redacted or to show it. Only the site that uploaded the file and the
de-identification step ever see the text:

- the text is read again from the original in the quarantine (`documents/original/`) at
  the finding's offsets: the text layer, the same OCR of a scanned page or image that the
  de-identification step used, or the spreadsheet cell. It is shown only when it matches
  the finding's id (a hash of its text), so a mismatch shows the masked text instead. The
  text is never stored again anywhere;
- decisions are recorded as `redactions.reviewed` with the finding's id, masked text, type
  and place, never the text, because the case's audit trail is read by other roles. Showing
  a text goes through `change_redactions` as before (a reason is required) and the runner
  removes the identifiers again.

Nothing here changes how identifiers are found or removed.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import pymupdf
from openpyxl import load_workbook

from adjud.deid import ocr
from adjud.deid.detect import finding_id
from adjud.deid.pagetext import TextUnit
from adjud.deid.pdf import image_frames, needs_ocr, ocr_image_frame, ocr_pdf_page, page_units
from adjud.documents import documents_of
from adjud.events import EventDraft
from adjud.review import ReviewRefused, change_redactions
from adjud.store import FileCaseStore

Decision = Literal["keep", "remove", "redact"]
DECISION_WORDS = {"keep": "stays redacted", "remove": "shown", "redact": "redacted again"}
PAGE = re.compile(r"page:(\d+)$")
CELL = re.compile(r"(.+)!([A-Z]+\d+)$")


@dataclass
class Place:
    page: int | None = None
    line: int | None = None
    sheet: str | None = None
    cell: str | None = None
    boxes: list[list[float]] = field(default_factory=list)  # fractions of the page

    def words(self) -> str:
        if self.sheet:
            return f"sheet {self.sheet}, cell {self.cell}"
        if self.page is None:
            return "document properties"
        return f"page {self.page}" + (f", line {self.line}" if self.line else "")


@dataclass
class Item:
    id: str
    category: str
    masked: str
    text: str | None = None  # None: not recoverable for this run (said so on screen)
    places: list[Place] = field(default_factory=list)

    def where(self) -> str:
        return "; ".join(dict.fromkeys(p.words() for p in self.places)) or "not recorded"

    def json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "masked": self.masked,
            "text": self.text,
            "where": self.where(),
            "places": [p.__dict__ for p in self.places],
        }


Found = dict[int, tuple[Place, str]]  # finding index -> its place and its text


def _match(unit: TextUnit, f: dict[str, Any], size: tuple[float, float],
           page: int, transform: Any = None) -> tuple[Place, str] | None:  # fmt: skip
    """The finding's place and text in `unit`, when the text at its offsets is its text."""
    text = unit.text[f["start"] : f["end"]]
    if not text or finding_id(text) != f["id"]:
        return None
    w, h = size
    boxes = []
    for r in unit.rects_for(f["start"], f["end"]):
        rect = pymupdf.Rect(r) * transform if transform is not None else pymupdf.Rect(r)
        box = (rect.x0 / w, rect.y0 / h, rect.x1 / w, rect.y1 / h)
        boxes.append([round(min(max(v, 0.0), 1.0), 4) for v in box])
    line = unit.text[: f["start"]].count("\n") + 1
    return Place(page=page, line=line, boxes=boxes), text


def _in_pdf(content: bytes, findings: list[dict[str, Any]]) -> Found:
    """Text-layer findings, then those on scanned pages through the same OCR (and cache)
    the de-identification step used. A scanned page's findings carry no page in the
    report, so each scanned page is tried. Boxes are fractions of the page as sent."""
    out: Found = {}
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        units = page_units(doc)
        scanned = [n + 1 for n, page in enumerate(doc) if needs_ocr(page)]
        scans: dict[int, Any] = {}

        def on_scan(f: dict[str, Any], n: int) -> tuple[Place, str] | None:
            if n not in scans:
                scans[n] = ocr_pdf_page(content, doc[n - 1])
            op = scans[n]
            for u in op.units:
                if (hit := _match(u, f, op.image.size, n)) is not None:
                    return hit
            return None

        for i, f in enumerate(findings):
            m = PAGE.match(f.get("source", ""))
            hit = None
            if m and 1 <= int(m.group(1)) <= len(units):
                n = int(m.group(1))
                page = doc[n - 1]
                size = (page.rect.width, page.rect.height)
                hit = _match(units[n - 1], f, size, n, page.rotation_matrix)
                if hit is None and n in scanned and ocr.available():
                    hit = on_scan(f, n)
            elif not f.get("source") and ocr.available():
                for n in scanned:
                    if (hit := on_scan(f, n)) is not None:
                        break
            if hit is not None:
                out[i] = hit
    return out


def _in_image(content: bytes, findings: list[dict[str, Any]]) -> Found:
    out: Found = {}
    if not ocr.available():
        return out
    frames = image_frames(content)
    for i, f in enumerate(findings):
        m = PAGE.match(f.get("source", ""))
        if not m or not 1 <= int(m.group(1)) <= len(frames):
            continue
        n = int(m.group(1))
        op = ocr_image_frame(content, n - 1, *frames[n - 1])
        for u in op.units:
            if (hit := _match(u, f, op.image.size, n)) is not None:
                out[i] = hit
                break
    return out


def _in_sheet(content: bytes, findings: list[dict[str, Any]]) -> Found:
    out: Found = {}
    wb = load_workbook(io.BytesIO(content), data_only=True)
    for i, f in enumerate(findings):
        m = CELL.match(f.get("source", ""))
        if not m or m.group(1) not in wb.sheetnames:
            continue
        value = wb[m.group(1)][m.group(2)].value
        cell = "" if value is None else str(value)
        text = cell[f["start"] : f["end"]] if f["end"] else cell
        if text and finding_id(text) == f["id"]:
            out[i] = (Place(sheet=m.group(1), cell=m.group(2)), text)
    return out


def _recover(store: FileCaseStore, case_id: str, name: str,
             report: dict[str, Any]) -> Found:  # fmt: skip
    """Where each finding of `report` is in the original, and the text it hides."""
    original = documents_of(store, case_id).files[name]
    content = store.get_file(case_id, original.path)
    kind = report.get("kind")
    try:
        if kind == "xlsx":
            return _in_sheet(content, report["findings"])
        if kind == "image":
            return _in_image(content, report["findings"])
        if kind == "pdf":
            return _in_pdf(content, report["findings"])
    except (RuntimeError, ValueError, OSError, KeyError):  # unreadable: masked text only
        return {}
    return {}


def _report(store: FileCaseStore, case_id: str, name: str) -> tuple[dict[str, Any], str]:
    done = documents_of(store, case_id).processed.get(name)
    if not done or not done.get("report"):
        raise ReviewRefused(f"{name} has not been processed yet")
    return store.get_json(case_id, done["report"]["path"]), done["report"]["path"]


def items(store: FileCaseStore, case_id: str, name: str) -> list[Item]:
    """The identifiers found in the latest run of `name`, one item per text, with the text
    and every place it was found. For the site only (the API enforces it)."""
    report, _path = _report(store, case_id, name)
    findings = report["findings"]
    places = _recover(store, case_id, name, report)
    by_id: dict[str, Item] = {}
    for i, f in enumerate(findings):
        new = Item(f["id"], f["category"], f["masked"])
        item = by_id.setdefault(f["id"], new)
        if i in places:
            place, text = places[i]
            item.text = item.text or text
        elif (cell := CELL.match(f.get("source", ""))) is not None:
            place = Place(sheet=cell.group(1), cell=cell.group(2))
        elif (page := PAGE.match(f.get("source", ""))) is not None:
            place = Place(page=int(page.group(1)))
        else:
            place = Place()
        if place.__dict__ not in [p.__dict__ for p in item.places]:
            item.places.append(place)
    return list(by_id.values())


def shown(store: FileCaseStore, case_id: str, name: str) -> list[dict[str, Any]]:
    """Texts the site chose to show in `name` (earlier decisions), still shown now, each with
    its text as read from the run in which it was last a finding."""
    out: dict[str, dict[str, Any]] = {}
    reports: list[dict[str, Any]] = []
    for e in store.events(case_id):
        if e["type"] == "deid.file_processed" and e["data"]["name"] == name:
            if e["data"].get("report"):
                reports.append(store.get_json(case_id, e["data"]["report"]["path"]))
        elif e["type"] == "redactions.changed":
            for k in e["data"].get("kept", []):
                if k.get("file") == name:
                    out[k["id"]] = {"id": k["id"], "masked": k["masked"], "category": k["category"],
                                    "text": None, "reason": e.get("reason") or "",
                                    "at": e["at"], "by": e["actor"]}  # fmt: skip
        elif e["type"] == "redactions.reviewed" and e["data"].get("file") == name:
            for d in e["data"]["decisions"]:
                if d["decision"] == "redact":
                    out.pop(d["id"], None)
    for report in reversed(reports):
        wanted = [i for i, f in enumerate(report["findings"])
                  if f["id"] in out and out[f["id"]]["text"] is None]  # fmt: skip
        if not wanted:
            continue
        found = _recover(store, case_id, name, report)
        for i in wanted:
            if i in found:
                out[report["findings"][i]["id"]]["text"] = found[i][1]
    return list(out.values())


def record_decisions(
    store: FileCaseStore,
    case_id: str,
    actor: str,
    name: str,
    decisions: dict[str, Decision],
    reason: str | None = None,
) -> dict[str, int]:
    """Record the site's decision on each item of `name`, then apply what changes: shown
    texts are kept (un-redacted) and texts to redact again are added as site terms. The
    event names each finding by id, masked text, type and place, never by its text."""
    if not decisions:
        raise ReviewRefused("no decisions to record")
    current = {i.id: i for i in items(store, case_id, name)}
    earlier = {s["id"]: s for s in shown(store, case_id, name)}
    rows = []
    for fid, decision in decisions.items():
        if decision in ("keep", "remove") and fid in current:
            item = current[fid]
            rows.append({"id": fid, "masked": item.masked, "category": item.category,
                         "where": item.where(), "decision": decision})  # fmt: skip
        elif decision == "redact" and fid in earlier:
            s = earlier[fid]
            if not s["text"]:
                raise ReviewRefused(
                    f"{s['masked']} cannot be redacted again from here; add it as a term"
                )
            rows.append({"id": fid, "masked": s["masked"], "category": s["category"],
                         "where": "shown at the site's request", "decision": "redact"})  # fmt: skip
        else:
            raise ReviewRefused(f"no identifier {fid} to decide on in {name}")
    removing = [r for r in rows if r["decision"] == "remove"]
    redacting = [earlier[r["id"]]["text"] for r in rows if r["decision"] == "redact"]
    if removing and not (reason or "").strip():
        raise ReviewRefused("say why the text should be shown in the document")
    report_path = _report(store, case_id, name)[1]
    store.append_event(
        case_id,
        EventDraft(type="redactions.reviewed", actor=actor,
                   data={"file": name, "report": report_path, "decisions": rows},
                   reason=(reason or "").strip() or None),
    )  # fmt: skip
    if removing or redacting:
        change_redactions(
            store, case_id, actor, reason=reason,
            keep=[{"file": name, "id": r["id"], "masked": r["masked"], "category": r["category"]}
                  for r in removing],
            add_terms=redacting,
        )  # fmt: skip
    return {d: sum(1 for r in rows if r["decision"] == d) for d in ("keep", "remove", "redact")}
