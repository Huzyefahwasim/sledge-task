"""The rules reader on small pieces of paper, one difficulty at a time."""

from __future__ import annotations

import pytest
from conftest import FORM

from changeorder import rules
from changeorder.labels import split_labels
from changeorder.layout import from_text


HEAD = """\
CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Requested by: Dana Whitlock
Description: Replace the two rusted roof drains over the stair.

"""
SIGNED = "\n\nOwner: /s/ Ann Lee 6/09/2025\nContractor: /s/ Bo Diaz 6/06/2025\n"
PRICED = "Amount of this change order: $8,600.00\nContract time: add 3 days\n"


def read(text: str) -> dict:
    return {name: reading.value for name, reading in rules.read(from_text(text)).fields.items()}


def test_a_plain_form():
    found = read(FORM)
    assert found["project_name"] == "Harlow Creek Pump Station"
    assert found["contract_number"] == "HC-2023-17"
    assert found["change_order_number"] == "4"
    assert found["date"] == "2025-03-12"
    assert found["requested_by"] == "Dana Whitlock"
    assert found["description"].startswith("Replace the cast iron discharge header")
    assert found["description"].endswith("cracked at two flanges.")
    assert (found["amount"], found["schedule_impact_days"], found["approval_status"]) == (12650.0, 14, "pending")


def test_nothing_is_made_up_for_an_unrelated_text():
    found = read("Hi all, lunch is at noon on Friday in the trailer. Bring your own chair.")
    assert set(found.values()) == {None}


