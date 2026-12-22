"""Signature lines: which ones count, whom they are for and whether there is ink on them."""

from __future__ import annotations

import io

import pypdfium2 as pdfium
import pytest
from conftest import text_pdf

from changeorder.pipeline import extract, from_bytes

TOP = """\
CHANGE ORDER No. 5
Project: Mill Street Garage
Contract No.: MS-1187
Date: June 3, 2025
Requested by: Dana Whitlock
Description: Replace the two rusted roof drains over the stair.
Amount of this change order: $8,600.00
Contract time: add 3 days
"""


def line(row: int, column: int, length: int) -> str:
    """A ruled line under the text of this row."""
    y = 758 - 12 * row
    return f"0.6 w 0 0 0 RG {40 + 5.4 * column} {y} m {40 + 5.4 * (column + length)} {y} l S\n"


def ink(row: int, column: int) -> str:
    """Something like a signature, sitting on the line of this row."""
    x, y = 40 + 5.4 * column, 760 - 12 * row
    strokes = [(0, 0), (8, 17), (14, -3), (22, 14), (30, 0), (38, 12), (50, 1), (72, 6)]
    return "1.3 w 0 0 0.6 RG " + " ".join(f"{x + dx} {y + dy} {'l' if i else 'm'}" for i, (dx, dy) in enumerate(strokes)) + " S\n"


def read(text: str, *drawing: str) -> tuple[list[tuple[str, bool]], str | None]:
    doc = from_bytes(text_pdf(text, "".join(drawing)), "x.pdf")
    return [(s.who, s.signed) for s in doc.pages[0].signatures], extract(doc).record["approval_status"]["value"]


# Two parties with "By:" beside a line that is typed as underscores.
TYPED = TOP + """

Owner: City of Alder                    Contractor: Marlow Paving, Inc.


By: ______________________              By: ______________________
"""


@pytest.mark.parametrize("columns, status", [((), "pending"), ((5,), "pending"), ((45,), "pending"), ((5, 45), "approved")])
def test_by_beside_a_line(columns, status):
    found, said = read(TYPED, *(ink(13, column) for column in columns))
    assert [signed for _, signed in found] == [5 in columns, 45 in columns]
    assert said == status


# Three blocks side by side. Only the names on the right sign on the upper lines.
BLOCKS = TOP + """
Recommended:              Accepted:                 Approved:



Engineer                  Contractor                Ann Lee, District 1


Address                   Address                   Ben Ortiz, District 2



By:                       By:
"""
RULES = [line(12, column, 20) for column in (0, 26, 52)] + [line(15, column, 20) for column in (0, 26, 52)] + [line(20, 4, 16), line(20, 30, 16)]


def test_a_name_under_a_line_is_a_place_to_sign():
    found, status = read(BLOCKS, *RULES)
    assert found == [("Ann Lee, District 1", False), ("Ben Ortiz, District 2", False), ("Engineer", False), ("Contractor", False)]
    assert status == "pending"


def test_the_approval_lines_have_to_be_signed_as_well():
    both = [ink(20, 5), ink(20, 31)]
    found, status = read(BLOCKS, *RULES, *both)
    assert dict(found) == {"Engineer": True, "Contractor": True, "Ann Lee, District 1": False, "Ben Ortiz, District 2": False}
    assert status == "pending"
    assert read(BLOCKS, *RULES, *both, ink(12, 53), ink(15, 53))[1] == "approved"


def note(text: str, *drawing: str) -> str:
    """What the explanation says about the signature lines."""
    return extract(from_bytes(text_pdf(text, "".join(drawing)), "x.pdf")).quotes["approval_status"]


def test_the_notes_name_the_empty_lines_but_no_person():
    assert note(BLOCKS, *RULES, ink(20, 5), ink(20, 31), ink(12, 53)) == "3 of 4 signature lines are signed, still empty: District 2"
    names, rules = "\n\n\n\nAnn Lee                   Bo Diaz\n", [line(13, 0, 22), line(13, 26, 22)]
    assert note(TOP + "\n\n" + names, *rules) == "0 of 2 signature lines are signed, still empty: signature line 1; signature line 2"
    assert note(TOP + "\n\nOWNER                     CONTRACTOR" + names, *rules) == "0 of 2 signature lines are signed, still empty: OWNER; CONTRACTOR"


