"""PDFs: text in columns, values typed on top of a form, scans."""

from __future__ import annotations

import ctypes
import io
from types import SimpleNamespace

import numpy as np
import pypdfium2 as pdfium
import pytest
from conftest import FORM, packet, picture_pdf, text_pdf
from PIL import Image

from changeorder import pdf, rules
from changeorder.__main__ import main
from changeorder.pipeline import extract, from_bytes


def values(data: bytes, name: str = "x.pdf") -> dict:
    record = extract(from_bytes(data, name)).record
    return {name: entry["value"] for name, entry in record.items() if name != "needs_review"}


def test_a_printed_form_reads_like_its_text():
    assert values(text_pdf(FORM)) == values(FORM.encode(), "x.txt")


def test_a_scan_without_any_text_is_recognised():
    doc = from_bytes(picture_pdf(FORM), "scan.pdf")
    assert doc.pages[0].source == "ocr"
    assert doc.pages[0].image().size[0] > 600  # kept so that a model can look at it
    found = {name: reading.value for name, reading in rules.read(doc).fields.items()}
    assert found["project_name"] == "Harlow Creek Pump Station"
    assert (found["change_order_number"], found["date"], found["amount"], found["schedule_impact_days"]) == ("4", "2025-03-12", 12650.0, 14)


QUOTE = """\
Hollis Mechanical
QUOTE 5521
Date: February 27, 2025

Header, fabricated   $8,900.00
Crane, one day   $1,450.00
Labor   $2,300.00

Total   $12,650.00

The price is good for 30 days and delivery is two weeks after the order.
Please call with any questions about this quote.
"""


def test_a_scanned_form_in_front_of_typed_pages_is_not_skipped():
    doc = from_bytes(packet(picture_pdf(FORM), text_pdf(QUOTE)), "packet.pdf")
    assert [page.source for page in doc.pages] == ["ocr", "pdf"]
    record = extract(doc).record
    assert (record["project_name"]["value"], record["date"]["value"]) == ("Harlow Creek Pump Station", "2025-03-12")


def test_a_photo_in_a_packet_is_left_alone(capsys):
    page = io.BytesIO()
    Image.radial_gradient("L").resize((600, 800)).convert("RGB").save(page, "PDF", resolution=72)
    doc = from_bytes(packet(text_pdf(FORM), page.getvalue()), "packet.pdf")
    assert (doc.pages[1].rows, doc.problems) == ([], [])
    assert "page 2 of 2 is a photo" in capsys.readouterr().err


def test_a_scan_that_cannot_be_read_goes_to_a_person(monkeypatch):
    monkeypatch.setattr(pdf, "_ocr_engine", lambda: None)
    result = extract(from_bytes(packet(text_pdf(FORM), picture_pdf(QUOTE)), "packet.pdf"))
    assert result.record["amount"]["value"] == 12650
    assert result.record["needs_review"] is True
    assert "page 2 is a scan and could not be read" in result.reasons


@pytest.mark.parametrize("read, meant", [
    ("CHANGE ORDER No.7", "CHANGE ORDER No. 7"), ("C.O.6", "C.O. 6"), ("/s/Ann Lee", "/s/ Ann Lee"),
    ("LOT 15A.SIGNED", "LOT 15A. SIGNED"), ("May 2,2025", "May 2, 2025"), ("May 2,202510:20 AM", "May 2, 2025 10:20 AM"),
    ("$12,650.00", "$12,650.00"), ("2,025 sq ft", "2,025 sq ft"), ("SR-20.5", "SR-20.5"),
])
def test_spaces_that_recognition_loses(monkeypatch, read, meant):
    """The engine is replaced by one that has read a single line."""
    line = SimpleNamespace(boxes=[[(0, 0), (300, 0), (300, 20), (0, 20)]], txts=[read], scores=[0.99])
    monkeypatch.setattr(pdf, "_ocr_engine", lambda: lambda image: line)
    words, tilt = pdf._recognise(Image.new("RGB", (300, 20)), 1.0)
    assert (" ".join(word.text for word in words), tilt) == (meant, 0)


# A page that went through the scanner at an angle ----------------------------------------------

def slanted(degrees: float, lines: int = 6, length: float = 400) -> np.ndarray:
    """The corners of some lines of text on a page of 1000 by 1000 that is turned clockwise by so much."""
    flat = np.array([[(100, y), (100 + length, y), (100 + length, y + 20), (100, y + 20)] for y in range(100, 100 + 60 * lines, 60)], dtype=float)
    return pdf._straight(flat, -degrees, (1000, 1000))


