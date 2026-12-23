"""Which quoted words prove a value and which only look as if they did."""

from __future__ import annotations

import pytest

from changeorder.layout import from_text
from changeorder.proof import check_answers

FORM = """CHANGE ORDER No. 4

Project: Harlow Creek Pump Station
Contract No.: HC-2023-17
Date: March 12, 2025
Description: Replace the cast iron header with ductile iron because it is cracked.

{}
"""
ITS_OWN_LINE = {  # left out of the form when the line under test says the same
    "change_order_number": " No. 4", "project_name": "Project: Harlow Creek Pump Station\n",
    "contract_number": "Contract No.: HC-2023-17\n", "date": "Date: March 12, 2025\n",
}


def is_proven(name, value, line, printed=None):
    """What becomes of a value whose proof is this line, on a form that has the line below the description."""
    form = FORM.replace(ITS_OWN_LINE.get(name, "\0"), "", 1).format(printed or line)
    said = check_answers({name: {"value": value, "quote": line}}, from_text(form)).get(name)
    return said is not None and said.proven


def stands(name, value, line):
    form = FORM.replace(ITS_OWN_LINE.get(name, "\0"), "", 1).format(line)
    said = check_answers({name: {"value": value, "quote": line}}, from_text(form)).get(name)
    return said is not None and said.stands


