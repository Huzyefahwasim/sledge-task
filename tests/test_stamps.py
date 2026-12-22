"""Stamps and watermarks that run across a page."""

from __future__ import annotations

import ctypes
import io
import math

import pypdfium2 as pdfium
import pytest
from conftest import FORM, text_pdf

from changeorder import rules
from changeorder.pipeline import from_bytes


def stamp(text: str, x: float, y: float, size: float, degrees: float, grey: float = 0) -> str:
    """Large letters from this point on, turned by some degrees."""
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return f"q {grey} g BT /F1 {size} Tf {cos:.4f} {sin:.4f} {-sin:.4f} {cos:.4f} {x} {y} Tm ({text}) Tj ET Q\n"


def read(data: bytes) -> dict:
    return {name: reading.value for name, reading in rules.read(from_bytes(data, "x.pdf")).fields.items()}


PLAIN = read(text_pdf(FORM))


SLANTED, LEVEL, UP_THE_SIDE = (100, 520, 70, 25), (90, 640, 70, 0), (560, 250, 60, 90)


@pytest.mark.parametrize("text, status, place", [
    ("VOID", "void", SLANTED), ("VOID", "void", LEVEL), ("VOID", "void", UP_THE_SIDE), ("REJECTED", "rejected", SLANTED), ("REJECTED", "rejected", LEVEL), ("DRAFT", "pending", LEVEL), ("COPY", "pending", SLANTED),
])
def test_a_stamp_does_not_mix_with_the_lines_under_it(text, status, place):
    assert PLAIN["approval_status"] == "pending"
    assert read(text_pdf(FORM, stamp(text, *place))) == PLAIN | {"approval_status": status}


def test_the_lines_of_a_stamp_stay_apart():
    rows = from_bytes(text_pdf(FORM, stamp("RECEIVED", 330, 700, 20, 12) + stamp("JUN 9 2025", 336, 676, 20, 12)), "x.pdf").rows
    assert [row.text for row in rows[-2:]] == ["RECEIVED", "JUN 9 2025"]


# The letters cross both signature lines at the foot of the form.
ACROSS = [(80, 380, 120, 45), (100, 440, 110, 20)]
INK = [(0, 0), (8, 17), (14, -3), (22, 14), (30, 0), (38, 12), (50, 1), (72, 6)]


def signed(row: int) -> str:
    y = 760 - 12 * row
    return "1.3 w 0 0 0.6 RG " + " ".join(f"{110 + dx} {y + dy} {'l' if i else 'm'}" for i, (dx, dy) in enumerate(INK)) + " S\n"


@pytest.mark.parametrize("text, place", [("COPY", ACROSS[0]), ("SAMPLE", ACROSS[1])])
def test_a_watermark_is_no_signature(text, place):
    assert read(text_pdf(FORM, stamp(text, *place))) == PLAIN


def test_a_signature_under_a_watermark_still_counts():
    lines = [n for n, line in enumerate(FORM.split("\n")) if "____ " in line]
    both = "".join(signed(row) for row in lines)
    assert read(text_pdf(FORM, both))["approval_status"] == read(text_pdf(FORM, both + stamp("COPY", *ACROSS[0])))["approval_status"] == "approved"


def test_a_watermark_added_as_an_annotation():
    pdf = pdfium.PdfDocument(text_pdf(FORM))
    raw, page = pdfium.raw, pdf[0]
    note = raw.FPDFPage_CreateAnnot(page.raw, raw.FPDF_ANNOT_STAMP)
    raw.FPDFAnnot_SetRect(note, raw.FS_RECTF(20, 780, 600, 20))
    look = f"{stamp('SAMPLE', *ACROSS[0]).replace('/F1', '/Helv')}\0".encode("utf-16-le")
    raw.FPDFAnnot_SetAP(note, raw.FPDF_ANNOT_APPEARANCEMODE_NORMAL, ctypes.cast(look, ctypes.POINTER(ctypes.c_ushort)))
    raw.FPDFPage_CloseAnnot(note)
    out = io.BytesIO()
    pdf.save(out)
    doc = from_bytes(out.getvalue(), "x.pdf")
    assert "SAMPLE" in doc.rows[-1].text
    assert [s.signed for s in doc.pages[0].signatures] == [False, False]


def test_the_picture_for_a_model_still_shows_the_stamp():
    plain, stamped = (from_bytes(text_pdf(FORM, drawing), "x.pdf").pages[0].image().convert("L") for drawing in ("", stamp("COPY", *ACROSS[0])))
    assert sum(stamped.histogram()[:100]) > 1.5 * sum(plain.histogram()[:100])
