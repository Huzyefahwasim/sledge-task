"""The approval status of small forms: what counts as a decision, and what only looks like one."""

from __future__ import annotations

import pytest

from changeorder import rules
from changeorder.__main__ import report
from changeorder.evidence import Reading
from changeorder.layout import from_text
from changeorder.parties import party_in
from changeorder.pipeline import extract
from changeorder.readers.approval import mentions
from changeorder.wording import fold

FORM = """\
CHANGE ORDER

Project: Mill Street Garage
Contract No.: MS-1187
Change Order No.: 5
Date: June 3, 2025
Requested by: Dana Whitlock
Description: Replace the two rusted roof drains over the stair.

Amount of this change order: $8,600.00
Contract time: add 3 days

"""


def read(lines: str) -> Reading:
    """The status of a form that ends with these lines."""
    return rules.read(from_text(FORM + lines + "\n")).fields["approval_status"]


@pytest.mark.parametrize("lines, status", [
    ("CONTRACT STATUS\nApproved", "approved"),
    ("Contract status: Open", None),
    ("Status: Approved, waiting for the signature of the owner", "pending"),
    ("Status: Partially signed", "pending"),
    ("Status: Signed by the contractor", "pending"),
    ("Status: Not proceeding", "rejected"),
    ("State: Approved", "approved"),
    ("Decision: No", "rejected"),
    ("Recommended action: Approve", "pending"),
    ("Approval: Received June 9, 2025", "approved"),
    ("Date approved: June 9, 2025", "approved"),
    ("Status: Approved\nRejected by: ____________________   Date: __________", "approved"),
])
def test_a_status_line(lines, status):
    assert read(lines).value == status


@pytest.mark.parametrize("lines, status", [
    ("Approved (Y/N): Y", "approved"),
    ("Approved (Y/N): N", "rejected"),
    ("Approved (Y/N):", "pending"),
    ("Approved (Y/N): N.L.", None),  # somebody's initials
    ("Approved: true", "approved"),
    ("Approved: false", None),  # an export writes this before anybody has looked at it
    ("Has the owner approved this change?   No", "rejected"),
    ("Has the owner approved this change?   Not yet", "pending"),
    ("Is this change order void?   No", None),
    ("Void (Y/N): Y", "void"),
    ("Is the approval of the owner required?   Yes", None),
    ("Approved?   Yes: [ ]   No: [X]", "rejected"),
])
def test_a_question_with_its_answer(lines, status):
    assert read(lines).value == status


@pytest.mark.parametrize("lines, status", [
    ("[ ] Approved   [X] Denied", "rejected"),
    ("Approved [X]   Denied [ ]", "approved"),
    ("Approved: [X]   Denied: [ ]", "approved"),
    ("Approved ____   Denied _X_", "rejected"),
    ("X Approved      Denied", "approved"),
    ("Approved      X Denied", "rejected"),
    ("[ ] Approved\n[ ] Approved as noted\n[X] Denied", "rejected"),
    ("Approved          Denied\n                  X", "rejected"),
    ("[ ] Approved   [ ] Denied", "pending"),
    ("(Approved)   (Not Approved)", None),
])
def test_boxes_beside_and_under_each_other(lines, status):
    assert read(lines).value == status


@pytest.mark.parametrize("lines, status", [
    ("Executed by both parties.", "approved"),
    ("Fully executed on June 9, 2025.", "approved"),
    ("Nora, approved.", "approved"),
    ("The council approved this change order on June 9, 2025.", "approved"),
    ("Change Order No. 5 in the amount of $8,600.00 for two new roof drains has been approved by the City Council.", "approved"),
    ("Change Order No. 5 in the amount of $8,600.00 for two new roof drains has been rejected by the City Council.", "rejected"),
    ("Tabled on May 6 and approved on May 20.", "approved"),
    ("Rejected May 6, resubmitted, approved May 20.", "approved"),
    ("Your request for $8,600.00 is approved.", "approved"),
    ("Motion that this change order be approved. Motion carried 5-0.", "approved"),
    ("The owner has decided against this change order.", "rejected"),
    ("The owner said no.", "rejected"),
    ("The council put off its decision to the next meeting.", "pending"),
    ("Signed by the contractor, not yet by the owner.", "pending"),
    ("Approved by the architect, awaiting the approval of the owner.", "pending"),
    ("The contractor has withdrawn this change order.", "void"),
    ("This change order is superseded by Change Order No. 6.", "void"),
])
def test_a_sentence_that_decides(lines, status):
    assert read(lines).value == status


