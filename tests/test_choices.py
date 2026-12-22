"""A form that offers an increase and a decrease, or approved and denied, and the ways in which people mark one of them."""

from __future__ import annotations

import pytest
from conftest import made_up_counts

from changeorder import rules
from changeorder.layout import from_text
from changeorder.pipeline import extract
from changeorder.wording import options, ticked

TOP = """\
CHANGE ORDER No. 5
Project: Mill Street Garage
Contract No.: MS-1187
Date: June 3, 2025
Description: Replace the two rusted roof drains.
"""
PRICE = "it is not marked whether the price goes up or down"
TIME = "it is not marked whether the time gets longer or shorter"


def read(form: str) -> tuple:
    fields = rules.read(from_text(TOP + form)).fields
    return tuple(fields[name].value for name in ("amount", "schedule_impact_days", "approval_status"))


def says(form: str) -> list[str]:
    return extract(from_text(TOP + form), counts=made_up_counts()).reasons


# Forms of a mark ----------------------------------------------------------------------------------

FRONT = """\
Contract sum:   {0} Increase   {1} Decrease   Amount: $8,600.00
The contract time will be {0} increased {1} decreased by 10 calendar days.
Status:   {0} Approved   {1} Denied
"""
BEHIND = """\
Contract sum:   Increase {0}   Decrease {1}   Amount: $8,600.00
The contract time will be increased {0} decreased {1} by 10 calendar days.
Status:   Approved {0}   Denied {1}
"""


@pytest.mark.parametrize("form", [FRONT, BEHIND])
@pytest.mark.parametrize("empty, marked", [
    ("[ ]", "[X]"), ("[]", "[x]"), ("( )", "(X)"), ("(_)", "(X)"), ("[_]", "[X]"), ("( )", "(*)"), ("[ ]", "[\u2713]"), ("\u2610", "\u2612"), ("\u25a1", "\u2714"), ("___", "_X_"), ("____", "__x__"),
])
def test_the_mark_decides(form, empty, marked):
    assert read(form.format(empty, marked)) == (-8600, -10, "rejected")
    assert read(form.format(marked, empty)) == (8600, 10, "approved")
    assert says(form.format(empty, marked)) == []


def test_circles_are_a_choice_only_in_two_kinds():
    assert options("Status:   \u25cb Approved   \u25cf Denied") == ("Status:   ", [(False, "Approved"), (True, "Denied")])
    assert options("\u25cf Approved drawings are attached") == ("\u25cf Approved drawings are attached", [])


@pytest.mark.parametrize("line, status", [
    ("Approved? Yes ____ No _X_ Date: 6/3/2025", "rejected"), ("Approved? Yes _X_ No ____ Date: 6/3/2025", "approved"), ("Approved? Yes [ ] No [X] Date: 6/3/2025", "rejected"),
    ("Approved ___   Denied _X_", "rejected"), ("Approved _X_   Denied ___", "approved"),
    ("Status:   Approved   \u2713 Denied", "rejected"), ("Status:   Approved \u2713   Denied", "approved"),  # nothing is printed for the one that is not marked
    ("This change order is approved [ ] as submitted [X] as noted.", "approved"),
])
def test_boxes_around_an_answer(line, status):
    assert read(line + "\n")[2] == status


def test_a_mark_halfway_between_two_answers():
    assert "approval_status is uncertain" in " ".join(extract(from_text(TOP + "Amount: $8,600.00\nStatus: Approved \u2713 Denied\n")).reasons)


@pytest.mark.parametrize("line", ["Owner: ______________ Approved ______________", "By: __X__________________   Date: ____________", "Add ________ outlets in room 214", "(add) (deduct)", "Yes, no change"])
def test_ruled_lines_that_are_no_boxes(line):
    assert options(line) == (line, []) and ticked(line) == line


# No mark that can be read --------------------------------------------------------------------------

@pytest.mark.parametrize("line, reason", [
    ("[ ] Increase   [ ] Decrease   Amount: $8,600.00", PRICE),
    ("[ ] Decrease   [ ] Increase\nAmount: $8,600.00", PRICE),
    ("Increase   X Decrease   Amount: $8,600.00", PRICE),
    ("Increase   Decrease X   Amount: $8,600.00", PRICE),
    ("\u25cb Increase   \u25cf Decrease   Amount: $8,600.00", PRICE),
    ("{ } Increase   {X} Decrease   Amount: $8,600.00", PRICE),
    ("The contract sum will be [ ] increased [ ] decreased by $8,600.00.", "no amount was found"),
    ("Amount: $8,600.00\nContract time:   [ ] increase   [ ] decrease   10 days", TIME),
    ("Amount: $8,600.00\nThe contract time will be increased X decreased by 10 days.", TIME),
    ("Amount: $8,600.00\nThe contract time will be [ ] increased [ ] decreased by 10 days.", TIME),
])
def test_a_choice_that_nobody_can_see(line, reason):
    assert says(line + "\n") == [reason]


@pytest.mark.parametrize("line", [
    "[X] Increase   [ ] Decrease   Amount: $8,600.00",
    "(   ) Increase   ( X ) Decrease   Amount: $8,600.00",
    "Add/Deduct: $8,600.00",
    "Net increase / decrease   $8,600.00",
    "Increase: $8,600.00   Decrease: ________",
    "Item          Add          Deduct\nRoof drains   $8,600.00\nTotal         $8,600.00",
    "Amount: $8,600.00\nThe contract sum may be increased or decreased by a change order only.",
    "Amount: $8,600.00\nThe Contract Time will be (increased) (decreased) (unchanged) by (4) days.",  # somebody strikes out two, which plain text does not show
    "Amount: $8,600.00\nContract time:   [ ] increase   [ ] decrease   [X] unchanged",
    "[ ] Increase   [ ] Decrease   [X] No change in price",
])
def test_nothing_to_ask_about(line):
    assert says(line + "\n") == []


def test_a_long_line_of_underscores_is_read_quickly():
    from time import perf_counter
    start = perf_counter()
    for line in ("_" * 5000, "increase " + "_" * 4900, "___ increase " * 380, "_x" * 2500, "( " * 2500):
        ticked(line)
    assert perf_counter() - start < 1