@pytest.mark.parametrize("name, value, line", [
    ("project_name", "Bexford Water Tower", "Project: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project Title: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Job Name: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Name of project: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Contract for: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project No. / Name: 2213 / Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project: 2213 - Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Re: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Site: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project/Location: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "For: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "on the Bexford Water Tower job"),
    ("project_name", "Bexford Water Tower", "The work at Bexford Water Tower needs a new header."),
    ("project_name", "Bexford Water Tower", "Development: Bexford Water Tower"),
    ("contract_number", "SC-0417", "Contract No.: SC-0417"),
    ("contract_number", "SC-0417", "Contract: SC-0417"),
    ("contract_number", "SC-0417", "Subcontract No. SC-0417"),
    ("contract_number", "SC-0417", "Agreement # SC-0417"),
    ("contract_number", "SC-0417", "Owner's Contract No. SC-0417"),
    ("contract_number", "SC-0417", "Contract/PO No.: SC-0417"),
    ("contract_number", "SC-0417", "Contract reference SC-0417"),
    ("contract_number", "SC-0417", "CONTR NO SC-0417"),
    ("contract_number", "SC-0417", "under contract SC-0417"),
    ("contract_number", "SC-0417", "CHANGE ORDER TO CONTRACT SC-0417"),
    ("contract_number", "SC-0417", "Original Contract No.: SC-0417"),
    ("contract_number", "SC-0417", "Contract No. (Owner): SC-0417"),
    ("contract_number", "SC-0417", "Contract Identification No. SC-0417"),
    ("contract_number", "SC-0417", "Consultant Agreement No. SC-0417"),
    ("change_order_number", "4", "CHANGE ORDER NO. 4"),
    ("change_order_number", "4", "CO 04"),
    ("change_order_number", "4", "CONTRACT CHANGE ORDER NO. 4"),
    ("change_order_number", "4", "Variation No. 4"),
    ("change_order_number", "4", "EXTRA WORK ORDER #4"),
    ("change_order_number", "4", "Change Order Proposal 4"),
    ("change_order_number", "4", "This is change order number four."),
    ("change_order_number", "4", "RE: Change Order #4"),
    ("change_order_number", "4", "Change Order No.: HC-2023-17-CO-004"),
    ("change_order_number", "4", "WORK CHANGE ORDER 4"),
    ("change_order_number", "4", "Contract Change Order #4: discharge header"),
    ("change_order_number", "PCO 014", "Subject: PCO 014 header"),
    ("change_order_number", "COR 022", "COR 022"),
    ("change_order_number", "FCO-4", "Field Change Order FCO-4"),
    ("date", "2025-03-12", "Req. date 3/12/25"),
    ("date", "2025-03-12", "Date submitted: 3/12/2025"),
    ("date", "2025-03-12", "PCO Date 3/12/2025"),
    ("date", "2025-03-12", "Order date: 3/12/2025"),
    ("date", "2025-03-12", "Issue date: 3/12/2025"),
    ("date", "2025-03-12", "dtd 3/12/25"),
    ("date", "2025-03-12", "March 12, 2025 (Wednesday)"),
    ("date", "2025-03-12", "Effective date: March 12, 2025"),
    ("date", "2025-03-12", "Date of issuance: March 12, 2025"),
    ("date", "2025-03-12", "Project start: April 1, 2025     Date: March 12, 2025"),
    ("date", "2025-03-12", "Prepared by: I. Brandt     Date: 3/12/25"),
    ("date", "2025-03-12", "Submitted: Ivo Brandt, 3/12/2025"),
    ("date", "2025-03-12", "Change Order 4 of March 12, 2025"),
    ("date", "2025-03-12", "Raised on 12 March 2025"),
    ("amount", 12650, "Amount: $12,650.00"),
    ("amount", 12650, "Net change $12,650.00"),
    ("amount", 12650, "It comes to $12,650.00."),
    ("amount", 12650, "for the lump sum of $12,650.00"),
    ("amount", 12650, "Grand total    12,650.00"),
    ("amount", 12650, "Quoted price: $12,650.00"),
    ("amount", 12650, "Charge: $12,650.00"),
    ("amount", 12650, "The contract goes from $1,268,400.00 to $1,281,050.00, up $12,650.00."),
    ("amount", 12650, "Price incl. tax: $12,650.00"),
    ("amount", -12650, "Amount: $(12,650.00)"),
    ("amount", -12650, "This saves you $12,650.00."),
    ("amount", -12650, "$12,650.00 credit"),
    ("amount", 0, "At no cost to the owner."),
    ("amount", 0, "Cost: none"),
    ("schedule_impact_days", 14, "Add 14 days"),
    ("schedule_impact_days", 14, "Contract time increased by 14 days"),
    ("schedule_impact_days", 14, "This will take us two weeks longer."),
    ("schedule_impact_days", 14, "A 14 day time extension is requested."),
    ("schedule_impact_days", 14, "Number of days added     14"),
    ("schedule_impact_days", 14, "Please add 14 days to our time."),
    ("schedule_impact_days", 14, "Cost $12,650 / Time 14 days"),
    ("schedule_impact_days", 14, "sets us back two weeks"),
    ("schedule_impact_days", -14, "Days: (14)"),
    ("schedule_impact_days", -14, "The completion date moves up 14 days."),
    ("schedule_impact_days", 0, "Days: 0"),
    ("schedule_impact_days", 0, "No extra days."),
    ("schedule_impact_days", 0, "This does not affect the schedule."),
    ("schedule_impact_days", 0, "The schedule stays as it is."),
    ("approval_status", "approved", "Status: Approved"),
    ("approval_status", "approved", "Approved: Yes"),
    ("approval_status", "approved", "Dana approved it this morning."),
    ("approval_status", "approved", "EXECUTED"),
    ("approval_status", "approved", "OK, D. Whitlock 3/14/25"),
    ("approval_status", "approved", "The price is accepted. Please start on Monday."),
    ("approval_status", "approved", "Resolution 25-14 approving Change Order No. 4 was adopted on March 14, 2025."),
    ("approval_status", "approved", "Everybody has signed."),
    ("approval_status", "approved", "Approval date: March 14, 2025"),
    ("approval_status", "pending", "Status: In review"),
    ("approval_status", "pending", "Draft, not for construction"),
    ("approval_status", "pending", "Please let me know if this is OK."),
    ("approval_status", "pending", "Do you want us to go ahead?"),
    ("approval_status", "pending", "Not yet approved."),
    ("approval_status", "pending", "This goes to the Board on March 20."),
    ("approval_status", "pending", "This change order is not in effect until it is signed by the Owner."),
    ("approval_status", "pending", "Approved by: ____________________"),
    ("approval_status", "pending", "Your signature below makes this part of the contract."),
    ("approval_status", "rejected", "Not accepted."),
    ("approval_status", "rejected", "The Board voted 5 to 0 to deny Change Order No. 4."),
    ("approval_status", "rejected", "We do not accept this change order."),
    ("approval_status", "rejected", "Returned unsigned."),
    ("approval_status", "rejected", "The owner does not agree to this change."),
    ("approval_status", "void", "This change order is void."),
    ("approval_status", "void", "Superseded by Change Order No. 5"),
    ("approval_status", "void", "Do not use."),
])
def test_the_line_says_so(name, value, line):
    assert is_proven(name, value, line)