@pytest.mark.parametrize("lines", [
    "This change order is not valid until approved by the owner.",
    "Once approved by the council, the work starts on Monday.",
    "We approve this change order if the price comes down.",
    "This change order must be approved in writing.",
    "This change order will be approved in June.",
    "Submitted for approval.",
    "Approval pending.",
    "Please approve and return a copy.",
    "By signing below you agree that this change order is approved.\nOwner: ____________________",
    "Approved by:",
    "Approved, City Engineer\n____________________",
])
def test_an_approval_that_is_still_to_come(lines):
    assert read(lines).value == "pending"


@pytest.mark.parametrize("lines", [
    "Use the drain in the drawings or an approved equal.",
    "The color was approved by the owner.",
    "The sample was rejected by the architect.",
    "The permit was denied on May 2 and approved on May 9.",
    "Work under the agreement approved by the council on January 6, 2025 goes on.",
    "Extra work is paid for only when a change order is executed.",
    "Change orders approved by the manager are reported to the council.",
    "Rejected change orders are returned with comments.",
    "No later claim will be accepted.",
    "This change order has not been cancelled.",
    "Cancelled: the second gate.",
    "Void fill under the slab is included.",
    "Change Order 3 was approved by the council on May 6, 2025.",
])
def test_words_about_something_else(lines):
    assert read(lines).value is None


# Other change orders in the same file ------------------------------------------------

UNSIGNED = "Owner: ____________________   Date: __________\n"
LOG = """\
CHANGE ORDER LOG
No.   Description        Amount       Status
3     Second gate        $1,400.00    Approved
4     Extra footing      $2,000.00    Void
"""


def test_a_list_of_change_orders_speaks_for_ours_only_in_its_own_line():
    found = read(UNSIGNED + "\f" + LOG)
    assert (found.value, found.evidence) == ("pending", "label")
    assert read(UNSIGNED + "\f" + LOG.rsplit("4  ", 1)[0]).evidence == "label"  # a list with a single line
    assert read("\f" + LOG + "5     Roof drains        $8,600.00    Rejected").value == "rejected"


def test_a_stamp_on_another_form():
    signed = "Owner: /s/ Ann Lee   Date: June 9, 2025\nContractor: /s/ Bo Diaz   Date: June 6, 2025\n"
    other = "\fSUPERSEDED\n" + FORM.replace("Change Order No.: 5", "Change Order No.: 4") + UNSIGNED
    assert read(signed + other).value == "approved"
    assert read(signed + "\nSUPERSEDED").value == "void"


# Who has to sign -----------------------------------------------------------------------

CONTRACTOR = "Contractor: /s/ Bo Diaz   Date: June 6, 2025\n"
OWNER = "Owner: /s/ Ann Lee   Date: June 9, 2025\n"


@pytest.mark.parametrize("lines, status", [
    (CONTRACTOR + OWNER, "approved"),
    (CONTRACTOR, None),
    (CONTRACTOR + UNSIGNED, "pending"),
    (CONTRACTOR + "Owner: not signed yet", "pending"),
    (CONTRACTOR + OWNER + "Architect: ____________________   Date: __________", "pending"),
    (CONTRACTOR + OWNER + "Witness: ____________________   Date: __________", "approved"),
    (CONTRACTOR + OWNER + "Notary Public: ____________________", "approved"),
    (CONTRACTOR + "Status: Approved", "approved"),  # the form says so in words
    ("Party        Status\nContractor   Approved\nArchitect    Approved\nOwner        Pending", "pending"),
    ("Party        Status\nContractor   Approved\nArchitect    Approved\nOwner        Approved", "approved"),
])
def test_everybody_has_to_sign(lines, status):
    assert read(lines).value == status


@pytest.mark.parametrize("printed, party", [
    ("Ann Lee", ""),
    ("Name / Date", ""),
    ("Ann Lee, Mayor", "Mayor"),
    ("Area Engineer Ann Lee", "Area Engineer"),
    ("Approved by Ann Lee", "Approved by"),
    ("CHAIR, COUNTY BOARD", "CHAIR, COUNTY BOARD"),
    ("For the Owner, Alder Valley District", "Owner, Alder Valley District"),
    ("Contractor (signature)", "Contractor"),
    ("Marlow Paving, Inc.", "Marlow Paving, Inc."),
])
def test_the_party_at_a_place_to_sign(printed, party):
    assert party_in(printed) == party


