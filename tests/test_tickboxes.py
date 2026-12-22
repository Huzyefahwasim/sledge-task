"""Tick boxes that are drawn on a page and not typed."""

from __future__ import annotations

import pytest
from conftest import text_pdf
from PIL import Image, ImageDraw

from changeorder import rules
from changeorder.layout import Word, from_text
from changeorder.pipeline import from_bytes
from changeorder.tickboxes import add_tick_boxes, drawn_boxes, stands_in_a_word

MARKS = {  # what people put into a box, drawn in a square of 8 points
    "nothing": "", "cross": "1.5 1.5 m 6.5 6.5 l S 1.5 6.5 m 6.5 1.5 l S", "tick": "1.5 4 m 3 1.5 l 7 7 l S", "filled": "1.5 1.5 5 5 re f", "cross over the edge": "-3 -3 m 11 12 l S -2 11 m 11 -2 l S",
}


def box(row: int, column: float, mark: str = "nothing") -> str:
    """A square in front of the letter in this row and column."""
    return f"q 1 0 0 1 {40 + 5.4 * column} {759 - 12 * row} cm 0.8 w 0 0 8 8 re S 1.1 w {MARKS[mark]} Q\n"


def lines(text: str, *drawing: str) -> list[str]:
    return [row.text for row in from_bytes(text_pdf(text, "".join(drawing)), "x.pdf").rows]


FORM = """\
CHANGE ORDER No. 5
Project: Mill Street Garage
Description: Replace the two rusted roof drains over the stair.

Contract sum:     Increase       Decrease     Amount: $8,600.00
The contract time will be     increased     decreased by 10 calendar days.
Status:     Approved       Denied"""
BOXES = [(4, 16, 31), (5, 27.6, 41.8), (6, 10, 25)]  # row, and the columns of the box on the left and on the right


@pytest.mark.parametrize("marked, expected", [("left", (8600, 10, "approved")), ("right", (-8600, -10, "rejected")), ("none", (8600, 10, "pending"))])
def test_a_form_with_drawn_boxes(marked, expected):
    drawing = [box(row, column, "cross" if side == marked else "nothing") for row, *columns in BOXES for side, column in zip(("left", "right"), columns)]
    fields = rules.read(from_bytes(text_pdf(FORM, "".join(drawing)), "x.pdf")).fields
    assert tuple(fields[name].value for name in ("amount", "schedule_impact_days", "approval_status")) == expected


def test_everything_that_people_put_into_a_box():
    text = "\n".join(["     Approved       Denied"] * len(MARKS))
    found = lines(text, *(box(row, 3, mark) + box(row, 18) for row, mark in enumerate(MARKS)))
    assert found == ["[ ] Approved   [ ] Denied"] + ["[X] Approved   [ ] Denied"] * (len(MARKS) - 1)


def test_what_is_no_tick_box():
    text = "Item      7      of the plan\n\nQty   Price\n1     $4,300.00\n2     $8,600.00\n\nO D Q 0 o\n\nThe owner approved it."
    table = "0.8 w " + "".join(f"{36 + 34 * c} {731 - 12 * r - 4} 34 12 re S\n" for r in range(3) for c in range(2))
    small = "0.8 w " + "".join(f"{300 + 12 * c} {700 - 12 * r} 12 12 re S\n" for r in range(3) for c in range(4))  # squared paper
    frame = "0.8 w 88 757 12 12 re S\n"                                                                          # around the 7
    assert lines(text, table, small, frame, box(5, 40), box(12, 10)) == lines(text)                                 # and two boxes without a word


def test_a_box_that_is_printed_as_text_is_not_added_again():
    assert lines("[ ]  Approved       [X]  Denied", box(0, 0.7), box(0, 20.7)) == ["[ ]   Approved   [X]   Denied"]
    assert lines(" X  Approved            Denied", box(0, 0.8), box(0, 20)) == ["[X]   Approved   [ ]   Denied"]  # a typed mark in a drawn box


