"""Which of the dates on the page is the date of the change order."""

from __future__ import annotations

from datetime import date

import pytest

from changeorder import rules
from changeorder.layout import from_text
from changeorder.parse import find_dates, impossible_date
from changeorder.pipeline import extract

FORM = """CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
{line}
Description: Replace the two rusted roof drains over the stair.

Amount of this change order: $8,600.00
Contract time: add 3 days
{tail}
"""


def read(line: str = "", tail: str = ""):
    return rules.read(from_text(FORM.format(line=line, tail=tail))).fields["date"]


@pytest.mark.parametrize("line", [
    "Date: June 3, 2025",
    "Created Date: June 3, 2025",
    "Date Created: 6/3/2025",
    "Created on June 3, 2025 by A. Lee",
    "Effective Date: 06/03/2025",
    "Contract Date: Jan 9, 2024     Date: June 3, 2025",
    "CONTRACT INFORMATION:               CHANGE ORDER INFORMATION:\nDate: March 12, 2024                Date: June 3, 2025",
    "Submitted by: Dana Whitlock     Date: June 3, 2025",
    "Change requested by: Dana Whitlock     Date: June 3, 2025",
    "Requested by: ________     Date: June 3, 2025",
    "Change order date: ____________\nDate: June 3, 2025",
    "Date of          June 3, 2025\nChange Order:",
    "THIS SUPPLEMENTAL AGREEMENT, made and entered into this the 3rd day of June, 2025, by the parties",
    "This Change Order No. 5 to the Agreement dated January 9, 2024 is made as of June 3, 2025.",
    "Prepared by: D. Whitlock\nChecked by: A. Lee\nDate: June 3, 2025",
    "Requested by\nName: Dana Whitlock\nTitle: Superintendent\nDate: June 3, 2025",
    "Change Order No. 5, roof drains, dated June 3, 2025",
    "Date: June 3, 2025 Replace both drains and patch the roof around them.",
])
def test_the_date_of_the_change_order(line):
    assert read(line).value == "2025-06-03"


@pytest.mark.parametrize("line", [
    "Contract No.: MS-1187 dated January 9, 2024",
    "Subcontract Date: January 9, 2024",
    "Approval date: 6/9/2025",
    "Date Printed: 6/9/2025",
    "Print Date: 6/9/2025",
    "Date of storm: 4/27/2025",
    "Storm damage of April 27, 2025",
    "Final Inspection Date: April 27, 2025",
    "The completion date is October 31, 2025.",
    "The contract was signed on March 3, 2025.",
    "Mill Street Garage   6/9/2025 8:22 AM   Page 1",
    "Replaced by Change Order No. 6, 7/21/2025",
    "Superseded by CO 6 dated July 21, 2025",
    "Change Order No. 4 dated May 1, 2025 is void.",
    "Previous change order: CO 4, dated May 1, 2025",
    "Drawings dated May 6, 2025",
    "Purchase order date: 5/6/2025",
    "Received by the City\n6/9/2025",
    "Date: ____________\nFax 6/9/2025 10:14",
    "Job No.: 24-06-15",
])
def test_a_date_of_something_else(line):
    assert read(line).value is None


@pytest.mark.parametrize("line", [
    "Date Issued: 06/03/2025     Effective Date of Change Order: 06/10/2025",
    "Date: 06/03/2025     Effective Date: 06/10/2025",
    "Created: 6/1/2025     Date: June 3, 2025",
    "Date: June 3, 2025\n\nChange order prepared by: K. Dahl     Date: May 28, 2025",
])
def test_the_plainest_of_two_labels_wins_without_a_doubt(line):
    found = read(line)
    assert (found.value, found.rivals) == ("2025-06-03", [])


SIGNED = [
    "Owner: ______________________     Date: 6/09/2025",
    "Approved by: Ann Lee     Date: 6/09/2025",
    "Owner                         Contractor\n\nAnn Lee, Mayor                Bo Diaz, President\nDate: 6/09/2025               Date: 6/09/2025",
    "Bo Diaz, President                    Ann Lee, Mayor\nfor the builder                       for the city\nDate: 6/09/2025                       Date: 6/11/2025",
    "CONTRACTOR:                              DATE: 6/09/2025\n\nOWNER:                                   DATE: 6/10/2025",
    "Contractor                         Date\nDocuSigned by:                     6/09/2025 | 9:14 AM EDT\nBo Diaz",
    "Electronically signed by Bo Diaz\nDate: 2025.06.09 14:03:11 -05'00'",
    "Signature                     Date\n                              6/09/2025",
    "ACCEPTED BY CONTRACTOR\nBo Diaz\nDate 6/06/2025",
    "X Bo Diaz     Date 6/06/2025",
    "City of Harlow\nName: Ann Lee\nTitle: Mayor\nDate: 6/09/2025",
    "Owner\n\n____________________________\nAnn Lee, Mayor\n6/09/2025",
    "Approvals obtained:\nAnn Lee, Mayor\nDate: 6/09/2025",
]


