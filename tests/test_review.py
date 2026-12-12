"""Step 6: site review, submission and the Flow 2 handoff (kit TC-DOC-M1 to M4)."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from adjud.documents import DocumentProcessor, documents_of, upload
from adjud.handoff import pending_handoffs, read_manifest, write_handoff
from adjud.intake import IntakePipeline
from adjud.integrity import verify_all
from adjud.review import (
    ReviewRefused,
    change_redactions,
    delete_document,
    submission_status,
    submit,
)
from adjud.signatures import SignatureRefused
from adjud.workflow import State

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "flow1-testkit"
CONFIG = ROOT / "data" / "config"
DOCS = KIT / "documents" / "DEMO01-101-0001_AE-001"
SITE = "site101.coord"


def pdf(text: str) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)
        return doc.tobytes()


@pytest.fixture
def ctx(tmp_path, clock):
    data = tmp_path / "data"
    pipe = IntakePipeline(data, CONFIG, KIT / "edc_mock", clock=clock)
    (data / "flow1-testkit").symlink_to(KIT)
    pipe.import_file(KIT / "inbox_scenarios" / "01_initial.csv")
    proc = DocumentProcessor(pipe.store, CONFIG)
    cid = pipe.case_for("DEMO01|DEMO01-101-0001|AE-001")
    return pipe.store, proc, cid


def processed(store, cid, name):
    return documents_of(store, cid).processed[name]


def test_the_site_is_not_mailed_about_its_own_correction(ctx):
    """'Ready for your review' goes out after an upload (the site may have used the ZIP
    folder and be waiting), not after a correction the site just made on the page."""
    store, proc, cid = ctx

    def review_mails():
        return [e for e in store.events(cid) if e["type"] == "notification.queued"
                and e["data"]["template"] == "ready_for_review"]  # fmt: skip

    upload(store, cid, [("note.pdf", pdf("Seen by Dr Amelia Hart. Ward 7."))], SITE)
    proc.process_case(cid)
    assert len(review_mails()) == 1
    change_redactions(store, cid, SITE, add_terms=["Ward 7"])
    proc.process_case(cid)
    assert len(review_mails()) == 1
    upload(store, cid, [("more.pdf", pdf("ECG report."))], SITE)
    proc.process_case(cid)
    assert len(review_mails()) == 2


def test_m2_m3_residual_blocks_submission_until_the_site_adds_the_term(ctx):
    store, proc, cid = ctx
    upload(store, cid, [("note.pdf", pdf("Sample 2929647 was sent to the lab."))], SITE)
    proc.process_case(cid)
    # No label, no pattern, no NER hit: only the seeded-identity check catches it.
    assert processed(store, cid, "note.pdf")["status"] == "blocked"
    status = submission_status(store, cid)
    assert not status.ready and "still contains" in status.reasons[0]
    with pytest.raises(ReviewRefused):
        submit(store, cid, SITE, "demo", CONFIG)

    change_redactions(store, cid, SITE, add_terms=["2929647"])
    assert store.state(cid).state == State.DEIDENTIFYING
    proc.process_case(cid)
    assert processed(store, cid, "note.pdf")["status"] == "verified"
    out = store.get_file(cid, processed(store, cid, "note.pdf")["output"]["path"])
    with pymupdf.open(stream=out, filetype="pdf") as doc:
        assert "2929647" not in doc[0].get_text()
        assert "sent to the lab" in doc[0].get_text()
    events = (store.case_dir(cid) / "events.jsonl").read_text()
    assert "2929647" not in events  # the term itself never enters the log


def test_m1_unticked_finding_is_unredacted_with_its_reason_logged(ctx):
    store, proc, cid = ctx
    upload(store, cid, [("ecg_report.pdf", (DOCS / "ecg_report.pdf").read_bytes())], SITE)
    proc.process_case(cid)
    report = store.get_json(cid, processed(store, cid, "ecg_report.pdf")["report"]["path"])
    staff = next(f for f in report["findings"] if f["category"] == "STAFF_NAME")
    with pytest.raises(ReviewRefused, match="reason"):
        change_redactions(store, cid, SITE, keep=[{"file": "ecg_report.pdf", **staff}])
    change_redactions(
        store,
        cid,
        SITE,
        reason="Reporting physician may stay visible",
        keep=[{"file": "ecg_report.pdf", **staff}],
    )
    proc.process_case(cid)
    done = processed(store, cid, "ecg_report.pdf")
    assert done["status"] == "verified"
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        text = doc[0].get_text()
    assert "Amelia Hart" in text and "Philip Roberts" not in text
    change = next(e for e in store.events(cid) if e["type"] == "redactions.changed")
    assert change["reason"] == "Reporting physician may stay visible"
    assert "Amelia" not in json.dumps(change)  # only the id and masked text are logged


def test_m4_submission_signature_and_handoff_manifest(ctx):
    store, proc, cid = ctx
    upload(
        store,
        cid,
        [(n, (DOCS / n).read_bytes()) for n in ("discharge_summary.pdf", "troponin_results.xlsx")],
        SITE,
    )
    proc.process_case(cid)
    assert submission_status(store, cid).ready
    with pytest.raises(SignatureRefused):
        submit(store, cid, SITE, "wrong", CONFIG)
    with pytest.raises(SignatureRefused):
        submit(store, cid, "ss.anna", "demo", CONFIG)  # only a site user submits
    signed = submit(store, cid, SITE, "demo", CONFIG)
    assert store.state(cid).state == State.SUBMITTED
    assert signed["signature"]["meaning"].startswith("Submitted")
    assert pending_handoffs(store) == [cid]

    manifest = write_handoff(store, cid, CONFIG, proc.outbox)
    assert pending_handoffs(store) == []
    assert read_manifest(store, cid) == manifest
    assert {d["source_name"] for d in manifest["documents"]} == {
        "discharge_summary.pdf",
        "troponin_results.xlsx",
    }
    from adjud.events import sha256_bytes

    for d in manifest["documents"]:
        assert d["path"].startswith("documents/redacted/")
        assert sha256_bytes(store.get_file(cid, d["path"])) == d["sha256"]
    assert "original" not in json.dumps(manifest)
    assert manifest["submission"]["signer"] == "Site user 101"
    assert all(r.ok for r in verify_all(store.paths))
    templates = [json.loads(p.read_text())["template"] for p in store.paths.outbox.glob("*.json")]
    assert {"submission_received", "documents_received"} <= set(templates)


def test_one_submission_takes_one_signature_from_two_tabs(ctx, monkeypatch):
    """B15: a second tab signing at the same moment is refused with a message, not a
    TransitionRefused; one submission.signed is written."""
    import adjud.review

    store, proc, cid = ctx
    upload(store, cid, [("summary.pdf", pdf("DISCHARGE SUMMARY. Chest pain."))], SITE)
    proc.process_case(cid)
    real, raced = adjud.review.sign, []

    def sign(*args, **kw):  # the other tab signs while this one checks the password
        if not raced:
            raced.append(True)
            submit(store, cid, SITE, "demo", CONFIG)
        return real(*args, **kw)

    monkeypatch.setattr(adjud.review, "sign", sign)
    with pytest.raises(ReviewRefused, match="not waiting"):
        submit(store, cid, SITE, "demo", CONFIG)
    assert [e["type"] for e in store.events(cid)].count("submission.signed") == 1
    assert store.state(cid).state == State.SUBMITTED


def test_a_document_removed_while_signing_is_not_signed_or_handed_on(ctx, monkeypatch):
    """B37: another tab removes a file while this one checks the password; the signature
    is refused, so the removed file never enters a submission or the Flow 2 manifest."""
    import adjud.review

    store, proc, cid = ctx
    upload(store, cid, [("a.pdf", pdf("DISCHARGE SUMMARY. Chest pain.")),
                        ("b.pdf", pdf("ECG REPORT. Sinus rhythm."))], SITE)  # fmt: skip
    proc.process_case(cid)
    real, raced = adjud.review.sign, []

    def sign(*args, **kw):  # the other tab removes b.pdf while this one checks the password
        if not raced:
            raced.append(True)
            delete_document(store, cid, "b.pdf", SITE, reason="wrong file")
        return real(*args, **kw)

    monkeypatch.setattr(adjud.review, "sign", sign)
    with pytest.raises(ReviewRefused, match="documents changed"):
        submit(store, cid, SITE, "demo", CONFIG)
    assert "submission.signed" not in [e["type"] for e in store.events(cid)]
    assert store.state(cid).state == State.AWAITING_SITE_CONFIRMATION

    signed = submit(store, cid, SITE, "demo", CONFIG)  # signing again covers what is there
    assert [f["name"] for f in signed["data"]["files"]] == ["a.pdf"]
    manifest = write_handoff(store, cid, CONFIG, proc.outbox)
    assert [d["source_name"] for d in manifest["documents"]] == ["a.pdf"]


def test_rejected_file_must_be_deleted_before_submission(ctx):
    store, proc, cid = ctx
    upload(
        store,
        cid,
        [
            ("ecg_report.pdf", (DOCS / "ecg_report.pdf").read_bytes()),
            ("notes.txt", b"plain text notes"),
        ],
        SITE,
    )
    proc.process_case(cid)
    status = submission_status(store, cid)
    assert not status.ready and any("rejected" in r for r in status.reasons)
    delete_document(store, cid, "notes.txt", SITE, reason="wrong file")
    assert submission_status(store, cid).ready


# --- boxes drawn by the site (plan step 11, P-30) -------------------------------------------


def _fractions(page: pymupdf.Page, rect: pymupdf.Rect) -> list[float]:
    w, h = page.rect.width, page.rect.height
    return [rect.x0 / w, rect.y0 / h, rect.x1 / w, rect.y1 / h]


def test_box_removes_text_no_detector_finds_and_survives_later_runs(ctx):
    store, proc, cid = ctx
    upload(store, cid, [("note.pdf", pdf("Seen today. Tray zebra quokka is full, ward 7."))], SITE)
    proc.process_case(cid)
    out = store.get_file(cid, processed(store, cid, "note.pdf")["output"]["path"])
    with pymupdf.open(stream=out, filetype="pdf") as doc:
        assert "zebra quokka" in doc[0].get_text()  # nothing detects these made-up words
        box = _fractions(doc[0], doc[0].search_for("zebra quokka")[0])
    change_redactions(store, cid, SITE, boxes=[{"file": "note.pdf", "page": 1, "rect": box}])
    proc.process_case(cid)
    change_redactions(store, cid, SITE, add_terms=["ward 7"])  # a later, unrelated change
    proc.process_case(cid)
    done = processed(store, cid, "note.pdf")
    assert done["status"] == "verified"
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        text = doc[0].get_text()
    assert "zebra" not in text and "quokka" not in text and "Seen today" in text
    assert all(r.ok for r in verify_all(store.paths))


def test_box_on_a_scan_blacks_out_the_pixels(ctx):
    from io import BytesIO

    from PIL import Image, ImageDraw

    store, proc, cid = ctx
    img = Image.new("L", (1240, 1754), 255)  # A4 at 150 dpi
    draw = ImageDraw.Draw(img)
    draw.rectangle((300, 400, 700, 460), fill=90)  # a grey "handwritten" scribble
    buf = BytesIO()
    img.save(buf, format="PNG", dpi=(150, 150))
    upload(store, cid, [("scan.png", buf.getvalue())], SITE)
    proc.process_case(cid)
    box = [280 / 1240, 390 / 1754, 720 / 1240, 470 / 1754]
    change_redactions(store, cid, SITE, boxes=[{"file": "scan.png", "page": 1, "rect": box}])
    proc.process_case(cid)
    done = processed(store, cid, "scan.png")
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        pix = doc[0].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    out = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    sx, sy = out.width / 1240, out.height / 1754
    area = out.crop((int(310 * sx), int(410 * sy), int(690 * sx), int(450 * sy)))
    assert area.getextrema()[1] < 10  # the grey scribble is now black, not grey


def form_pdf(value: str) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "ECG REPORT. Sinus rhythm.", fontsize=11)
        widget = pymupdf.Widget()
        widget.field_type, widget.field_name = pymupdf.PDF_WIDGET_TYPE_TEXT, "patient"
        widget.field_value, widget.rect = value, pymupdf.Rect(72, 150, 400, 175)
        page.add_widget(widget)
        page.add_freetext_annot(pymupdf.Rect(72, 300, 300, 330), "Tray zebra quokka")
        return doc.tobytes()


def test_form_fields_and_annotations_are_flattened_so_a_box_removes_them(ctx):
    """A form field's value and an annotation's text are page content like any other: a box
    over them removes them, and no field or annotation reaches the output (P-30)."""
    store, proc, cid = ctx
    upload(store, cid, [("form.pdf", form_pdf("Robin Quill 2929647"))], SITE)
    proc.process_case(cid)
    done = processed(store, cid, "form.pdf")
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        page = doc[0]
        assert not list(page.widgets()) and page.first_annot is None and not doc.is_form_pdf
        field = _fractions(page, pymupdf.Rect(72, 150, 400, 175))
        note = _fractions(page, pymupdf.Rect(72, 300, 300, 330))
    boxes = [{"file": "form.pdf", "page": 1, "rect": r} for r in (field, note)]
    change_redactions(store, cid, SITE, boxes=boxes)
    proc.process_case(cid)
    done = processed(store, cid, "form.pdf")
    assert done["status"] == "verified"
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        page = doc[0]
        text = page.get_text()
        assert not list(page.widgets()) and page.first_annot is None
    assert "2929647" not in text and "Quill" not in text and "quokka" not in text
    assert "Sinus rhythm" in text


def test_a_detected_form_field_value_is_removed_not_left_as_a_residual(ctx):
    store, proc, cid = ctx
    value = "Patient: Robert Fairweather MRN: 77881234 Date of birth: 12/07/1951"
    upload(store, cid, [("form.pdf", form_pdf(value))], SITE)
    proc.process_case(cid)
    done = processed(store, cid, "form.pdf")
    assert done["status"] == "verified" and done["findings"]
    with pymupdf.open(stream=store.get_file(cid, done["output"]["path"]), filetype="pdf") as doc:
        text = doc[0].get_text()
    assert "Fairweather" not in text and "77881234" not in text and "1951" not in text


def test_verification_fails_while_a_form_field_or_annotation_remains():
    from adjud.deid.detect import KnownValues
    from adjud.deid.pdf import verify_pdf
    from adjud.deid.policy import Policy

    policy = Policy.for_study(CONFIG, "DEMO01")
    result = verify_pdf(form_pdf("nothing to see"), policy, KnownValues())
    assert not result.passed and result.annotated_pages == [1]


@pytest.mark.parametrize(
    ("box", "match"),
    [
        ({"file": "note.pdf", "page": 1, "rect": [0.1, 0.1, 0.1001, 0.2]}, "too small"),
        ({"file": "other.pdf", "page": 1, "rect": [0.1, 0.1, 0.3, 0.2]}, "no document"),
        ({"file": "note.pdf", "page": 0, "rect": [0.1, 0.1, 0.3, 0.2]}, "too small"),
        ({"file": "note.pdf", "rect": [0.1, 0.1, 0.3, 0.2]}, "not valid"),
    ],
)
def test_invalid_boxes_are_refused(ctx, box, match):
    store, proc, cid = ctx
    upload(store, cid, [("note.pdf", pdf("Seen today."))], SITE)
    proc.process_case(cid)
    with pytest.raises(ReviewRefused, match=match):
        change_redactions(store, cid, SITE, boxes=[box])


def test_documents_are_typed_from_their_title_and_the_site_can_correct_a_type(ctx):
    """P-38: no type is asked at upload; processing reads each title. A correction by the
    site is its own event and is handed to Flow 2 as the site's label; automatic types are
    not, so QC reads the titles itself as before."""
    from adjud.review import relabel_document
    from adjud.workflow import TransitionRefused

    store, proc, cid = ctx
    names = ("discharge_summary.pdf", "ecg_report.pdf", "troponin_results.xlsx")
    upload(store, cid, [(n, (DOCS / n).read_bytes()) for n in names], SITE)
    upload(store, cid, [("note.pdf", pdf("Thank you for seeing this patient."))], SITE)
    proc.process_case(cid)
    docs = documents_of(store, cid)
    assert {n: docs.type_of(n) for n in (*names, "note.pdf")} == {
        "discharge_summary.pdf": ("discharge_summary", "auto"),
        "ecg_report.pdf": ("ecg_report", "auto"),
        "troponin_results.xlsx": ("lab_results", "auto"),
        "note.pdf": (None, ""),  # no title: left to QC and its agent
    }

    relabel_document(store, cid, "note.pdf", "referral_letter", SITE, CONFIG)
    relabel_document(store, cid, "ecg_report.pdf", "ecg_report", SITE, CONFIG)  # no change
    labelled = [e for e in store.events(cid) if e["type"] == "document.labelled"]
    assert [(e["actor"], e["data"]) for e in labelled] == [
        (SITE, {"name": "note.pdf", "label": "referral_letter", "previous": None})
    ]
    assert documents_of(store, cid).type_of("note.pdf") == ("referral_letter", "site")
    with pytest.raises(ReviewRefused, match="not a document type"):
        relabel_document(store, cid, "note.pdf", "x-ray", SITE, CONFIG)
    with pytest.raises(ReviewRefused, match="no current document"):
        relabel_document(store, cid, "missing.pdf", "other", SITE, CONFIG)

    submit(store, cid, SITE, "demo", CONFIG)
    write_handoff(store, cid, CONFIG, proc.outbox)
    types = {d["source_name"]: d["document_type"] for d in read_manifest(store, cid)["documents"]}
    assert types == {"discharge_summary.pdf": None, "ecg_report.pdf": None,
                     "troponin_results.xlsx": None, "note.pdf": "referral_letter"}  # fmt: skip
    with pytest.raises(TransitionRefused):  # signed: types are fixed
        relabel_document(store, cid, "note.pdf", "other", SITE, CONFIG)