@pytest.mark.parametrize("degrees, lines, length, tilt", [
    (2, 6, 400, 2), (-1.5, 6, 400, -1.5), (0.1, 6, 400, 0), (30, 6, 400, 0),  # nearly straight, and a drawing on its side
    (2, 3, 400, 0), (2, 6, 100, 0),                                           # too few lines, or too short ones, to tell
])
def test_the_tilt_of_a_page(degrees, lines, length, tilt):
    corners = slanted(degrees, lines, length)
    assert pdf._tilt(corners) == pytest.approx(tilt, abs=0.01)
    assert pdf._straight(corners, degrees, (1000, 1000))[0][1][1] == pytest.approx(100)


TICKED = """\
CHANGE ORDER No. 5
Project: Mill Street Garage
Contract No.: MS-1187
Date: June 3, 2025
Description: Replace the two rusted roof drains over the stair.

Contract sum:     Increase       Decrease     Amount: $8,600.00
The contract time will be     increased     decreased by 10 calendar days.



Owner                         Contractor
"""


def test_a_tilted_scan_with_boxes_and_signatures():
    ticks = "".join(
        f"0.8 w {x} {y} 9 9 re S " + (f"{x + 1.5} {y + 1.5} m {x + 7.5} {y + 7.5} l S {x + 1.5} {y + 7.5} m {x + 7.5} {y + 1.5} l S\n" if marked else "\n")
        for x, y, marked in ((124, 687, False), (205, 687, True), (189, 675, False), (264, 675, True)))
    ink = "1.3 w 210 640 m 218 657 l 224 637 l 232 654 l 240 640 l 262 641 l S\n"
    page = pdfium.PdfDocument(text_pdf(TICKED, f"{ticks}0.6 w 40 638 m 160 638 l S 202 638 m 322 638 l S\n{ink}"))[0].render(scale=170 / 72).to_pil().convert("L")
    scan = io.BytesIO()
    page.rotate(2, Image.Resampling.BICUBIC, fillcolor=255).save(scan, "PDF", resolution=170)
    doc = from_bytes(scan.getvalue(), "scan.pdf")
    assert [(s.who, s.signed) for s in doc.pages[0].signatures] == [("Owner", False), ("Contractor", True)]
    found = {name: reading.value for name, reading in rules.read(doc).fields.items()}
    assert (found["project_name"], found["amount"], found["schedule_impact_days"], found["approval_status"]) == ("Mill Street Garage", -8600, -10, "pending")


TYPED_ON_TOP = [("Mill Street Garage", 120, 734), ("$4,210.00", 220, 710)]


def test_values_typed_over_a_blank_form_are_seen():
    found = values(_type_on_top(text_pdf("CHANGE ORDER\n\nProject:\n\nAmount of this change order:\n"), TYPED_ON_TOP))
    assert (found["project_name"], found["amount"]) == ("Mill Street Garage", 4210)


def test_one_damaged_annotation_does_not_spoil_the_rest():
    data = _type_on_top(text_pdf("CHANGE ORDER\n\nProject:\n\nAmount of this change order:\n"), TYPED_ON_TOP)
    assert data.count(b"/Rect") == 2
    assert values(data[::-1].replace(b"/Rect"[::-1], b"/Rexx"[::-1], 1)[::-1])["project_name"] == "Mill Street Garage"


def test_a_page_without_a_size_is_read_from_its_picture():
    doc = from_bytes(text_pdf(FORM).replace(b"/MediaBox", b"/MediaBxx"), "x.pdf")
    assert doc.pages[0].source == "ocr"
    assert extract(doc).record["amount"]["value"] == 12650


def test_a_page_that_cannot_be_opened_is_named():
    result = extract(from_bytes(text_pdf(FORM).replace(b"/Kids [3 0 R] /Count 1", b"/Kids [3 0 R 9 0 R] /Count 2"), "x.pdf"))
    assert result.record["amount"]["value"] == 12650
    assert result.reasons == ["page 2 is damaged and could not be read"]


def test_a_broken_pdf_is_reported(tmp_path, capsys):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4 and then nothing useful")
    assert main([str(path)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("error:")


def _type_on_top(data: bytes, notes: list[tuple[str, float, float]]) -> bytes:
    """Add free text annotations, the way a PDF viewer lets people fill in a flat form."""
    raw = pdfium.raw
    form = pdfium.PdfDocument(data)
    page = form[0]
    for text, x, y in notes:
        note = raw.FPDFPage_CreateAnnot(page.raw, raw.FPDF_ANNOT_FREETEXT)
        raw.FPDFAnnot_SetRect(note, raw.FS_RECTF(x, y + 12, x + 160, y))
        look = f"BT /Helv 9 Tf 0 g 1 0 0 1 {x} {y + 2} Tm ({text}) Tj ET\0".encode("utf-16-le")
        raw.FPDFAnnot_SetAP(note, raw.FPDF_ANNOT_APPEARANCEMODE_NORMAL, ctypes.cast(look, ctypes.POINTER(ctypes.c_ushort)))
        raw.FPDFPage_CloseAnnot(note)
    out = io.BytesIO()
    form.save(out)
    return out.getvalue()