@pytest.mark.parametrize("tail", SIGNED)
def test_a_signature_date_is_never_the_date(tail):
    assert read(tail=tail).value is None
    found = read("Date: June 3, 2025", tail)
    assert (found.value, found.rivals) == ("2025-06-03", [])


@pytest.mark.parametrize("tail", [
    "Ann Lee, Mayor                Date\n\nBo Diaz, President            Date",
    "Resident Engineer\nDate: ____________",
    "Accepted and agreed\nDATE                          DATE",
])
def test_an_empty_date_at_a_signature_is_not_the_date_field(tail):
    assert read(tail=tail).evidence == "absent"
    assert read("This change order is dated June 3, 2025.", tail).value == "2025-06-03"


def test_an_empty_date_field_is_not_filled_from_somewhere_else():
    assert read("Date: ____________\nMill Street Garage, June 9, 2025").evidence == "blank"


def test_the_last_line_of_a_longer_label_is_no_label_of_its_own():
    found = read("Date created: 6/3/2025", "Signed change order received\ndate:")
    assert (found.value, found.evidence) == ("2025-06-03", "label")


MEMO = """From: Rosa Quill
Sent: Tuesday, May 6, 2025 9:10 AM
To: Jon Marsh
Subject: Change order 5, Mill Street Garage

"""


def test_the_date_of_the_order_comes_before_the_date_of_the_email_about_it():
    found = rules.read(from_text(MEMO + "This change order was issued on April 22, 2025 for two roof drains at $8,600.00. It is now void.\n")).fields["date"]
    assert (found.value, found.rivals) == ("2025-04-22", [])


def test_a_form_typed_into_an_email_has_the_date_of_the_email():
    body = "Here is the change order you asked for.\n\nChange Order 5\nProject: Mill Street Garage\nAgreement No.: MS-1187\n\nReplace two roof drains for $8,600.00. The completion date of October 31, 2025 does not change.\n"
    assert rules.read(from_text(MEMO + body)).fields["date"].value == "2025-05-06"


@pytest.mark.parametrize("text", ["3-19-0088-027-2024", "Fax 01.02.03.04.05", "Cost code 09-21-16", "See Section 7.3.10", "Drawing A-101 v5.1.24", "PC-12-10-24"])
def test_a_piece_of_a_code_is_not_a_date(text):
    assert find_dates(text) == []


@pytest.mark.parametrize("text, days", [("6/3/2025-6/9/2025", [3, 9]), ("CO No. 5 6/3/25", [3]), ("06-03-2025.", [3]), ("Dated 6.3.25", [3])])
def test_dates_beside_other_signs_are_still_dates(text, days):
    assert [d.value for d in find_dates(text)] == [date(2025, 6, day) for day in days]


@pytest.mark.parametrize("line, printed", [("Date: February 30, 2025", "February 30, 2025"), ("Date     13/32/2025", "13/32/2025")])
def test_a_day_that_does_not_exist_is_quoted(line, printed):
    assert impossible_date(line) == printed
    result = extract(from_text(FORM.format(line=line, tail="")))
    assert result.record["date"]["value"] is None and result.record["needs_review"]
    assert f"the date is printed as {printed}, which is not in the calendar" in result.reasons
    assert not any("no date" in reason for reason in result.reasons)


@pytest.mark.parametrize("label", ["RFI issued", "Permit issued", "Drawings dated", "Bid date", "Invoice date"])
def test_the_date_of_another_paper_is_not_ours(label):
    assert rules.read(from_text(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n{label}: March 4, 2025\n")).fields["date"].value is None


@pytest.mark.parametrize("tail", [
    "Owner:        Original signed by Ingrid Lindqvist     Date: 2024-09-06\nContractor:   Original signed by Tom Norbeck          Date: 2024-09-06",
    "Owner:        Original signed by Ingrid Lindqvist     Date: 2024-09-06",
    "Accepted for the Contractor: Colin Hartnoll   Date: 03/20/2025\nAuthorised for the Employer: Judith Amberley   Date: 03/20/2025",
    "Approved on behalf of the City: Judith Amberley   Date: 03/20/2025",
    "Signed for the Contractor: Colin Hartnoll   Date: 03/20/2025",
])
def test_the_date_beside_a_signature_is_not_the_date_of_the_change_order(tail):
    assert read(tail=tail).value is None
    assert read("Date: 2025-03-04", tail).value == "2025-03-04"


@pytest.mark.parametrize("word", ["Submitted", "Requested", "Initiated", "Issued"])
@pytest.mark.parametrize("gap", [" ", "         "])
def test_a_gap_behind_the_label_of_a_date(word, gap):
    assert read(f"Date {word}:{gap}May 6, 2025").value == "2025-05-06"