@pytest.mark.parametrize("line, amount", [
    ("The contract sum will be decreased by $4,200.00", -4200.0),
    ("DEDUCT  $913.50", -913.5),
    ("Net change this order   (1,250.00)", -1250.0),
    ("Total credit to owner   $2,000.00", -2000.0),
    ("Amount of this change order: $5,310.25", 5310.25),
    ("There is no change to the contract price.", 0.0),
    ("Cost to be determined.", None),
])
def test_amount(line, amount):
    assert read(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n\n{line}\n")["amount"] == amount


def test_sums_around_the_change_are_not_the_change():
    found = read("Change order 3\nOriginal contract sum  $100,000.00\nPrevious change orders  $5,000.00\nThis change order  $2,500.00\nNew contract sum  $107,500.00\n")
    assert found["amount"] == 2500.0


def test_the_direction_comes_from_the_sums_when_the_label_does_not_say():
    found = read("Change order 3\nContract sum before this change order  $100,000.00\nChange order amount  $2,500.00\nNew contract sum  $97,500.00\n")
    assert found["amount"] == -2500.0


@pytest.mark.parametrize("line, days", [
    ("The contract time will be increased by 10 calendar days.", 10),
    ("Time extension: 3 weeks", 21),
    ("Contract time is unchanged.", 0),
    ("The completion date moves up by 4 days.", -4),
    ("Schedule impact: TBD", None),
    ("This price is good for 30 days.", None),
    ("Payment is due within 45 days.", None),
])
def test_days(line, days):
    assert read(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\n\n{line}\n")["schedule_impact_days"] == days


@pytest.mark.parametrize("line, status", [
    ("Status: Approved", "approved"),
    ("VOID", "void"),
    ("[ ] Approved   [X] Rejected", "rejected"),
    ("Contractor: /s/ Ann Lee      Owner: /s/ Bo Diaz", "approved"),
    ("Contractor: /s/ Ann Lee      Owner: ______________", "pending"),
    ("Contractor ______________     Owner ______________", "pending"),
    ("The board turned us down on this one.", "rejected"),
    ("", None),
])
def test_status(line, status):
    assert read(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\nAdd one door for $900.00.\n\n{line}\n")["approval_status"] == status


def test_an_empty_box_on_the_form_is_null():
    found = read("CHANGE ORDER No. 5\nProject: Mill Street Garage\nContract No.: ____________\nRequested by: ____________\n")
    assert found["contract_number"] is None
    assert found["requested_by"] is None


def test_a_project_number_is_not_a_contract_number():
    assert read("CHANGE ORDER No. 5\nProject: Mill Street Garage\nProject No.: 22-1408\n")["contract_number"] is None


def test_values_under_their_labels():
    found = read("PROJECT                      CONTRACT NO.      CHANGE ORDER NO.    DATE\nMill Street Garage Repairs   MS-1187           006                 2/14/2025\n")
    assert (found["project_name"], found["contract_number"], found["change_order_number"], found["date"]) == ("Mill Street Garage Repairs", "MS-1187", "6", "2025-02-14")


def test_the_heading_of_a_table_is_not_a_label():
    found = read("CHANGE ORDER No. 5\nDate: June 3, 2025\n\nItem          Work              Qty      Price\n1             Roof drains       2        $8,600.00\n")
    assert found["project_name"] is None


def test_the_contract_date_is_not_the_date():
    found = read("CHANGE ORDER No. 5\nContract date: January 9, 2024\nDate: June 3, 2025\n")
    assert found["date"] == "2025-06-03"


def test_an_email_that_asks_for_a_change():
    found = read(
        "From: Priya Raman <priya@northgate.example>\nTo: Sam Ortiz\nDate: May 6, 2025\nSubject: Library Annex, change order 9\n\n"
        "Sam,\nwe need to replace the two rusted roof drains over the stair because they leak. The extra is $3,480.00 and it adds 2 days to the schedule.\nPlease approve.\n\nPriya\n")
    assert found["change_order_number"] == "9"
    assert found["requested_by"] == "Priya Raman"
    assert (found["amount"], found["schedule_impact_days"], found["approval_status"]) == (3480.0, 2, "pending")
    assert found["date"] == "2025-05-06"


def test_older_changes_in_a_log_are_left_alone():
    found = read(FORM + "\f\nCHANGE ORDER LOG\nNo.   Date        Description          Amount\n1     1/05/2025   Extra catch basin    $8,400.00\n2     1/19/2025   Fence relocation     $4,000.00\n3     2/11/2025   Valve boxes          $6,000.00\n")
    assert (found["change_order_number"], found["amount"], found["date"]) == ("4", 12650.0, "2025-03-12")


def test_a_name_is_not_run_together_with_the_sentence_below_it():
    text = "CHANGE ORDER 3\nProject      Wall repairs at the\nmill yard. The footing would sit on the pipe.\n"
    assert rules.read(from_text(text)).fields["project_name"].value == "Wall repairs at"


def test_misread_letters_from_a_scan():
    found = read("CHANCE 0RDER No. 0O7\nProiect:   Alder Pond Cu1vert\nContract Surn wi11 be increased by   $9,31O.00\nContract Tirne will be increased by  1O calendar days\n")
    assert (found["change_order_number"], found["amount"], found["schedule_impact_days"]) == ("7", 9310.0, 10)


# Wording that once led the reader astray ---------------------------------------

@pytest.mark.parametrize("lines, amount", [
    ("The Contract Sum will be (increased) (decreased) (unchanged) by this Change\nOrder in the amount of   $8,600.00\nThe Contract Time will be (increased) (decreased) (unchanged) by   3 days.", 8600),
    ("Amount of this change order:   $7,425.00\nContract time before this change order:   210 days\nDays added by this change order:   4 days\nContract time after this change order:   214 days", 7425),
    ("Change in contract price: To be determined\nChange in contract time: None", None),
    ("Contract sum before this change - $538,880.00\nAmount of this change - $11,260.00\nContract sum after this change - $550,140.00", 11260),
    ("The price for the six data drops is $8,600.00.", 8600),
    ("Our price for the reduced pressure valve is $6,280.00.", 6280),
    ("The contract price is reduced by eight thousand six hundred dollars ($8,600.00).", -8600),
    ("Amount of change (show deductions in brackets): $8,600.00", 8600),
    ("Amount of this change (omission): $8,600.00", -8600),
    ("ADD [ ]   DEDUCT [X]\nAmount of this change order: $8,600.00", -8600),
    ("[ ] Add   [X] Deduct\nAmount of this change order: $8,600.00", -8600),
    ("Amount: $8,600.00\nTotal contract value: $217,500.00", 8600),
    ("Cost Center:   44120\nAmount:   $8,600.00", 8600),
    ("Total square feet:   1,150", None),
    ("Amount requested: $8,600.00\nAmount approved: $6,900.00", 6900),
    ("This change order will add     ______________\nNew contract sum               $1,281,050.00", None),
    ("Amount of this change order   $ ______\nPurchase order total   $96,400.00", None),
])
def test_which_figure_is_the_amount(lines, amount):
    assert read(HEAD + lines + SIGNED)["amount"] == amount


@pytest.mark.parametrize("lines, days", [
    ("Contract time: no change. The 240 day contract period stays in force.", 0),
    ("Contract Time: 240 calendar days", None),
    ("Time to respond: 10 days", None),
    ("Days requested: 9\nDays approved: 6", 6),
    ("Change in contract time (calendar days): 5", 5),
    ("The Contract Time will be (increased) (decreased) (unchanged) by   3 days.", 3),
    ("Contract time before this change order: 210 days\nContract time after this change order: 214 days", 4),
    ("The contract time is extended by 1 working day.", 1),
    ("Time given back by this change order: 4 days", -4),
])
def test_which_days_are_added(lines, days):
    assert read(HEAD + "Amount of this change order: $8,600.00\n" + lines + SIGNED)["schedule_impact_days"] == days


@pytest.mark.parametrize("lines, status", [
    ("Approved [ ]   Approved as noted [ ]   Rejected [X]", "rejected"),
    ("Approved?   [ ] Yes   [X] No", "rejected"),
    ("Approved: No", "rejected"),
    ("Is the contractor authorized to start before approval?   [ ] Yes   [X] No\nPlease sign.", "pending"),
    ("OWNER                  CONTRACTOR\nBy: Ann Lee            By: Bo Diaz\nSignature:             Signature:\nDate:                  Date:", "pending"),
    ("We will not order the material until this change order is approved.", "pending"),
    ("This change order is void if it is not signed within 30 days.\nOwner: ____________________  Date: __________", "pending"),
    ("Void if not accepted within 30 days.\nPlease sign and return.", "pending"),
    ("Void fill under the slab is included.\nPlease sign and return.", "pending"),
    ("The first drain sample was rejected by the architect. Please sign and return.", "pending"),
    ("We cannot approve this change order.", "rejected"),
    ("The Town does not approve this change order and it will not be paid.", "rejected"),
    ("The Select Board voted 3 to 2 against this change order.", "rejected"),
    ("This change order has not been approved.", "pending"),
    ("Status: Approved as submitted", "approved"),
    ("Owner approval:   Rejected on May 9, resubmitted and approved May 16, 2025.", "approved"),
    ("For your approval.\nBoard decision: Rejected, over budget.", "rejected"),
    ("Contract Administrator:   Approved, R. Pellow     06/06/2024", "approved"),
    ("Approved by the Board on June 20, 2025.", "approved"),
    ("Approved by:                    Date:", "pending"),
    ("Approved by Owner:", "pending"),
    ("APPROVED BY", "pending"),
    ("Owner: /s/ Ann Lee     Date: June 9, 2025", "approved"),
    ("Contractor: /s/ Bo Diaz     Date: June 9, 2025", None),
    ("The district is rejecting change order 5.", "rejected"),
    ("Owner ................ Date ........\nContractor ................ Date ........", "pending"),
    ("Signatures\nOwner: /s/ Ann Lee 6/09/2025\nContractor: /s/ Bo Diaz 6/06/2025", "approved"),
])
def test_what_was_decided(lines, status):
    assert read(HEAD + PRICED + lines + "\n")["approval_status"] == status


def test_a_refusal_in_a_covering_email_counts_for_more_than_the_empty_lines_of_the_form():
    text = "From: Ann Lee\nSent: Tuesday, June 10, 2025 8:02 AM\nTo: Bo Diaz\nSubject: Change order 5\n\nThe council turned down change order 5 last night.\n\f" + HEAD + PRICED + "Owner: ____________________  Date: ________\n"
    assert read(text)["approval_status"] == "rejected"


@pytest.mark.parametrize("line, date", [
    ("This change order covers the damage from the storm of April 27, 2025.", "2025-06-03"),
    ("This change order is issued per RFI 31 dated May 6, 2025.", "2025-06-03"),
])
def test_other_dates_in_a_sentence_are_not_the_date(line, date):
    assert read(HEAD + line + "\n" + PRICED)["date"] == date


def test_a_date_in_a_sentence_counts_when_the_form_has_none():
    assert read("CHANGE ORDER No. 5\nThis change order, made on June 3, 2025, adds one door.\n")["date"] == "2025-06-03"


@pytest.mark.parametrize("title, description, number", [
    ("CHANGE ORDER: TWO ADDITIONAL LIGHT POLES", "Add light poles at the ramp.", None),
    ("CHANGE ORDER", "We need to change 4 receptacles to the weatherproof type.", None),
    ("CHANGE ORDER NO. TWO", "Add light poles at the ramp.", "2"),
    ("Change Order Proposal No. 4", "Add light poles at the ramp.", "4"),
])
def test_a_count_is_not_a_change_order_number(title, description, number):
    assert read(f"{title}\n\nProject: Mill Street Garage\nDate: June 3, 2025\nDescription: {description}\n{PRICED}")["change_order_number"] == number


@pytest.mark.parametrize("line, number", [
    ("C.O.No.7", "7"), ("CHG NO...0044", "44"), ("Change Order N\u00b0 7", "7"), ("CO # 7R1", "7R1"),
    ("PCO 014", "PCO 014"), ("Change Request No. COR 22", "COR 22"), ("Change Order No. CO-7", "7"),
])
def test_the_ways_a_number_is_written(line, number):
    assert read(f"{line}\nProject: Mill Street Garage\nDate: June 3, 2025\nDescription: Add light poles at the ramp.\n{PRICED}")["change_order_number"] == number


@pytest.mark.parametrize("lines, number", [
    ("Replace the drains. All other terms of the Contract (AIA A201-2017) stay in force.", None),
    ("REGRADE THE SWALE SHOWN ON CONTRACT SHEET C-104.", None),
    ("Contract No.: 2", "2"),
    ("Prime Contract No.:   MD-4400\nSubcontract No.:   MD-4400-21", "MD-4400-21"),
    ("SUBCONTRACT..25-031", "25-031"),
    ("Contract No. ........ 25-031", "25-031"),
])
def test_contract_numbers(lines, number):
    assert read(f"CHANGE ORDER No. 5\nProject: Mill Street Garage\nDate: June 3, 2025\n{lines}\n{PRICED}")["contract_number"] == number


@pytest.mark.parametrize("line", ["See attached quote.", "See the log of field orders.", "Work per the attached proposal.", "Cost Breakdown"])
def test_one_line_about_another_paper_does_not_end_the_form(line):
    found = read(HEAD + line + "\n" + PRICED + SIGNED)
    assert (found["amount"], found["schedule_impact_days"], found["approval_status"]) == (8600, 3, "approved")


def test_two_labels_on_one_line_with_single_spaces():
    found = read("CHANGE ORDER No. 5\nProject: Mill Street Garage Project Manager: Lea Ortiz Date: June 3, 2025\nRequested by:   Owner\n")
    assert (found["project_name"], found["date"], found["requested_by"]) == ("Mill Street Garage", "2025-06-03", "Owner")


def test_a_project_name_keeps_its_last_word_in_front_of_the_next_label():
    assert read("CHANGE ORDER\nProject: Mill Street Garage Change Order No: 5\n")["project_name"] == "Mill Street Garage"


def test_the_description_ends_where_the_next_label_starts():
    found = read("CHANGE ORDER No. 5\nProject: Mill Street Garage\nDescription: Replace the pump\nChange amount: $5,000.00\nRequested by: Dana Whitlock\nTime extension: 3 days\n")
    assert found["description"] == "Replace the pump"


def test_clean_text_is_not_put_through_the_scan_repair():
    found = read("CHANGE ORDER\n\nProject: I95 Median Barrier\nContract No.: I95-0117\nChange Order No.: 5\nDescription: Move the drain shown on sheet S2.01.\nAmount of this change order:   AUD 6,840.00\n")
    assert (found["project_name"], found["contract_number"], found["amount"]) == ("I95 Median Barrier", "I95-0117", 6840)
    assert "S2.01" in found["description"]


BLANKS = {
    "project_name": "Project Name: {}",
    "contract_number": "Contract No.: {}",
    "change_order_number": "Change Order No.: {}",
    "date": "Date: {}",
    "requested_by": "Requested by: {}",
    "description": "Description of change: {}",
    "amount": "Amount of this change order: {}",
    "schedule_impact_days": "Days added to the contract time: {}",
}
FILLED = ["Harlow Creek Pump Station", "HC-2023-17", "4", "March 12, 2025", "Dana Whitlock", "Replace the cracked discharge header with ductile iron.", "$12,650.00", "14"]


@pytest.mark.parametrize("blank", ["", "____________________", "[ ]"])
@pytest.mark.parametrize("name", BLANKS)
def test_a_field_nobody_filled_in_is_null(name, blank):
    """The other eight fields must not fill the gap."""
    lines = [label.format(blank if field == name else value) for (field, label), value in zip(BLANKS.items(), FILLED)]
    found = read("CHANGE ORDER\n\n" + "\n".join(lines) + "\nNew contract sum: $1,281,050.00\n")
    assert found[name] is None
    assert all(found[other] is not None for other in BLANKS if other != name)


def test_an_empty_template_gives_nothing():
    found = read(
        "CHANGE ORDER FORM\n\nProject Name:          [Project Name]\nContract Number:       [Contract Number]\nChange Order Number:   [CO #]\nDate:                  [MM/DD/YYYY]\n"
        "Requested By:          [Name of person requesting the change]\n\nDescription of Change\n[Describe the work being added, deleted or changed]\n\nAmount of this change order   $ ________\n")
    assert set(found.values()) == {None}


@pytest.mark.parametrize("line", ["Owner: _Contractor:", "Owner:____Contractor:____ Date: 6/3/2025", "Owner: Ann Lee Contractor: Bo Diaz"])
def test_no_cell_is_left_without_words_when_labels_are_split(line):
    rows = from_text(line).pages[0].rows
    split_labels(rows)
    assert all(cell.words for row in rows for cell in row.cells)