def picture(*sizes: float) -> tuple[Image.Image, float]:
    """Empty boxes of these sizes in points, one below the other, and the points of a pixel."""
    page, scale = Image.new("RGB", (400, 900), "white"), 72 / 110
    for n, size in enumerate(sizes):
        ImageDraw.Draw(page).rectangle((60, 40 + 60 * n, 60 + round(size / scale) - 1, 40 + 60 * n + round(size / scale) - 1), outline="black")
    return page, scale


@pytest.mark.parametrize("scanned, smallest", [(False, 5.5), (True, 7)])
def test_the_size_of_a_box(scanned, smallest):
    sizes = [4, 5.5, 7, 8, 11, 14, 17, 40]
    twice = [size for size in sizes for _ in range(2)]
    found = {round(word.x1 - word.x0, 1) for word, _ in drawn_boxes(*picture(*twice), scanned=scanned)}
    assert len(found) == len([size for size in sizes if smallest <= size <= 14])
    assert min(found) == pytest.approx(smallest, abs=1) and max(found) == pytest.approx(14, abs=1)


def test_one_box_alone_on_a_scan_may_be_a_smudge():
    assert len(drawn_boxes(*picture(9))) == 1
    assert drawn_boxes(*picture(9), scanned=True) == []
    assert drawn_boxes(*picture(9, 12), scanned=True) == []  # nor two that are not alike
    assert len(drawn_boxes(*picture(9, 9), scanned=True)) == 2


# On a scan, where the words are only as good as the recognition ----------------------------------

def word(text: str, x0: float, top: float = 100) -> Word:
    return Word(text, x0, x0 + 5.4 * len(text), top, top + 9)


def square(x0: float, top: float = 100) -> Word:
    return Word("", x0, x0 + 9, top, top + 9)


def texts(words: list[Word]) -> list[str]:
    return [w.text for w in sorted(words, key=lambda w: w.x0)]


def test_boxes_on_a_scan_stand_beside_a_choice():
    pair = [(square(40), True), (square(140), False)]
    assert texts(add_tick_boxes([word("Approved", 53), word("Denied", 153)], pair, scanned=True)) == ["[X]", "Approved", "[ ]", "Denied"]
    names = [word("Hollis", 53), word("Marlow", 153)]
    assert add_tick_boxes(names, pair, scanned=True) == names
    assert texts(add_tick_boxes(names, pair)) == ["[X]", "Hollis", "[ ]", "Marlow"]  # a drawn one can be trusted beside any word


@pytest.mark.parametrize("read", ["\u53e3", "O", "D", "\u25a1", "0"])
def test_the_letter_that_recognition_makes_of_a_box_goes_away(read):
    found = [(square(40), False), (square(140), True)]
    alone = [word(read, 41), word("Approved", 53), word(read, 141), word("Denied", 153)]
    assert texts(add_tick_boxes(alone, found, scanned=True)) == ["[ ]", "Approved", "[X]", "Denied"]
    joined = [Word(read + "Approved", 41, 96, 100, 109), Word(read + "Denied", 141, 186, 100, 109)]
    assert texts(add_tick_boxes(joined, found, scanned=True)) == ["[ ]", "Approved", "[X]", "Denied"]


def test_a_letter_that_looks_like_a_box_stays():
    pair = [(square(41), False), (square(141), False)]
    words = [word("OWNER", 41), word("Denied", 153), word("OWNER", 141)]
    assert add_tick_boxes(words, pair, scanned=True) == words


def test_a_box_that_was_read_as_a_part_of_a_word():
    words = [Word("Approved0Denied", 40, 130, 100, 109)]
    assert stands_in_a_word(square(85), words)
    assert not stands_in_a_word(square(132), words) and not stands_in_a_word(square(85, top=130), words)


# Both boxes ticked -----------------------------------------------------------------------------

@pytest.mark.parametrize("line", ["Status:   [X] Approved   [X] Denied", "[x] Rejected   [x] Accepted"])
def test_two_different_marks_are_for_a_person_to_judge(line):
    assert rules.read(from_text(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n{line}\n")).fields["approval_status"].evidence == "contested"