def test_the_note_lists_every_empty_line_and_names_no_person(capsys):
    under = ["Ann Lee, Mayor", "Bo Diaz", "Marlow Paving, Inc.", "Superintendent of Public Works", "Chair, Board of Selectmen", "Purchasing Agent, Town of Alder"]
    result = extract(from_text(FORM + "".join(f"____________________\n{who}\n\n" for who in under)))
    note = result.quotes["approval_status"]
    assert note == (
        "0 of 6 signature lines are signed, still empty: Mayor; signature line 2; Marlow Paving, Inc.; Superintendent of Public Works; Chair, Board of Selectmen; "
        "Purchasing Agent, Town of Alder")
    report(result, explain=True)
    assert f"from: {note}\n" in capsys.readouterr().err


# Proof for an answer of the model ---------------------------------------------------------

@pytest.mark.parametrize("status, words, proven", [
    ("approved", "Approved as noted", True),
    ("approved", "OK to proceed", True),
    ("approved", "Not valid until approved by the owner", False),
    ("approved", "Approved by:", False),
    ("approved", "To be approved by: Ann Lee", False),
    ("approved", "Approved (Y/N): N", False),
    ("rejected", "Approved (Y/N): N", True),
    ("void", "Replaced by Change Order 6", True),
    ("void", "Void if not signed within ten days", False),
])
def test_words_that_prove_a_status(status, words, proven):
    assert mentions(status, fold(words).text) is proven


# Letters and emails --------------------------------------------------------------------

LETTER = """Penrose & Whitcombe Ltd

14 November 2024

Dear Ms Abernathy

Project: Kirkgate Library Refurbishment
Change Order No. 6

We ask for a change order to splice 22 rotten rafters. Our price is $18,640.00.
{}

Yours sincerely
Colin Hartnoll
"""


@pytest.mark.parametrize("closing", [
    "We would be grateful for your written instruction by 22 November 2024.", "Please let us have your written instruction.", "We look forward to your reply.",
    "We will not start this work until we have your instruction.", "We are awaiting your decision.", "We look forward to receiving your approval.",
])
def test_a_letter_that_waits_for_an_answer_is_pending(closing):
    assert rules.read(from_text(LETTER.format(closing))).fields["approval_status"].value == "pending"


def chain(newer: str, older: str, days: tuple[int, int] = (8, 7)) -> Reading:
    """Two emails with the newer one on top, the older one with the change order in it."""
    return rules.read(from_text(f"""From: Dana Whitfield <dana@corbel.example>
Sent: August {days[0]}, 2024 4:12 PM
To: Luis Ferreira <luis@stonebridge.example>
Subject: RE: Marlowe Street Lofts, Change Order 9

{newer}

From: Luis Ferreira <luis@stonebridge.example>
Sent: August {days[1]}, 2024 9:36 AM
To: Dana Whitfield <dana@corbel.example>
Subject: Marlowe Street Lofts, Change Order 9

{older}

Change Order 9
Contract CP-MSL-2023-02
Replace six lites of clear glass with laminated glass at the lobby.
Add to contract: $14,275.00
""")).fields["approval_status"]


@pytest.mark.parametrize("days", [(8, 7), (8, 8)])
@pytest.mark.parametrize("newer, status", [
    ("Approved. Please go ahead with Change Order 9.", "approved"), ("We do not approve Change Order 9.", "rejected"),
])
def test_a_later_message_answers_the_question_of_an_earlier_one(newer, status, days):
    found = chain(newer, "Here is our change order for your approval. Please let me know by Friday if this is good to go.", days)
    assert (found.value, found.evidence == "contested") == (status, False)


def test_a_question_after_the_answer_stays_open():
    assert chain("The glass got more expensive. Please approve the new price for Change Order 9.", "Change Order 9 is approved.").evidence == "contested"


SEVERAL = """CHANGE ORDER NO. 1
Project: Linden Park Pavilion
Date: 02/03/2025
Amount: $1,150.00
Approved by: {}     Date: 02/05/2025

CHANGE ORDER NO. 2
Project: Linden Park Pavilion
Date: 02/19/2025
Amount: $6,840.00
Approved by: {}     Date: ____________
"""


@pytest.mark.parametrize("first, second, status", [
    ("/s/ Teresa Quill", "____________________", "approved"), ("____________________", "/s/ Teresa Quill", "pending"),
])
def test_a_signature_counts_for_the_change_order_it_stands_under(first, second, status):
    found = rules.read(from_text(SEVERAL.format(first, second))).fields
    assert (found["change_order_number"].value, found["approval_status"].value) == ("1", status)