@pytest.mark.parametrize("name, value, line", [
    ("project_name", "Bexford Water Tower", "Contractor: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Owner: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Engineer: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "From: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Prepared by: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Description: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Client: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Drawing title: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project Manager: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Project Owner: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Reason: Bexford Water Tower"),
    ("project_name", "Bexford Water Tower", "Signed by: Bexford Water Tower"),
    ("contract_number", "SC-0417", "Project No.: SC-0417"),
    ("contract_number", "SC-0417", "Purchase Order No. SC-0417"),
    ("contract_number", "SC-0417", "Permit No. SC-0417"),
    ("contract_number", "SC-0417", "Contractor's Project No. SC-0417"),
    ("contract_number", "SC-0417", "Bid No. SC-0417"),
    ("contract_number", "SC-0417", "Reference: SC-0417"),
    ("contract_number", "SC-0417", "Change Order No. SC-0417"),
    ("contract_number", "SC-0417", "Cost code SC-0417"),
    ("contract_number", "SC-0417", "SC-0417"),
    ("contract_number", "SC-0417", "Requisition No. SC-0417"),
    ("contract_number", "SC-0417", "Form SC-0417"),
    ("contract_number", "240", "Contract time: 240 days"),
    ("change_order_number", "4", "CHANGE ORDER NO. 40"),
    ("change_order_number", "4", "CHANGE ORDER NO. 14"),
    ("change_order_number", "4", "CHANGE ORDER NO. 4.5"),
    ("date", "2025-03-12", "Contract date: March 12, 2025"),
    ("date", "2025-03-12", "Agreement dated March 12, 2025"),
    ("date", "2025-03-12", "Bid date: March 12, 2025"),
    ("date", "2025-03-12", "Notice to proceed date   3/12/2025"),
    ("date", "2025-03-12", "Approved: /s/ Dana Whitlock     3/12/2025"),
    ("date", "2025-03-12", "Accepted March 12, 2025"),
    ("date", "2025-03-12", "Invoice date: March 12, 2025"),
    ("date", "2025-03-12", "Drawings revised March 12, 2025"),
    ("date", "2025-03-12", "The header was found cracked on March 12, 2025"),
    ("date", "2025-03-12", "Change Order No. 3 dated March 12, 2025"),
    ("date", "2025-03-12", "Previous change order: March 12, 2025"),
    ("date", "2025-03-12", "Insurance expires 3/12/2025"),
    ("amount", 12650, "Original contract sum: $12,650.00"),
    ("amount", 12650, "The contract is now $12,650.00."),
    ("amount", 12650, "Change Order No. 3: $12,650.00"),
    ("amount", 12650, "Unit price: $12,650.00"),
    ("amount", 12650, "Material: $12,650.00"),
    ("amount", 12650, "Contingency: $12,650.00"),
    ("amount", 12650, "Invoice total: $12,650.00"),
    ("amount", 12650, "If done at night the price is $12,650.00."),
    ("amount", 12650, "Last year this cost $12,650.00."),
    ("amount", 12650, "Phone 555-12650"),
    ("amount", 12650, "Deduct $12,650.00"),
    ("amount", 0, "Price: to be determined"),
    ("schedule_impact_days", 14, "Payment is due in 14 days."),
    ("schedule_impact_days", 14, "Offer valid for 14 days."),
    ("schedule_impact_days", 14, "The contract time is 14 days."),
    ("schedule_impact_days", 14, "Previous change orders added 14 days."),
    ("schedule_impact_days", 14, "Give 14 days notice before the shutdown."),
    ("schedule_impact_days", 14, "Pump rental, 14 days"),
    ("schedule_impact_days", 14, "Bids are held for 14 days."),
    ("schedule_impact_days", 14, "Claims must be filed within 14 days."),
    ("schedule_impact_days", 14, "This does not add 14 days."),
    ("schedule_impact_days", 0, "No change to the contract sum."),
    ("schedule_impact_days", 0, "Time impact not known yet"),
    ("schedule_impact_days", 0, "The time will be settled later."),
    ("approval_status", "approved", "Please approve."),
    ("approval_status", "approved", "Once approved, we will order the pipe."),
    ("approval_status", "approved", "Not yet approved."),
    ("approval_status", "approved", "Approved   [ ]     Rejected   [ ]"),
    ("approval_status", "approved", "The submittal for the pipe is approved."),
    ("approval_status", "approved", "Previously approved change orders: $36,150.00"),
    ("approval_status", "approved", "The engineer approved the pipe."),
    ("approval_status", "approved", "Prepared by: Ivo Brandt     3/12/2025"),
    ("approval_status", "approved", "We will proceed once you sign."),
    ("approval_status", "approved", "I recommend approval."),
    ("approval_status", "approved", "Dana has not signed it yet."),
    ("approval_status", "approved", "The contractor agrees to do the work for this price."),
    ("approval_status", "rejected", "The oak sample was rejected by the architect."),
    ("approval_status", "rejected", "Rejected: ____________"),
    ("approval_status", "rejected", "No change to the contract time."),
    ("approval_status", "rejected", "No extra days are needed."),
    ("approval_status", "void", "Void space below the pipe"),
    ("approval_status", "void", "The new header replaces the cast iron one."),
    ("approval_status", "void", "Void: No"),
    ("approval_status", "void", "This change order replaces the quote of March 3."),
    ("approval_status", "pending", "Approved by: /s/ Dana Whitlock     Date: 3/14/2025"),
    ("approval_status", "pending", "Submittals are under review."),
])
def test_the_line_is_about_something_else(name, value, line):
    assert not is_proven(name, value, line)
    assert stands(name, value, line) is (line in ("Reference: SC-0417", "SC-0417"))  # which could be the number of the contract


@pytest.mark.parametrize("lines, quote, approved", [
    ("Contractor: /s/ Ivo Brandt     Date: 3/13/2025", "Contractor: /s/ Ivo Brandt", False),
    ("Owner: /s/ Dana Whitlock     Date: 3/14/2025", "Owner: /s/ Dana Whitlock", True),
    ("Contractor: /s/ Ivo Brandt     Date: 3/13/2025\nOwner: /s/ Dana Whitlock     Date: 3/14/2025", "/s/ Ivo Brandt", True),
    ("Contractor: /s/ Ivo Brandt     Date: 3/13/2025\nOwner: ____________________     Date: __________", "/s/ Ivo Brandt", False),
    ("Submitted by: Ivo Brandt     Date: 3/13/2025", "Submitted by: Ivo Brandt     Date: 3/13/2025", False),
])
def test_a_signature_counts_when_everybody_who_decides_has_signed(lines, quote, approved):
    assert is_proven("approval_status", "approved", quote, printed=lines) == approved