@pytest.mark.parametrize("under, party", [
    ("CHAIR, COUNTY BOARD", "CHAIR, COUNTY BOARD"),
    ("For the Owner, Alder Valley District", "Owner, Alder Valley District"),
    ("Authorized signature, Marlow Paving, Inc.", "Marlow Paving, Inc."),
])
def test_a_role_with_its_body_under_a_line(under, party):
    text = TOP + f"\n\n\n{under}\n"
    assert note(text, line(10, 0, 30)) == f"0 of 1 signature lines are signed, still empty: {party}"


def test_a_sentence_under_a_rule_is_no_place_to_sign():
    text = TOP + "\n\n\nOwner, before the work starts, pays the first half.\n"
    assert read(text, line(10, 0, 60))[0] == []


# The headings stand over the lines, and all that is printed under them is what to write there.
THREE = TOP + """

Project Manager, Capital Projects     Contractor                Director, Capital Projects



Name / Date                           Name / Date               Name / Date
"""


def test_name_and_date_under_every_line():
    rules = [line(12, column, 20) for column in (0, 38, 64)]
    assert note(THREE, *rules) == "0 of 3 signature lines are signed, still empty: Project Manager; Contractor; Director"
    assert read(THREE, *rules, *(ink(12, column) for column in (1, 39, 65)))[1] == "approved"


# The word stands in the middle under its line, between lines for other things.
CAPTIONS = TOP + """


Owner


     Name and title                 Signature               Date


Contractor


     Name and title                 Signature               Date
"""


def test_a_caption_in_the_middle_under_a_line():
    rules = [line(row, column, length) for row in (13, 19) for column, length in ((0, 24), (28, 24), (55, 10))]
    assert [s for _, s in read(CAPTIONS, *rules)[0]] == [False, False]
    assert read(CAPTIONS, *rules, ink(13, 30))[0][0][1] is True
    assert read(CAPTIONS, *rules, ink(13, 2), ink(19, 2))[1] == "pending"  # only the names are filled in
    assert read(CAPTIONS, *rules, ink(13, 30), ink(19, 30))[1] == "approved"


# A ruled table with a row for every party. The place to sign is a cell and no line.
TABLE = TOP + """
Party                Signature                    Date

Owner

Contractor

Architect
"""


def grid(top: int, rows: int, columns: tuple[int, ...]) -> str:
    """The lines of a table from this row of text on, two rows of text to each row of the table."""
    x, y = [38 + 5.4 * column for column in columns], [757 - 12 * top - 24 * row for row in range(rows + 1)]
    return "0.8 w 0 G " + " ".join([f"{x[0]} {v} m {x[-1]} {v} l S" for v in y] + [f"{v} {y[0]} m {v} {y[-1]} l S" for v in x]) + "\n"


@pytest.mark.parametrize("signed, status", [((), "pending"), (("Owner",), "pending"), (("Owner", "Contractor", "Architect"), "approved")])
def test_a_table_with_a_column_for_signatures(signed, status):
    rows = {"Owner": 11, "Contractor": 13, "Architect": 15}
    found = read(TABLE, grid(8, 4, (0, 20, 48, 62)), *(ink(rows[who], 24) for who in signed))
    assert found == ([(who, who in signed) for who in rows], status)


def test_a_line_for_approvals_that_may_not_be_needed():
    text = TOP + "\n\nOwner                     Contractor                OTHER APPROVAL WHEN REQUIRED\n\n\nSignature                 Signature                 Signature\n"
    rules = [line(12, column, 20) for column in (0, 26, 52)]
    assert read(text, *rules, ink(12, 1), ink(12, 27))[1] == "approved"


@pytest.mark.parametrize("pattern", ["[6 3] 0 d", "[3 3] 0 d", "[1.2 2.4] 0 d", "[0.5 1.5] 0 d"])
def test_dashed_and_dotted_lines(pattern):
    text = TOP + "\n\n\nOwner                     Contractor\n"
    rules = [f"q {pattern} " + line(10, column, 22).rstrip() + " Q\n" for column in (0, 26)]
    assert read(text, *rules) == ([("Owner", False), ("Contractor", False)], "pending")
    assert read(text, *rules, ink(10, 1), ink(10, 27))[1] == "approved"


