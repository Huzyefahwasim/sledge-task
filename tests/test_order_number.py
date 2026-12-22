"""The number of the change order, among streets, firms, earlier change orders and counts of things."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.layout import from_text

FORM = """\
CHANGE ORDER
Project: Mill Street Garage
Contract No.: MS-1187
Date: June 3, 2025
Description: Replace the two rusted roof drains.
"""


def number(text: str) -> str | None:
    return rules.read(from_text(text + "\n")).fields["change_order_number"].value


@pytest.mark.parametrize("title, own", [
    ("CHANGE ORDER NO. 5", "5"), ("CHANGE ORDER 5", "5"), ("Change Order #5", "5"), ("CHANGE ORDER NUMBER FIVE", "5"), ("CHANGE ORDER                         No. 5", "5"), ("MILL STREET GARAGE - CHANGE ORDER 5", "5"),
    ("MILL STREET GARAGE CO 5", "5"), ("Contract Modification No. 5", "5"), ("AMENDMENT NO. 5", "5"), ("SUPPLEMENTAL AGREEMENT NO. 6", "6"), ("SUPPLEMENTAL AGREEMENT\nNo. 6", "6"), ("Supplemental Agreement No.: 6", "6"),
    ("CHANGE ORDER NO. 005", "5"), ("CHANGE ORDER NO. 5R1", "5R1"), ("CHANGE ORDER NO. 5 REV. 1", "5 REV. 1"), ("CHANGE ORDER NO. 5A", "5A"),
])
def test_the_number_in_the_title(title, own):
    assert number(f"{title}\nProject: Mill Street Garage\nDate: June 3, 2025") == own


@pytest.mark.parametrize("printed, own", [
    ("PCO 014", "PCO 014"), ("PCO-014", "PCO-014"), ("PCO No. 014", "PCO 014"), ("PCO No.: 014", "PCO 014"), ("COR # 14", "COR 14"), ("COR-14", "COR-14"), ("VO 3", "VO 3"), ("RCO 7", "RCO 7"), ("CCD 2", "CCD 2"), ("EWO 9", "EWO 9"),
    ("CO 005", "5"), ("CO-005", "5"), ("CO No. 5", "5"),  # CO only says that it is a change order
])
def test_a_prefix_stays_when_it_names_the_kind(printed, own):
    assert number(f"{FORM}Number: {printed}") == own


@pytest.mark.parametrize("title", ["WORK ORDER", "EXTRA WORK ORDER"])
@pytest.mark.parametrize("line", ["Work Order No. 009", "Work Order No.: 9", "Work Order No.     9", "Work Order No.\n9"])
def test_a_form_that_calls_its_change_orders_work_orders(title, line):
    assert number(f"{title}\n{line}\nProject: Mill Street Garage") == "9"
    assert number(FORM + line) is None
    assert number(f"{FORM}Change Order No.: 5\n{line}") == "5"


@pytest.mark.parametrize("line", [
    "Contractor: Hollis Mechanical, 12 Quarry Road, Dunmore, CO 80899", "Dunmore CO 80899-1204", "Tallgrass Roofing Co. 418 Elevator Road", "TALLGRASS ROOFING CO. 418 ELEVATOR ROAD", "Hollis Mechanical Co 418 Elevator Road",
    "HOLLIS & SONS CO 12 Quarry Rd. Suite 5", "Hollis Mechanical Co. (303) 555-0142",
    "Purchase Order No. 4471", "Delivery order 17", "Sheet 1 of 2", "Page 1", "Item 12",
    "Change 4 receptacles in the lobby.", "ADD 2 OUTLETS IN THE LOBBY", "Move 3 doors on the first floor", "2 outlets in the lobby", "CHANGE ORDER: 2 ADDITIONAL LIGHT POLES", "Order 3 pumps.", "Notice 5 days before the work.",
    "Days added by this change order: 8", "Amount of this change order: 950.00", "Cost of change order: 950", "Value of this change: 950", "Time added by change order   8", "Change order amount: 950", "Change order days: 8",
])
def test_figures_that_are_no_number_of_a_change_order(line):
    assert number(FORM + line) is None
    assert number(FORM.replace("CHANGE ORDER\n", f"CHANGE ORDER\n{line}\n")) is None
    assert number(f"{FORM}Change Order No.: 5\n{line}") == "5"


@pytest.mark.parametrize("line, own", [("No. 5 Roof drains", "5"), ("5 - Roof drains", "5"), ("PCO 014 Roof drains", "PCO 014"), ("CO-5 Roof drains", "5"), ("Amendment 2 roof drains", "2"), ("HC-2023 Roof drains", "HC-2023")])
def test_a_number_and_what_it_is_about_under_the_title(line, own):
    assert number(FORM.replace("CHANGE ORDER\n", f"CHANGE ORDER\n{line}\n")) == own


@pytest.mark.parametrize("line", ["Number of this change order: 7", "This change order: 7", "Value of change order 7: 950.00"])
def test_our_own_number_in_a_line_with_other_words(line):
    assert number(FORM + line) == "7"


@pytest.mark.parametrize("line", [
    "Contract sum with change orders 1 to 4: $104,000.00", "Net change by change orders 1 through 4   $4,000.00", "Change Orders 1, 2 and 3 are closed.", "Change orders to date: 4", "Previous change orders: 4", "Number of earlier change orders: 4",
    "This replaces Change Order 3.", "This takes the place of Change Order 3.", "See also Change Order 3.", "The drains were separate from Change Order 3.",
])
def test_an_earlier_change_order_is_not_this_one(line):
    assert number(FORM + line) is None


@pytest.mark.parametrize("line", ["Change Order No. 4 (05/06/2025)     $2,350.00", "Change order 4 was approved in May.", "Change Order 4 has been paid.", "We do this after Change Order 4.", "Change order 4 is tabled."])
def test_our_own_number_counts_for_more_than_an_earlier_one(line):
    assert number(f"{FORM}{line}\nWe ask you to approve Change Order 5.") == "5"


@pytest.mark.parametrize("title", ["CHANGE ORDER NO. 5", "CHANGE ORDER\nNumber: 5", "CHANGE ORDER   No. 5", "Change Order #5", "CHANGE ORDER 5", "CHANGE ORDER\n\nCO No.   5"])
@pytest.mark.parametrize("said", [
    "The council approved Change Order 3 on May 6, 2025.", "Change Order 3 was approved on May 6, 2025.", "This follows Change Order No. 3.", "Change Order No. 3 is void.",
])
def test_a_sentence_about_another_order_does_not_change_the_number(title, said):
    assert number(f"{title}\n\nProject: Mill Street Garage\nDescription: Replace the two rusted roof drains.\nAmount: $8,600.00\n{said}\n") == "5"


@pytest.mark.parametrize("printed, number", [("004 Rev. B", "4 Rev. B"), ("4 Rev B", "4 Rev B"), ("4 Revision C", "4 Revision C"), ("4 Rev 1", "4 Rev 1")])
def test_a_revision_can_be_a_letter(printed, number):
    form = f"CHANGE ORDER\n\nProject: Mill Street Garage\nContract No.: MS-1187\nChange Order No.: {printed}\nDate: June 3, 2025\nDescription: Replace the two rusted roof drains.\n"
    assert rules.read(from_text(form)).fields["change_order_number"].value == number
