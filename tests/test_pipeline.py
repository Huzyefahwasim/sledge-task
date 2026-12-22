"""From the bytes of a file to the record: encodings, the confidence that sends a document to a person, and where a value came from."""

from __future__ import annotations

import pytest
from conftest import FORM, made_up_counts, packet, text_pdf

from changeorder.fields import FIELDS
from changeorder.layout import Unreadable, from_text
from changeorder.pipeline import REVIEW_BELOW, extract, from_bytes

# The confidence that is still good enough -------------------------------------------------------


@pytest.mark.parametrize("share, reasons", [(0.74, ["amount is uncertain (0.74): answers of this kind are often wrong"]), (0.75, []), (0.76, [])])
def test_the_confidence_below_which_a_person_looks(share, reasons):
    result = extract(from_text(FORM), counts=made_up_counts(amount=share))
    assert result.record["amount"] == {"value": 12650, "confidence": share}
    assert (result.reasons, result.record["needs_review"]) == (reasons, bool(reasons))
    assert REVIEW_BELOW == 0.75


@pytest.mark.parametrize("name", FIELDS)
def test_every_field_can_ask_for_a_person(name):
    result = extract(from_text(FORM), counts=made_up_counts(**{name: 0.74}))
    assert [reason.partition(" is uncertain (0.74): ")[0] for reason in result.reasons] == [name]
    assert result.record["needs_review"] is True


def test_the_number_that_is_printed_is_the_one_that_counts():
    """0.746 is shown as 0.75, so it passes, and nobody has to wonder about a 0.75 that did not."""
    result = extract(from_text(FORM), counts=made_up_counts(amount=0.746, date=0.744))
    assert (result.record["amount"]["confidence"], result.record["date"]["confidence"]) == (0.75, 0.74)
    assert [reason.partition(" ")[0] for reason in result.reasons] == ["date"]


def test_a_value_that_is_missing_is_as_sure_as_the_counts_say():
    text = FORM.replace("Contract time will be increased by 14 calendar days.\n", "")
    assert extract(from_text(text), counts=made_up_counts(schedule_impact_days=0.76)).record["needs_review"] is False
    assert extract(from_text(text), counts=made_up_counts(schedule_impact_days=0.74)).reasons == ["schedule_impact_days is uncertain (0.74): the document does not mention it"]


# Where a value came from ------------------------------------------------------------------------

def test_the_line_a_value_came_from():
    assert extract(from_text(FORM)).quotes["amount"] == "This change order will add   $12,650.00"
    cover = "Hollis Mechanical\n418 Elevator Road\n\nPlease find the change order for the pump station on the next page.\n"
    assert extract(from_bytes(packet(text_pdf(cover), text_pdf(FORM)), "x.pdf")).quotes["amount"] == "page 2, This change order will add   $12,650.00"


def test_nothing_to_read():
    result = extract(from_text(" \n\n"))
    assert result.reasons[0] == "no text could be read from the document"
    assert not any(result.quotes.values())


# Text files -------------------------------------------------------------------------------------

ACCENTS = "CHANGE ORDER No. 9\nProject: Caf\u00e9 Montr\u00e9al \u2013 \u201cLe Quai\u201d\nDate: June 3, 2025\nAmount: \u00a3900.00\n"


@pytest.mark.parametrize("encoding, mark", [("utf-8", b""), ("utf-8", b"\xef\xbb\xbf"), ("cp1252", b""), ("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")])
@pytest.mark.parametrize("ends", ["\n", "\r\n", "\r"])
def test_encodings_and_line_ends(encoding, mark, ends):
    record = extract(from_bytes(mark + ACCENTS.replace("\n", ends).encode(encoding), "x.txt")).record
    assert record["project_name"]["value"] == "Caf\u00e9 Montr\u00e9al \u2013 \u201cLe Quai\u201d"
    assert (record["change_order_number"]["value"], record["date"]["value"], record["amount"]["value"]) == ("9", "2025-06-03", 900)


@pytest.mark.parametrize("data", [ACCENTS.encode("utf-16-le"), b"\x00" * 300, bytes(range(256)) * 4, b"{\\rtf1" + b"\x01\x02\x03" * 40])
def test_what_is_no_text(data):
    with pytest.raises(Unreadable, match="x.txt is not a PDF or a text file. Save it as a PDF first"):
        from_bytes(data, "x.txt")


def test_a_pdf_is_known_by_its_first_bytes_and_not_by_its_name():
    assert extract(from_bytes(text_pdf(FORM), "scan.txt")).record["amount"]["value"] == 12650