def test_a_line_in_pieces():
    """Three dashes with even gaps are one line, and so are two halves that meet."""
    text = TOP + "\n\n\nOwner                     Contractor\n"
    dashes = "0.6 w 0 0 0 RG " + "".join(f"{x} 638 m {x + 24} 638 l S\n" for x in (40, 76, 112))
    halves = "0.6 w 0 0 0 RG 180.4 638 m 220 638 l S\n221.5 638 m 300 638 l S\n"
    assert read(text, dashes, halves) == ([("Owner", False), ("Contractor", False)], "pending")
    assert read(text, dashes, halves, ink(10, 1), ink(10, 27))[1] == "approved"


def test_a_witness_and_a_notary_approve_nothing():
    text = TOP + "\n\n\nOwner                     Contractor                Witness signature\n\n\n\nNotary Public             Signature of witness\n"
    rules = [line(10, column, 20) for column in (0, 26, 52)] + [line(14, column, 20) for column in (0, 26)]
    assert read(text, *rules, ink(10, 1), ink(10, 27)) == ([("Owner", True), ("Contractor", True)], "approved")


def test_a_line_that_needs_no_signature():
    text = TOP + "\n\nN/A\nArchitect                 Owner                     Contractor\n"
    rules = [line(10, column, 20) for column in (0, 26, 52)]
    assert read(text, *rules, ink(10, 27), ink(10, 53)) == ([("Owner", True), ("Contractor", True)], "approved")


def test_one_line_for_the_signature_and_the_date():
    text = TOP + "\n\n\nOwner signature               Date\n"
    assert read(text, line(10, 0, 45), ink(10, 31)) == ([("Owner signature", False)], "pending")  # only the date is filled in
    assert read(text, line(10, 0, 45), ink(10, 1), ink(10, 31)) == ([("Owner signature", True)], "approved")


def test_the_edge_of_a_box_is_not_a_line_to_sign_on():
    text = TOP + "\n\nContractor\nMarlow Paving, Inc.\n"
    box = "0.8 w 30 645 m 400 645 l 400 590 l 30 590 l s\n"
    assert read(text, box)[0] == []


def test_a_typed_signature_on_the_line():
    text = TOP + "\n\n/s/ Ann Lee               /s/ Bo Diaz\nOwner                     Contractor\n"
    assert read(text, line(10, 0, 20), line(10, 26, 20)) == ([("Owner", True), ("Contractor", True)], "approved")


def test_the_contractor_alone_cannot_approve():
    text = TOP + "\n\n\nContractor\n"
    assert read(text, line(10, 0, 24), ink(10, 1)) == ([("Contractor", True)], None)


def scanned(text: str, *drawing: str):
    """The page as a picture, so that both the words and the ink come out of the scan."""
    page = pdfium.PdfDocument(text_pdf(text, "".join(drawing)))[0].render(scale=170 / 72).to_pil().convert("RGB")
    scan = io.BytesIO()
    page.save(scan, "PDF", resolution=170)
    doc = from_bytes(scan.getvalue(), "scan.pdf")
    assert doc.pages[0].source == "ocr"
    return doc


def test_ink_on_a_scan():
    doc = scanned(BLOCKS, *RULES, ink(20, 5), ink(20, 31), ink(12, 53))
    assert [s.signed for s in doc.pages[0].signatures] == [True, False, True, True]
    assert extract(doc).record["approval_status"]["value"] == "pending"


def test_a_line_left_open_on_a_scan_is_an_empty_field():
    """Character recognition passes over an empty line, and then the field would take the next thing it finds."""
    text = TOP.replace("Requested by: Dana Whitlock", "Requested by:") + "\n\nOwner                     Contractor\n"
    doc = scanned(text, line(4, 14, 30), line(9, 0, 22), line(9, 26, 22))
    assert "____" in doc.pages[0].text
    record = extract(doc).record
    assert record["requested_by"]["value"] is None
    assert record["description"]["value"].startswith("Replace the two rusted roof drains")
